"""
Market Scanner - Newcomer Detection
Continuously scans top 50 stocks by volume for momentum plays
Supports extended hours (pre-market and after-hours)
Uses Questrade API with yfinance fallback
"""

import time
import logging
import yfinance as yf
from datetime import datetime, timedelta
from typing import List, Dict, Set, Optional
import pandas as pd
from collections import defaultdict
import pytz

class MarketScanner:
    """
    Scans top 50 stocks by volume for momentum plays.
    Alerts when NEW stocks qualify (newcomers).
    Dynamically updates the top 50 list each scan.
    Uses Questrade API with yfinance fallback.
    """
    
    def __init__(self, questrade_client=None, notification_manager=None):
        self.client = questrade_client  # Can be None - will use yfinance only
        self.notification_manager = notification_manager
        self.logger = logging.getLogger(__name__)
        
        # Tracking
        self.known_qualifiers = set()  # Stocks we've already alerted on
        self.last_scan_time = {}
        self.scan_results_history = defaultdict(list)
        
        # Configuration
        self.config = {
            # Price range
            'min_price': 1.50,
            'max_price': 10.00,
            
            # Volume
            'min_volume': 750_000,
            
            # Gain thresholds
            'min_intraday_gain_pct': 12.0,
            'strong_gain_pct': 20.0,
            
            # Scanning
            'scan_interval_seconds': 60,
            'top_n_stocks': 50,  # Scan top 50 by volume
            
            # Extended hours
            'scan_extended_hours': True,
            'premarket_start_hour': 4,   # 4 AM ET
            'afterhours_end_hour': 20,   # 8 PM ET
        }
        
        # Performance tracking
        self.scan_count = 0
        self.newcomers_found = 0
        self.api_calls_made = 0
        self.start_time = datetime.now()
        
        # Popular tickers to scan (fallback)
        self.popular_tickers = [
            # Mega caps
            'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'META', 'TSLA', 'BRK.B',
            # Tech
            'AMD', 'INTC', 'CRM', 'ORCL', 'CSCO', 'ADBE', 'NFLX', 'PYPL',
            'SNOW', 'PLTR', 'COIN', 'RBLX', 'U', 'NET', 'DDOG', 'CRWD',
            # Finance
            'JPM', 'BAC', 'WFC', 'GS', 'MS', 'C', 'V', 'MA', 'PYPL',
            # Healthcare/Biotech
            'JNJ', 'UNH', 'PFE', 'ABBV', 'MRK', 'TMO', 'MRNA', 'BNTX',
            'BIIB', 'VRTX', 'GILD', 'REGN', 'ALNY',
            # Consumer
            'WMT', 'HD', 'NKE', 'SBUX', 'MCD', 'DIS', 'CMCSA',
            # Energy
            'XOM', 'CVX', 'COP', 'SLB',
            # Auto/EV
            'F', 'GM', 'RIVN', 'LCID',
            # Meme/Volatile
            'GME', 'AMC', 'BB', 'BBBY', 'SOFI', 'HOOD',
        ]
    
    def is_market_open(self) -> tuple[bool, str]:
        """Check if market is open (including extended hours)"""
        eastern = pytz.timezone('US/Eastern')
        now_et = datetime.now(eastern)
        
        # Weekend check
        if now_et.weekday() >= 5:  # Saturday or Sunday
            return False, "Weekend - Markets Closed"
        
        current_hour = now_et.hour
        
        # Regular market hours: 9:30 AM - 4:00 PM ET
        if now_et.hour == 9 and now_et.minute >= 30:
            regular_open = True
        elif 10 <= now_et.hour < 16:
            regular_open = True
        else:
            regular_open = False
        
        if regular_open:
            return True, "Regular Market Hours"
        
        # Extended hours check
        if self.config['scan_extended_hours']:
            # Pre-market: 4:00 AM - 9:30 AM ET
            if self.config['premarket_start_hour'] <= current_hour < 9:
                return True, "Pre-Market Hours"
            elif current_hour == 9 and now_et.minute < 30:
                return True, "Pre-Market Hours"
            
            # After-hours: 4:00 PM - 8:00 PM ET
            if 16 <= current_hour < self.config['afterhours_end_hour']:
                return True, "After-Hours Trading"
        
        return False, "Markets Closed"
    
    def get_top_volume_stocks(self) -> List[str]:
        """
        Get top N stocks by volume dynamically.
        Uses Questrade or yfinance to find high-volume stocks.
        """
        try:
            # If we have Questrade client, try to use it first
            if self.client:
                # Note: Questrade doesn't have a direct "get top volume" endpoint
                # So we'll still use yfinance for volume scanning, but Questrade for quotes
                pass
            
            # Use yfinance to scan for top volume stocks
            # Get data for popular tickers
            tickers_str = ' '.join(self.popular_tickers[:100])  # Limit to avoid API issues
            data = yf.download(tickers_str, period='1d', interval='1m', 
                             progress=False, group_by='ticker')
            
            # Calculate current volumes
            volume_data = []
            
            for ticker in self.popular_tickers[:100]:
                try:
                    if ticker in data.columns.get_level_values(0):
                        ticker_data = data[ticker]
                        if not ticker_data.empty and 'Volume' in ticker_data.columns:
                            total_volume = ticker_data['Volume'].sum()
                            if total_volume > 0:
                                volume_data.append((ticker, total_volume))
                except:
                    continue
            
            # Sort by volume and get top N
            volume_data.sort(key=lambda x: x[1], reverse=True)
            top_stocks = [ticker for ticker, vol in volume_data[:self.config['top_n_stocks']]]
            
            if len(top_stocks) >= 10:  # Good enough
                self.logger.debug(f"Found {len(top_stocks)} high-volume stocks")
                return top_stocks
            
            # Fallback: Use popular tickers
            self.logger.warning("Could not get volume data, using popular tickers")
            return self.popular_tickers[:self.config['top_n_stocks']]
            
        except Exception as e:
            self.logger.error(f"Error getting top volume stocks: {e}")
            return self.popular_tickers[:self.config['top_n_stocks']]
    
    def start_scanning(self):
        """Start continuous market scanning"""
        self.logger.info("=" * 60)
        self.logger.info("🔍 MARKET SCANNER STARTED - Newcomer Detection")
        self.logger.info("=" * 60)
        self.logger.info(f"Criteria: ${self.config['min_price']}-${self.config['max_price']}, "
                        f"Vol>{self.config['min_volume']:,}, "
                        f"Gain>{self.config['min_intraday_gain_pct']}%")
        self.logger.info(f"Scanning: Top {self.config['top_n_stocks']} stocks by volume")
        self.logger.info(f"Extended Hours: {'Enabled' if self.config['scan_extended_hours'] else 'Disabled'}")
        self.logger.info("=" * 60)
        
        try:
            while True:
                self.scan_count += 1
                scan_start = time.time()
                
                # Check if market is open
                is_open, market_status = self.is_market_open()
                
                if not is_open:
                    self.logger.info(f"⏸️  {market_status} - Waiting...")
                    time.sleep(300)  # Wait 5 minutes if market closed
                    continue
                
                self.logger.info(f"\n📊 Scan #{self.scan_count} - {market_status}")
                
                # Run scan
                qualifiers = self.scan_market()
                
                # Check for newcomers
                newcomers = self.detect_newcomers(qualifiers)
                
                if newcomers:
                    self.alert_newcomers(newcomers, market_status)
                
                # Performance logging
                scan_duration = time.time() - scan_start
                uptime_mins = (datetime.now() - self.start_time).total_seconds() / 60
                
                self.logger.info(f"✅ Scan complete: {len(qualifiers)} qualified, "
                                f"{len(newcomers)} newcomers, "
                                f"{scan_duration:.1f}s, "
                                f"Uptime: {uptime_mins:.0f}m")
                
                # Wait before next scan
                time.sleep(self.config['scan_interval_seconds'])
                
        except KeyboardInterrupt:
            self.logger.info("\n🛑 Scanner stopped by user")
            self.print_summary()
        except Exception as e:
            self.logger.error(f"❌ Scanner error: {e}", exc_info=True)
            self.print_summary()
    
    def scan_market(self) -> List[Dict]:
        """Scan top stocks by volume for qualifying momentum plays"""
        qualifiers = []
        
        try:
            # Get top N stocks by volume (dynamically updated)
            candidates = self.get_top_volume_stocks()
            self.logger.debug(f"Scanning {len(candidates)} candidates...")
            
            # If we have Questrade client, use it for quotes
            if self.client:
                for symbol in candidates:
                    try:
                        stock_data = self.check_stock_questrade(symbol)
                        if stock_data:
                            qualifiers.append(stock_data)
                            self.api_calls_made += 1
                    except Exception as e:
                        self.logger.debug(f"Error checking {symbol}: {e}")
                        continue
            else:
                # Fallback to yfinance batch download
                tickers_str = ' '.join(candidates)
                data = yf.download(tickers_str, period='1d', interval='1m', 
                                 progress=False, group_by='ticker')
                
                for symbol in candidates:
                    try:
                        stock_data = self.check_stock_yfinance(symbol, data)
                        if stock_data:
                            qualifiers.append(stock_data)
                            self.api_calls_made += 1
                    except Exception as e:
                        self.logger.debug(f"Error checking {symbol}: {e}")
                        continue
            
        except Exception as e:
            self.logger.error(f"Market scan error: {e}")
        
        return qualifiers
    
    def check_stock_questrade(self, symbol: str) -> Optional[Dict]:
        """Check if stock qualifies using Questrade API (with yfinance fallback)"""
        try:
            # Get quote from Questrade (automatically falls back to yfinance)
            quote = self.client.get_quote(symbol)
            if not quote:
                return None
            
            current_price = quote.get('lastTradePrice', 0)
            open_price = quote.get('openPrice', 0)
            volume = quote.get('volume', 0)
            
            if not current_price or not open_price or open_price <= 0:
                return None
            
            # Calculate intraday gain
            intraday_gain_pct = ((current_price - open_price) / open_price) * 100
            
            # Check qualification criteria
            if not (self.config['min_price'] <= current_price <= self.config['max_price']):
                return None
            
            if volume < self.config['min_volume']:
                return None
            
            if intraday_gain_pct < self.config['min_intraday_gain_pct']:
                return None
            
            # Qualified!
            return {
                'symbol': symbol,
                'price': current_price,
                'open_price': open_price,
                'volume': volume,
                'intraday_gain_pct': intraday_gain_pct,
                'timestamp': datetime.now(),
            }
            
        except Exception as e:
            self.logger.debug(f"Error checking {symbol} via Questrade: {e}")
            return None
    
    def check_stock_yfinance(self, symbol: str, data) -> Optional[Dict]:
        """Check if stock qualifies using yfinance data"""
        try:
            # Get ticker data
            if symbol not in data.columns.get_level_values(0):
                return None
            
            ticker_data = data[symbol]
            if ticker_data.empty:
                return None
            
            # Get current price and volume
            latest = ticker_data.iloc[-1]
            if pd.isna(latest['Close']) or pd.isna(latest['Volume']):
                return None
            
            current_price = float(latest['Close'])
            total_volume = int(ticker_data['Volume'].sum())
            
            # Get open price (first valid price of the day)
            open_price = None
            for idx in range(len(ticker_data)):
                if not pd.isna(ticker_data.iloc[idx]['Open']):
                    open_price = float(ticker_data.iloc[idx]['Open'])
                    break
            
            if not open_price or open_price <= 0:
                return None
            
            # Calculate intraday gain
            intraday_gain_pct = ((current_price - open_price) / open_price) * 100
            
            # Check qualification criteria
            if not (self.config['min_price'] <= current_price <= self.config['max_price']):
                return None
            
            if total_volume < self.config['min_volume']:
                return None
            
            if intraday_gain_pct < self.config['min_intraday_gain_pct']:
                return None
            
            # Qualified!
            return {
                'symbol': symbol,
                'price': current_price,
                'open_price': open_price,
                'volume': total_volume,
                'intraday_gain_pct': intraday_gain_pct,
                'timestamp': datetime.now(),
            }
            
        except Exception as e:
            self.logger.debug(f"Error checking {symbol} via yfinance: {e}")
            return None
    
    def detect_newcomers(self, qualifiers: List[Dict]) -> List[Dict]:
        """Detect NEW stocks that just started qualifying"""
        newcomers = []
        current_symbols = {q['symbol'] for q in qualifiers}
        
        for stock in qualifiers:
            symbol = stock['symbol']
            
            # Check if this is a newcomer
            if symbol not in self.known_qualifiers:
                newcomers.append(stock)
                self.known_qualifiers.add(symbol)
                self.newcomers_found += 1
                
                self.logger.info(f"🆕 NEWCOMER: {symbol} ${stock['price']:.2f} "
                                f"({stock['intraday_gain_pct']:+.1f}%, {stock['volume']:,} vol)")
        
        # Clean up: Remove stocks that no longer qualify
        self.known_qualifiers = self.known_qualifiers.intersection(current_symbols)
        
        return newcomers
    
    def alert_newcomers(self, newcomers: List[Dict], market_status: str):
        """Send alerts for newly discovered stocks"""
        for stock in newcomers:
            # Console alert
            print("\n" + "=" * 60)
            print(f"🔥 NEW MOMENTUM PLAY DETECTED! ({market_status})")
            print(f"Symbol: {stock['symbol']}")
            print(f"Price: ${stock['price']:.2f}")
            print(f"Gain: {stock['intraday_gain_pct']:+.1f}%")
            print(f"Volume: {stock['volume']:,}")
            print(f"Time: {stock['timestamp'].strftime('%H:%M:%S')}")
            print("=" * 60 + "\n")
            
            # Desktop notification
            if self.notification_manager:
                try:
                    self.notification_manager.send_windows_notification(
                        title=f"🔥 NEW SETUP: {stock['symbol']}",
                        message=f"${stock['price']:.2f} ({stock['intraday_gain_pct']:+.1f}%)\n"
                                f"Volume: {stock['volume']:,}\n{market_status}",
                        duration=15
                    )
                except Exception as e:
                    self.logger.debug(f"Notification error: {e}")
            
            # Audio alert
            try:
                import winsound
                winsound.Beep(1500, 300)
            except:
                pass
    
    def print_summary(self):
        """Print scanner summary statistics"""
        uptime = datetime.now() - self.start_time
        print("\n" + "=" * 60)
        print("📊 SCANNER SUMMARY")
        print("=" * 60)
        print(f"Uptime: {uptime}")
        print(f"Scans Completed: {self.scan_count}")
        print(f"Newcomers Found: {self.newcomers_found}")
        print(f"Currently Tracking: {len(self.known_qualifiers)} stocks")
        if self.known_qualifiers:
            print(f"Tracked Symbols: {', '.join(sorted(self.known_qualifiers))}")
        print("=" * 60 + "\n")
    
    def get_status(self) -> Dict:
        """Get scanner status and statistics"""
        uptime = datetime.now() - self.start_time
        return {
            'running': True,
            'scans_completed': self.scan_count,
            'newcomers_found': self.newcomers_found,
            'currently_tracking': len(self.known_qualifiers),
            'tracked_symbols': list(self.known_qualifiers),
            'uptime_minutes': uptime.total_seconds() / 60,
            'uptime_str': str(uptime).split('.')[0],
        }
