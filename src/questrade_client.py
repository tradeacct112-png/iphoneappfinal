"""
Questrade API Client with yfinance Fallback System
Handles authentication and data retrieval with intelligent failover
"""

import requests
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import pandas as pd
import logging
import time
import threading

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


class ConnectionState:
    """Tracks connection health state"""
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"


class QuestradeClient:
    """Handles Questrade API authentication and data retrieval with yfinance fallback"""
    
    def __init__(self, refresh_token: str):
        self.refresh_token = refresh_token
        self.access_token = None
        self.api_server = None
        self.token_expiry = None
        self.logger = logging.getLogger(__name__)
        self.last_auth_attempt = None
        self.auth_retry_delay = 5
        
        # Connection health monitoring
        self.connection_state = ConnectionState.DISCONNECTED
        self.last_successful_request = None
        self.consecutive_failures = 0
        self.failure_threshold = 3
        self.health_check_interval = 60
        self.last_health_check = None
        
        # Failover state
        self.using_fallback = False
        self.fallback_reason = None
        self.fallback_start_time = None
        self.reconnection_attempts = 0
        self.max_reconnection_attempts = 5
        self.reconnection_backoff = [30, 60, 120, 300, 600]
        
        # Statistics
        self.stats = {
            'questrade_requests': 0,
            'questrade_failures': 0,
            'yfinance_requests': 0,
            'failovers': 0,
            'reconnections': 0
        }
        
        # Thread safety
        self.lock = threading.Lock()
        
        if not YFINANCE_AVAILABLE:
            self.logger.warning("yfinance not available - fallback disabled")
    
    def get_connection_status(self) -> Dict:
        """Get detailed connection status for UI display"""
        with self.lock:
            return {
                'state': self.connection_state,
                'using_fallback': self.using_fallback,
                'fallback_reason': self.fallback_reason,
                'consecutive_failures': self.consecutive_failures,
                'last_successful_request': self.last_successful_request,
                'reconnection_attempts': self.reconnection_attempts,
                'stats': self.stats.copy()
            }
    
    def authenticate(self) -> bool:
        """Authenticate with Questrade and get access token"""
        if self.last_auth_attempt:
            time_since_last = (datetime.now() - self.last_auth_attempt).total_seconds()
            if time_since_last < self.auth_retry_delay:
                self.logger.warning(f"Auth throttled, waiting {self.auth_retry_delay - time_since_last:.1f}s")
                return False
        
        self.last_auth_attempt = datetime.now()
        
        try:
            url = "https://login.questrade.com/oauth2/token"
            params = {
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token
            }
            response = requests.post(url, params=params, timeout=10)
            
            if response.status_code != 200:
                self.logger.error(f"Authentication failed with status {response.status_code}: {response.text[:200]}")
                self._record_failure("Authentication failed")
                return False
            
            try:
                data = response.json()
            except ValueError as e:
                self.logger.error(f"Invalid JSON response from auth: {response.text[:200]}")
                self._record_failure("Invalid auth response")
                return False
            
            if 'access_token' not in data:
                self.logger.error(f"Missing access_token in response: {data}")
                self._record_failure("Missing access token")
                return False
                
            self.access_token = data['access_token']
            self.api_server = data['api_server']
            self.refresh_token = data['refresh_token']
            self.token_expiry = datetime.now() + timedelta(seconds=data['expires_in'])
            
            self._record_success()
            self.logger.info("✅ Questrade authentication successful")
            return True
            
        except requests.exceptions.Timeout:
            self.logger.error("Auth request timed out")
            self._record_failure("Auth timeout")
            return False
        except requests.exceptions.ConnectionError:
            self.logger.error("Auth connection error - check internet connection")
            self._record_failure("Auth connection error")
            return False
        except Exception as e:
            self.logger.error(f"Auth error: {e}")
            self._record_failure(f"Auth exception: {e}")
            return False
    
    def _ensure_authenticated(self) -> bool:
        """Ensure we have a valid access token"""
        if not self.access_token or not self.token_expiry or datetime.now() >= self.token_expiry:
            return self.authenticate()
        return True
    
    def _record_success(self):
        """Record successful Questrade request"""
        with self.lock:
            self.consecutive_failures = 0
            self.last_successful_request = datetime.now()
            
            if self.connection_state != ConnectionState.CONNECTED:
                prev_state = self.connection_state
                self.connection_state = ConnectionState.CONNECTED
                self.logger.info(f"🔌 Connection state: {prev_state} → CONNECTED")
            
            if self.using_fallback:
                self.logger.info("🔄 Reconnected to Questrade - switching from yfinance fallback")
                self.using_fallback = False
                self.fallback_reason = None
                self.reconnection_attempts = 0
                self.stats['reconnections'] += 1
    
    def _record_failure(self, reason: str):
        """Record failed Questrade request and trigger fallback if needed"""
        with self.lock:
            self.consecutive_failures += 1
            self.stats['questrade_failures'] += 1
            
            # Immediate failover for authentication failures
            is_auth_failure = 'Auth' in reason or 'auth' in reason
            
            if is_auth_failure or self.consecutive_failures >= self.failure_threshold:
                if not self.using_fallback:
                    self._trigger_fallback(reason)
                
                if self.connection_state != ConnectionState.FAILED:
                    self.connection_state = ConnectionState.FAILED
                    if is_auth_failure:
                        self.logger.error(f"❌ Connection state: FAILED (authentication failure)")
                    else:
                        self.logger.error(f"❌ Connection state: FAILED ({self.consecutive_failures} consecutive failures)")
            elif self.consecutive_failures > 1:
                self.connection_state = ConnectionState.DEGRADED
                self.logger.warning(f"⚠️ Connection state: DEGRADED ({self.consecutive_failures} failures)")
    
    def _trigger_fallback(self, reason: str):
        """Trigger yfinance fallback"""
        if not YFINANCE_AVAILABLE:
            self.logger.error(f"🚫 Failover triggered but yfinance not available: {reason}")
            return
        
        if not self.using_fallback:
            self.logger.warning(f"🔀 FAILOVER TO YFINANCE: {reason}")
            self.using_fallback = True
            self.fallback_reason = reason
            self.fallback_start_time = datetime.now()
            self.stats['failovers'] += 1
    
    def _attempt_reconnection(self):
        """Attempt to reconnect to Questrade in background"""
        if self.reconnection_attempts >= self.max_reconnection_attempts:
            return
        
        backoff_time = self.reconnection_backoff[min(self.reconnection_attempts, len(self.reconnection_backoff) - 1)]
        
        if self.fallback_start_time:
            time_since_fallback = (datetime.now() - self.fallback_start_time).total_seconds()
            if time_since_fallback < backoff_time:
                return
        
        self.logger.info(f"🔄 Attempting Questrade reconnection (attempt {self.reconnection_attempts + 1}/{self.max_reconnection_attempts})...")
        self.reconnection_attempts += 1
        
        if self.authenticate():
            self.logger.info("✅ Reconnection successful!")
        else:
            self.logger.warning(f"❌ Reconnection failed, will retry in {backoff_time}s")
    
    def get_candles(self, symbol: str, start_date: str, end_date: str, interval: str = "OneMinute") -> pd.DataFrame:
        """Retrieve historical candle data with fallback"""
        with self.lock:
            self.stats['questrade_requests'] += 1
        
        if self.using_fallback:
            self._attempt_reconnection()
        
        if not self.using_fallback and self._ensure_authenticated():
            df = self._get_questrade_candles(symbol, start_date, end_date, interval)
            if not df.empty:
                self._record_success()
                return df
            else:
                self._record_failure("Empty candles response")
        
        # Using yfinance fallback - ensure flag is set
        if YFINANCE_AVAILABLE:
            with self.lock:
                self.stats['yfinance_requests'] += 1
                if not self.using_fallback:
                    self._trigger_fallback("Questrade unavailable, using yfinance")
            return self._get_yfinance_candles(symbol, start_date, end_date, interval)
        
        return pd.DataFrame()
    
    def _get_questrade_candles(self, symbol: str, start_date: str, end_date: str, interval: str) -> pd.DataFrame:
        """Get candles from Questrade API"""
        try:
            headers = {"Authorization": f"Bearer {self.access_token}"}
            
            search_url = f"{self.api_server}v1/symbols/search"
            params = {"prefix": symbol}
            response = requests.get(search_url, headers=headers, params=params, timeout=10)
            
            if response.status_code != 200:
                self.logger.error(f"Symbol search failed with status {response.status_code}")
                return pd.DataFrame()
            
            try:
                symbols = response.json()['symbols']
            except (ValueError, KeyError) as e:
                self.logger.error(f"Invalid symbol search response: {e}")
                return pd.DataFrame()
            
            if not symbols:
                self.logger.warning(f"Symbol {symbol} not found")
                return pd.DataFrame()
            
            symbol_id = symbols[0]['symbolId']
            
            candles_url = f"{self.api_server}v1/markets/candles/{symbol_id}"
            params = {
                "startTime": start_date,
                "endTime": end_date,
                "interval": interval
            }
            response = requests.get(candles_url, headers=headers, params=params, timeout=10)
            
            if response.status_code != 200:
                self.logger.error(f"Candles request failed with status {response.status_code}")
                return pd.DataFrame()
            
            try:
                candles = response.json()['candles']
            except (ValueError, KeyError) as e:
                self.logger.error(f"Invalid candles response: {e}")
                return pd.DataFrame()
            
            df = pd.DataFrame(candles)
            if not df.empty:
                df['start'] = pd.to_datetime(df['start'])
                df = df.rename(columns={
                    'start': 'timestamp',
                    'open': 'open',
                    'high': 'high',
                    'low': 'low',
                    'close': 'close',
                    'volume': 'volume'
                })
            
            return df
            
        except requests.exceptions.Timeout:
            self.logger.error(f"Candles request timed out for {symbol}")
            return pd.DataFrame()
        except requests.exceptions.ConnectionError:
            self.logger.error(f"Connection error getting candles for {symbol}")
            return pd.DataFrame()
        except Exception as e:
            self.logger.error(f"Candle retrieval error: {e}")
            return pd.DataFrame()
    
    def _get_yfinance_candles(self, symbol: str, start_date: str, end_date: str, interval: str) -> pd.DataFrame:
        """Get candles from yfinance (fallback) with intelligent period selection
        
        yfinance has interval-specific period limits:
        - 1m: max 30 days
        - 2m/5m/15m/30m: max 60 days
        - 1h/1d: up to 1 year
        """
        try:
            interval_map = {
                "OneMinute": "1m",
                "FiveMinutes": "5m",
                "FifteenMinutes": "15m",
                "ThirtyMinutes": "30m",
                "OneHour": "1h",
                "OneDay": "1d"
            }
            yf_interval = interval_map.get(interval, "1m")
            
            start = pd.to_datetime(start_date).tz_localize(None)
            end = pd.to_datetime(end_date).tz_localize(None)
            
            # Calculate requested period
            requested_days = (end - start).days
            
            # Determine maximum safe period based on interval
            max_period_days = {
                "1m": 30,   # 1-minute: max 30 days
                "2m": 60,   # 2-minute: max 60 days
                "5m": 60,   # 5-minute: max 60 days
                "15m": 60,  # 15-minute: max 60 days
                "30m": 60,  # 30-minute: max 60 days
                "1h": 730,  # 1-hour: max 2 years
                "1d": 3650  # 1-day: max 10 years
            }
            
            max_days = max_period_days.get(yf_interval, 30)
            
            # Adjust dates if requested period exceeds yfinance limits
            if requested_days > max_days:
                self.logger.warning(
                    f"[yfinance] Requested {requested_days} days for {yf_interval} interval exceeds "
                    f"yfinance limit of {max_days} days. Truncating to last {max_days} days."
                )
                start = end - pd.Timedelta(days=max_days)
            
            ticker = yf.Ticker(symbol)
            df = ticker.history(start=start, end=end, interval=yf_interval)
            
            if df.empty:
                self.logger.warning(f"[yfinance] No data for {symbol}")
                return pd.DataFrame()
            
            df = df.reset_index()
            df = df.rename(columns={
                'Date': 'timestamp',
                'Datetime': 'timestamp',
                'Open': 'open',
                'High': 'high',
                'Low': 'low',
                'Close': 'close',
                'Volume': 'volume'
            })
            
            df['timestamp'] = pd.to_datetime(df['timestamp']).dt.tz_localize(None)
            df = df[['timestamp', 'open', 'high', 'low', 'close', 'volume']]
            
            self.logger.info(f"[yfinance] Retrieved {len(df)} candles for {symbol}")
            return df
            
        except Exception as e:
            self.logger.error(f"[yfinance] Error getting candles: {e}")
            return pd.DataFrame()
    
    def get_quote(self, symbol: str) -> Dict:
        """Get real-time quote with fallback"""
        with self.lock:
            self.stats['questrade_requests'] += 1
        
        if self.using_fallback:
            self._attempt_reconnection()
        
        if not self.using_fallback and self._ensure_authenticated():
            quote = self._get_questrade_quote(symbol)
            if quote:
                self._record_success()
                return quote
            else:
                self._record_failure("Empty quote response")
        
        # Using yfinance fallback - ensure flag is set
        if YFINANCE_AVAILABLE:
            with self.lock:
                self.stats['yfinance_requests'] += 1
                if not self.using_fallback:
                    self._trigger_fallback("Questrade unavailable, using yfinance")
            return self._get_yfinance_quote(symbol)
        
        return {}
    
    def _get_questrade_quote(self, symbol: str) -> Dict:
        """Get quote from Questrade API"""
        try:
            headers = {"Authorization": f"Bearer {self.access_token}"}
            
            search_url = f"{self.api_server}v1/symbols/search"
            params = {"prefix": symbol}
            response = requests.get(search_url, headers=headers, params=params, timeout=10)
            
            if response.status_code != 200:
                self.logger.error(f"Quote symbol search failed with status {response.status_code}")
                return {}
            
            try:
                symbols = response.json()['symbols']
            except (ValueError, KeyError) as e:
                self.logger.error(f"Invalid quote symbol search response: {e}")
                return {}
            
            if not symbols:
                self.logger.warning(f"Symbol {symbol} not found")
                return {}
            
            symbol_id = symbols[0]['symbolId']
            
            quote_url = f"{self.api_server}v1/markets/quotes/{symbol_id}"
            response = requests.get(quote_url, headers=headers, timeout=10)
            
            if response.status_code != 200:
                self.logger.error(f"Quote request failed with status {response.status_code}")
                return {}
            
            try:
                quotes = response.json()['quotes']
            except (ValueError, KeyError) as e:
                self.logger.error(f"Invalid quote response: {e}")
                return {}
            
            return quotes[0] if quotes else {}
            
        except requests.exceptions.Timeout:
            self.logger.warning(f"Quote request timed out for {symbol}")
            return {}
        except requests.exceptions.ConnectionError:
            self.logger.warning(f"Connection error getting quote for {symbol}")
            return {}
        except Exception as e:
            self.logger.error(f"Quote retrieval error: {e}")
            return {}
    
    def _get_yfinance_quote(self, symbol: str) -> Dict:
        """Get quote from yfinance (fallback) - normalized to Questrade format"""
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info
            hist = ticker.history(period="1y", interval="1m")
            
            if hist.empty:
                self.logger.warning(f"[yfinance] No quote data for {symbol}")
                return {}
            
            last_row = hist.iloc[-1]
            
            quote = {
                'symbol': symbol,
                'lastTradePrice': float(last_row['Close']),
                'lastTradeSize': int(last_row['Volume']) if 'Volume' in last_row else 0,
                'lastTradeTick': 'Equal',
                'lastTradeTime': str(hist.index[-1]),
                'openPrice': float(last_row['Open']),
                'highPrice': float(last_row['High']),
                'lowPrice': float(last_row['Low']),
                'volume': int(last_row['Volume']) if 'Volume' in last_row else 0,
                'bidPrice': float(last_row['Close']),
                'bidSize': 0,
                'askPrice': float(last_row['Close']),
                'askSize': 0,
                'VWAP': float(last_row['Close'])
            }
            
            self.logger.info(f"[yfinance] Retrieved quote for {symbol}: ${quote['lastTradePrice']:.2f}")
            return quote
            
        except Exception as e:
            self.logger.error(f"[yfinance] Error getting quote: {e}")
            return {}
    
    def get_quotes_batch(self, symbols: List[str]) -> Dict[str, Dict]:
        """Get quotes for multiple symbols"""
        quotes_dict = {}
        for symbol in symbols:
            quote = self.get_quote(symbol)
            if quote:
                quotes_dict[symbol] = quote
        return quotes_dict
