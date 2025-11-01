"""
Enhanced Spike Analysis Engine with Synergy Detection and Anti-Pattern Recognition
Implements machine learning-driven spike quality assessment with combination pattern analysis

NEW FEATURES:
1. Spike Synergy Detection - identifies co-occurring spikes that work together
2. Anti-Pattern Detection - flags fake spikes based on divergences
3. Multi-dimensional ML training on combination patterns
4. Comprehensive logging of synergies and anti-patterns
"""

import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field, asdict
from collections import deque
import logging
import threading
import pickle
import json
import os
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score
import warnings
warnings.filterwarnings('ignore')


@dataclass
class SpikeRecord:
    """Individual spike record with comprehensive metadata"""
    timestamp: datetime
    symbol: str
    spike_type: str
    magnitude: float
    duration: int
    price_at_spike: float
    volume_at_spike: float
    rsi_at_spike: float
    bollinger_position: float
    market_volatility: float
    time_of_day: int
    day_of_week: int
    obv_at_spike: Optional[float] = None
    price_roc: Optional[float] = None
    rsi_roc: Optional[float] = None
    obv_roc: Optional[float] = None
    bollinger_pos_roc: Optional[float] = None
    percent_b_roc: Optional[float] = None
    vwap_roc: Optional[float] = None
    volume_roc: Optional[float] = None
    mfi_at_spike: Optional[float] = None  # MFI value at spike
    mfi_roc: Optional[float] = None  # MFI rate of change
    outcome_profitable: Optional[bool] = None
    outcome_score: Optional[float] = None
    statistical_z_score: Optional[float] = None
    trend_context: Optional[str] = None
    spike_quality_score: Optional[float] = None
    is_ramping_spike: bool = False
    ramp_sequence_id: Optional[str] = None
    ramp_position: int = 0
    prior_spike_count: int = 0
    ramp_momentum: float = 0.0
    
    # Root spike identification
    is_root_spike: bool = False
    root_spike_score: float = 0.0
    strength_gradient: float = 0.0
    price_impact: float = 0.0
    
    # Spike quality stopping mechanism
    used_for_signal: bool = False
    signal_timestamp: Optional[datetime] = None
    
    # NEW: Synergy and anti-pattern tracking
    synergy_partners: List[str] = field(default_factory=list)
    synergy_score: float = 0.0
    has_anti_pattern: bool = False
    anti_pattern_flags: List[str] = field(default_factory=list)
    combination_quality_score: float = 0.0
    
    # NEW: Trend sequence analysis fields
    trend_phase: Optional[str] = None  # 'root', 'piggyback', 'exhaustion', 'failure'
    window_id: Optional[str] = None  # Identifier for the trend window this spike belongs to
    cumulative_return: float = 0.0  # Cumulative price return since window start
    exhaustion_score: float = 0.0  # Score indicating trend exhaustion (0-1)
    consecutive_piggyback_count: int = 0  # Number of consecutive piggybacks in same direction
    trend_direction: Optional[str] = None  # 'up', 'down', 'sideways'
    failure_risk_score: float = 0.0  # Score indicating risk of trend reversal (0-1)


@dataclass
class SynergyPattern:
    """Represents a spike synergy (combination of spikes that work together)"""
    primary_spike_type: str
    partner_spike_types: List[str]
    synergy_name: str
    synergy_score: float
    timestamp: datetime
    reason: str
    optimal_ratio_met: bool = False


@dataclass
class AntiPattern:
    """Represents a fake spike pattern (anti-pattern to avoid)"""
    spike_type: str
    anti_pattern_type: str
    timestamp: datetime
    reason: str
    severity: float  # 0.0 to 1.0, higher = more severe fake signal


@dataclass
class SpikeAnalysisConfig:
    """Configuration for spike analysis parameters"""
    rolling_window_hours: int = 24
    min_spike_samples: int = 50
    evaluation_period_minutes: int = 30
    statistical_threshold: float = 2.0
    quality_score_threshold: float = 0.6
    retrain_frequency: int = 100
    max_spike_history: int = 10000
    ramp_lookback_minutes: int = 60
    min_spikes_for_ramp: int = 2
    ramp_magnitude_threshold: float = 1.5
    
    # Root spike detection parameters
    root_spike_min_quality: float = 0.7
    root_spike_min_magnitude: float = 2.5
    spike_reuse_cooldown_minutes: int = 10
    min_strength_increase_pct: float = 20.0
    
    # NEW: Standard deviation-based cooldown override
    spike_cooldown_stddev_threshold: float = 2.0  # Std devs required to override cooldown
    
    # NEW: Synergy detection parameters
    synergy_time_window_seconds: int = 60  # Max time between synergistic spikes
    min_synergy_score: float = 0.6  # Minimum score to consider valid synergy
    
    # NEW: Anti-pattern detection parameters
    anti_pattern_severity_threshold: float = 0.5  # Reject spikes above this severity
    
    # NEW: Trend sequence analysis parameters
    trend_window_sizes: List[int] = field(default_factory=lambda: [30, 120, 360])  # Minutes for trend windows (30min, 2h, 6h)
    piggyback_exhaustion_limit: int = 5  # Max consecutive piggybacks before exhaustion
    failure_reversal_threshold: float = 0.7  # Probability threshold for trend failure (0-1)
    min_root_spike_movement: float = 0.015  # Minimum price movement (1.5%) to qualify as root spike
    trend_momentum_threshold: float = 0.01  # Minimum momentum to detect trend (1% movement)
    exhaustion_detection_enabled: bool = True  # Enable exhaustion pattern detection
    failure_prediction_enabled: bool = True  # Enable failure prediction


class SpikeQualityGate:
    """
    Enhanced Spike Quality Stopping Mechanism with Standard Deviation Filtering
    
    Prevents repeated access to the same spike for buy signals.
    Only allows stronger spikes to override previously used spikes based on:
    1. Time-based cooldown
    2. Standard deviation comparison (new spike must be X std devs higher)
    
    Tracks prototypical spikes (both settings-based and ML-learned) to determine
    if new spikes are significantly stronger to warrant overriding the cooldown.
    """
    
    def __init__(self, config: SpikeAnalysisConfig, spike_cooldown_stddev_threshold: float = 2.0):
        self.config = config
        self.logger = logging.getLogger(__name__)
        self.active_spikes: Dict[Tuple[str, str], SpikeRecord] = {}
        self.prototypical_spikes: Dict[Tuple[str, str], Dict] = {}
        self.spike_cooldown_stddev_threshold = spike_cooldown_stddev_threshold
        self.lock = threading.Lock()
    
    def can_use_spike(self, spike_record: SpikeRecord) -> Tuple[bool, str]:
        """
        Check if spike can be used for buy signal with standard deviation filtering
        
        NEW LOGIC:
        - Spike recorded → cooldown begins
        - New spikes evaluated against prototypical spike
        - Override only if new spike is X standard deviations higher
        """
        with self.lock:
            key = (spike_record.symbol, spike_record.spike_type)
            
            if key not in self.active_spikes:
                self._register_new_spike(spike_record, key)
                return True, "New spike registered"
            
            previous_spike = self.active_spikes[key]
            
            if not previous_spike.signal_timestamp:
                self._register_new_spike(spike_record, key)
                return True, "Spike registered"
            
            time_since_signal = (datetime.now() - previous_spike.signal_timestamp).total_seconds() / 60
            
            if time_since_signal >= self.config.spike_reuse_cooldown_minutes:
                self._register_new_spike(spike_record, key)
                return True, "Cooldown expired, new spike registered"
            
            stddev_comparison = self._calculate_stddev_difference(spike_record, previous_spike, key)
            
            if stddev_comparison >= self.spike_cooldown_stddev_threshold:
                self._register_new_spike(spike_record, key)
                self.logger.info(
                    f"🔓 COOLDOWN OVERRIDE (STDDEV): {spike_record.spike_type} on {spike_record.symbol} | "
                    f"StdDev Increase: {stddev_comparison:.2f}σ (threshold: {self.spike_cooldown_stddev_threshold:.2f}σ) | "
                    f"Magnitude: {previous_spike.magnitude:.2f} → {spike_record.magnitude:.2f} | "
                    f"Time since last: {time_since_signal:.1f}min (cooldown: {self.config.spike_reuse_cooldown_minutes}min)"
                )
                return True, f"Stddev override ({stddev_comparison:.2f}σ > {self.spike_cooldown_stddev_threshold:.2f}σ)"
            
            self.logger.debug(
                f"🚫 COOLDOWN BLOCK: {spike_record.spike_type} on {spike_record.symbol} | "
                f"StdDev Increase: {stddev_comparison:.2f}σ < {self.spike_cooldown_stddev_threshold:.2f}σ | "
                f"Magnitude: {previous_spike.magnitude:.2f} → {spike_record.magnitude:.2f} | "
                f"Time remaining: {self.config.spike_reuse_cooldown_minutes - time_since_signal:.1f}min"
            )
            return False, f"Cooldown active (stddev {stddev_comparison:.2f}σ < {self.spike_cooldown_stddev_threshold:.2f}σ)"
    
    def _register_new_spike(self, spike_record: SpikeRecord, key: Tuple[str, str]):
        """Register a new spike and update prototypical spike statistics"""
        self.active_spikes[key] = spike_record
        spike_record.used_for_signal = True
        spike_record.signal_timestamp = datetime.now()
        
        if key not in self.prototypical_spikes:
            self.prototypical_spikes[key] = {
                'magnitudes': [],
                'mean': 0.0,
                'stddev': 0.0,
                'source': 'settings'
            }
        
        proto = self.prototypical_spikes[key]
        proto['magnitudes'].append(spike_record.magnitude)
        
        if len(proto['magnitudes']) > 100:
            proto['magnitudes'] = proto['magnitudes'][-100:]
        
        if len(proto['magnitudes']) >= 2:
            proto['mean'] = np.mean(proto['magnitudes'])
            proto['stddev'] = np.std(proto['magnitudes'])
            if proto['stddev'] == 0:
                proto['stddev'] = 0.01
    
    def _calculate_stddev_difference(self, new_spike: SpikeRecord, 
                                     prev_spike: SpikeRecord, 
                                     key: Tuple[str, str]) -> float:
        """
        Calculate how many standard deviations the new spike is above the prototypical spike
        
        Returns: Number of standard deviations difference (conservative approach)
        
        Requires minimum 5 historical samples to allow stddev-based overrides.
        Without sufficient history, returns 0.0 to prevent false overrides.
        """
        MIN_SAMPLES_FOR_STDDEV = 5
        
        if key not in self.prototypical_spikes:
            return 0.0
        
        proto = self.prototypical_spikes[key]
        
        if len(proto['magnitudes']) < MIN_SAMPLES_FOR_STDDEV:
            return 0.0
        
        if proto['stddev'] == 0 or proto['stddev'] < 0.01:
            return 0.0
        
        new_z = (new_spike.magnitude - proto['mean']) / proto['stddev']
        prev_z = (prev_spike.magnitude - proto['mean']) / proto['stddev']
        
        return new_z - prev_z
    
    def update_prototypical_spike_from_ml(self, symbol: str, spike_type: str, 
                                          ml_mean: float, ml_stddev: float):
        """Update prototypical spike with ML-learned characteristics"""
        key = (symbol, spike_type)
        if key not in self.prototypical_spikes:
            self.prototypical_spikes[key] = {
                'magnitudes': [],
                'mean': ml_mean,
                'stddev': ml_stddev,
                'source': 'ml'
            }
        else:
            proto = self.prototypical_spikes[key]
            proto['mean'] = (proto['mean'] + ml_mean) / 2
            proto['stddev'] = max(proto['stddev'], ml_stddev)
            proto['source'] = 'ml_enhanced'
        
        self.logger.info(
            f"📊 Updated prototypical spike: {spike_type} on {symbol} | "
            f"Mean: {ml_mean:.2f}, StdDev: {ml_stddev:.2f} | "
            f"Source: {self.prototypical_spikes[key]['source']}"
        )
    
    def clear_expired_spikes(self):
        """Remove expired spikes from tracking"""
        with self.lock:
            current_time = datetime.now()
            expired_keys = []
            
            for key, spike in self.active_spikes.items():
                if spike.signal_timestamp:
                    time_since = (current_time - spike.signal_timestamp).total_seconds() / 60
                    if time_since >= self.config.spike_reuse_cooldown_minutes * 2:
                        expired_keys.append(key)
            
            for key in expired_keys:
                del self.active_spikes[key]


@dataclass
class TrendWindow:
    """Represents a rolling window of spikes for trend analysis"""
    window_id: str
    symbol: str
    window_size_minutes: int
    start_time: datetime
    end_time: datetime
    spikes: List[SpikeRecord] = field(default_factory=list)
    start_price: float = 0.0
    current_price: float = 0.0
    price_delta: float = 0.0
    price_return: float = 0.0
    cumulative_momentum: float = 0.0
    volume_delta: float = 0.0
    trend_direction: str = 'sideways'
    root_spike: Optional[SpikeRecord] = None
    piggyback_count: int = 0
    consecutive_piggybacks: int = 0
    exhaustion_detected: bool = False
    failure_detected: bool = False


class TrendWindowManager:
    """
    Manages rolling spike windows for trend sequence analysis
    
    Maintains multiple time-window views of spike activity to identify:
    - Root spikes (start of major movements)
    - Piggyback spikes (following the trend)
    - Exhaustion patterns (trend losing steam)
    - Failure patterns (trend reversal)
    """
    
    def __init__(self, config: SpikeAnalysisConfig):
        self.config = config
        self.logger = logging.getLogger(__name__)
        self.windows: Dict[Tuple[str, int], TrendWindow] = {}
        self.lock = threading.Lock()
    
    def update_windows(self, symbol: str, spike_record: SpikeRecord, current_price: float):
        """Update all trend windows with new spike"""
        with self.lock:
            current_time = datetime.now()
            
            for window_size in self.config.trend_window_sizes:
                key = (symbol, window_size)
                
                if key not in self.windows or self._is_window_expired(self.windows[key], current_time):
                    self._create_new_window(symbol, window_size, current_time, current_price)
                
                window = self.windows[key]
                self._add_spike_to_window(window, spike_record, current_price)
                self._analyze_window(window)
    
    def _create_new_window(self, symbol: str, window_size: int, start_time: datetime, start_price: float):
        """Create a new trend window"""
        window_id = f"{symbol}_{window_size}_{start_time.strftime('%Y%m%d_%H%M%S')}"
        end_time = start_time + timedelta(minutes=window_size)
        
        window = TrendWindow(
            window_id=window_id,
            symbol=symbol,
            window_size_minutes=window_size,
            start_time=start_time,
            end_time=end_time,
            start_price=start_price,
            current_price=start_price
        )
        
        self.windows[(symbol, window_size)] = window
        self.logger.debug(f"Created new trend window: {window_id} ({window_size}min)")
    
    def _is_window_expired(self, window: TrendWindow, current_time: datetime) -> bool:
        """Check if window has expired"""
        return current_time >= window.end_time
    
    def _add_spike_to_window(self, window: TrendWindow, spike_record: SpikeRecord, current_price: float):
        """Add spike to window and update metrics"""
        window.spikes.append(spike_record)
        window.current_price = current_price
        window.price_delta = current_price - window.start_price
        
        if window.start_price > 0:
            window.price_return = (current_price - window.start_price) / window.start_price
        
        spike_record.window_id = window.window_id
        spike_record.cumulative_return = window.price_return
    
    def _analyze_window(self, window: TrendWindow):
        """Analyze window to identify trend patterns"""
        if len(window.spikes) == 0:
            return
        
        window.trend_direction = self._determine_trend_direction(window)
        
        if not window.root_spike:
            window.root_spike = self._identify_root_spike_in_window(window)
        
        if window.root_spike:
            window.piggyback_count = self._count_piggybacks(window)
            window.consecutive_piggybacks = self._count_consecutive_piggybacks(window)
            
            if window.consecutive_piggybacks >= self.config.piggyback_exhaustion_limit:
                window.exhaustion_detected = True
        
        self._tag_spikes_in_window(window)
    
    def _determine_trend_direction(self, window: TrendWindow) -> str:
        """Determine overall trend direction"""
        if abs(window.price_return) < self.config.trend_momentum_threshold:
            return 'sideways'
        elif window.price_return > 0:
            return 'up'
        else:
            return 'down'
    
    def _identify_root_spike_in_window(self, window: TrendWindow) -> Optional[SpikeRecord]:
        """Identify the root spike that started the trend"""
        if len(window.spikes) == 0:
            return None
        
        significant_spikes = [
            s for s in window.spikes 
            if abs(s.price_impact) >= self.config.min_root_spike_movement
        ]
        
        if not significant_spikes:
            return None
        
        root = max(significant_spikes, key=lambda s: abs(s.magnitude))
        root.is_root_spike = True
        root.trend_phase = 'root'
        
        return root
    
    def _count_piggybacks(self, window: TrendWindow) -> int:
        """Count total piggyback spikes in same direction as root"""
        if not window.root_spike:
            return 0
        
        root_direction = 'up' if window.root_spike.price_impact > 0 else 'down'
        piggybacks = 0
        
        for spike in window.spikes:
            if spike == window.root_spike:
                continue
            
            spike_direction = 'up' if spike.price_impact > 0 else 'down'
            if spike_direction == root_direction:
                piggybacks += 1
        
        return piggybacks
    
    def _count_consecutive_piggybacks(self, window: TrendWindow) -> int:
        """Count consecutive piggybacks after root spike"""
        if not window.root_spike:
            return 0
        
        root_idx = window.spikes.index(window.root_spike)
        root_direction = 'up' if window.root_spike.price_impact > 0 else 'down'
        consecutive = 0
        
        for spike in window.spikes[root_idx + 1:]:
            spike_direction = 'up' if spike.price_impact > 0 else 'down'
            
            if spike_direction == root_direction:
                consecutive += 1
            else:
                break
        
        return consecutive
    
    def _tag_spikes_in_window(self, window: TrendWindow):
        """Tag all spikes with their trend phase"""
        if not window.root_spike:
            for spike in window.spikes:
                spike.trend_phase = 'unclassified'
                spike.trend_direction = window.trend_direction
            return
        
        root_idx = window.spikes.index(window.root_spike)
        root_direction = 'up' if window.root_spike.price_impact > 0 else 'down'
        
        # Track consecutive same-direction piggybacks (resets on direction change)
        consecutive_piggyback_count = 0
        
        for i, spike in enumerate(window.spikes):
            spike.trend_direction = window.trend_direction
            
            if i == root_idx:
                consecutive_piggyback_count = 0  # Reset counter at root
                continue
            
            if i < root_idx:
                spike.trend_phase = 'pre_root'
                spike.consecutive_piggyback_count = 0
                continue
            
            spike_direction = 'up' if spike.price_impact > 0 else 'down'
            
            if spike_direction == root_direction:
                # Same direction as root - it's a piggyback
                consecutive_piggyback_count += 1
                spike.consecutive_piggyback_count = consecutive_piggyback_count
                
                if consecutive_piggyback_count >= self.config.piggyback_exhaustion_limit:
                    spike.trend_phase = 'exhaustion'
                    spike.exhaustion_score = min(1.0, consecutive_piggyback_count / (self.config.piggyback_exhaustion_limit * 1.5))
                else:
                    spike.trend_phase = 'piggyback'
            else:
                # Opposite direction - it's a failure (trend reversal)
                spike.trend_phase = 'failure'
                spike.consecutive_piggyback_count = 0  # Reset counter on direction change
                spike.failure_risk_score = 0.8
                window.failure_detected = True
                consecutive_piggyback_count = 0  # Reset counter for next sequence
    
    def get_window(self, symbol: str, window_size: int) -> Optional[TrendWindow]:
        """Get current window for symbol and size"""
        with self.lock:
            return self.windows.get((symbol, window_size))
    
    def get_all_windows(self, symbol: str) -> List[TrendWindow]:
        """Get all active windows for a symbol"""
        with self.lock:
            return [w for (s, _), w in self.windows.items() if s == symbol]


class SpikeAnalyzer:
    """Enhanced spike analysis engine with synergy detection and anti-pattern recognition"""
    
    def __init__(self, config: Optional[SpikeAnalysisConfig] = None, spike_cooldown_stddev_threshold: Optional[float] = None):
        self.config = config or SpikeAnalysisConfig()
        
        # Use provided threshold, or fallback to config, or default to 1.5
        if spike_cooldown_stddev_threshold is None:
            spike_cooldown_stddev_threshold = getattr(self.config, 'spike_cooldown_stddev_threshold', 1.5)
        
        self.spike_cooldown_stddev_threshold = spike_cooldown_stddev_threshold
        self.logger = logging.getLogger(__name__)
        
        self.spike_history: deque = deque(maxlen=self.config.max_spike_history)
        self.rolling_statistics: Dict = {}
        
        # ML models
        self.quality_classifier = RandomForestClassifier(n_estimators=100, random_state=42)
        self.root_spike_classifier = RandomForestClassifier(n_estimators=100, random_state=42)
        self.combination_classifier = RandomForestClassifier(n_estimators=150, random_state=42)  # NEW
        self.scaler = StandardScaler()
        self.root_scaler = StandardScaler()
        self.combination_scaler = StandardScaler()  # NEW
        self.is_trained = False
        self.root_model_trained = False
        self.combination_model_trained = False  # NEW
        
        # Market data history
        self.price_history: deque = deque(maxlen=max(1, int(1440)))
        self.volume_history: deque = deque(maxlen=max(1, int(1440)))
        self.volatility_history: deque = deque(maxlen=max(1, int(1440)))
        
        self.spike_patterns: Dict = {}
        self.trend_analyzer = self._initialize_trend_analyzer()
        
        # Spike quality gate with stddev threshold from config
        self.quality_gate = SpikeQualityGate(self.config, spike_cooldown_stddev_threshold)
        
        # NEW: Synergy and anti-pattern tracking
        self.synergy_history: deque = deque(maxlen=1000)
        self.anti_pattern_history: deque = deque(maxlen=1000)
        
        # NEW: Define synergy relationships from the chart
        self.synergy_rules = self._define_synergy_rules()
        
        # NEW: Trend sequence analysis
        self.trend_window_manager = TrendWindowManager(self.config)
        
        # NEW: Trend ML models
        self.trend_direction_classifier = RandomForestClassifier(n_estimators=100, random_state=42)
        self.piggyback_phase_classifier = RandomForestClassifier(n_estimators=100, random_state=42)
        self.failure_predictor = RandomForestClassifier(n_estimators=100, random_state=42)
        self.trend_scaler = StandardScaler()
        self.piggyback_scaler = StandardScaler()
        self.failure_scaler = StandardScaler()
        self.trend_model_trained = False
        self.piggyback_model_trained = False
        self.failure_model_trained = False
        
        # Persistence paths
        self.spike_data_path = 'spike_history.pkl'
        self.models_path = 'ml_models.pkl'
        
    def save_spike_history(self, filepath: str = None):
        """Save spike history to disk for persistence"""
        try:
            filepath = filepath or self.spike_data_path
            
            # Convert spikes to serializable format
            spike_data = {
                'spikes': [asdict(spike) for spike in self.spike_history],
                'timestamp': datetime.now().isoformat(),
                'total_spikes': len(self.spike_history)
            }
            
            with open(filepath, 'wb') as f:
                pickle.dump(spike_data, f)
            
            self.logger.info(f"✅ Saved {len(self.spike_history)} spikes to {filepath}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to save spike history: {e}")
            return False
    
    def load_spike_history(self, filepath: str = None):
        """Load spike history from disk"""
        try:
            filepath = filepath or self.spike_data_path
            
            if not os.path.exists(filepath):
                self.logger.info(f"No saved spike history found at {filepath}")
                return False
            
            with open(filepath, 'rb') as f:
                spike_data = pickle.load(f)
            
            # Reconstruct spike records
            self.spike_history.clear()
            for spike_dict in spike_data['spikes']:
                # Convert timestamp strings back to datetime
                if isinstance(spike_dict.get('timestamp'), str):
                    spike_dict['timestamp'] = datetime.fromisoformat(spike_dict['timestamp'])
                if isinstance(spike_dict.get('signal_timestamp'), str) and spike_dict.get('signal_timestamp'):
                    spike_dict['signal_timestamp'] = datetime.fromisoformat(spike_dict['signal_timestamp'])
                
                spike_record = SpikeRecord(**spike_dict)
                self.spike_history.append(spike_record)
            
            self.logger.info(f"✅ Loaded {len(self.spike_history)} spikes from {filepath}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to load spike history: {e}")
            return False
    
    def save_models(self, filepath: str = None):
        """Save trained ML models to disk"""
        try:
            filepath = filepath or self.models_path
            
            models_data = {
                'quality_classifier': self.quality_classifier if self.is_trained else None,
                'root_spike_classifier': self.root_spike_classifier if self.root_model_trained else None,
                'combination_classifier': self.combination_classifier if self.combination_model_trained else None,
                'scaler': self.scaler if self.is_trained else None,
                'root_scaler': self.root_scaler if self.root_model_trained else None,
                'combination_scaler': self.combination_scaler if self.combination_model_trained else None,
                'is_trained': self.is_trained,
                'root_model_trained': self.root_model_trained,
                'combination_model_trained': self.combination_model_trained,
                'timestamp': datetime.now().isoformat()
            }
            
            with open(filepath, 'wb') as f:
                pickle.dump(models_data, f)
            
            self.logger.info(f"✅ Saved ML models to {filepath}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to save ML models: {e}")
            return False
    
    def load_models(self, filepath: str = None):
        """Load trained ML models from disk"""
        try:
            filepath = filepath or self.models_path
            
            if not os.path.exists(filepath):
                self.logger.info(f"No saved ML models found at {filepath}")
                return False
            
            with open(filepath, 'rb') as f:
                models_data = pickle.load(f)
            
            if models_data.get('quality_classifier'):
                self.quality_classifier = models_data['quality_classifier']
                self.scaler = models_data['scaler']
                self.is_trained = models_data.get('is_trained', True)
            
            if models_data.get('root_spike_classifier'):
                self.root_spike_classifier = models_data['root_spike_classifier']
                self.root_scaler = models_data['root_scaler']
                self.root_model_trained = models_data.get('root_model_trained', True)
            
            if models_data.get('combination_classifier'):
                self.combination_classifier = models_data['combination_classifier']
                self.combination_scaler = models_data['combination_scaler']
                self.combination_model_trained = models_data.get('combination_model_trained', True)
            
            self.logger.info(f"✅ Loaded ML models from {filepath}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to load ML models: {e}")
            return False
        
    def _define_synergy_rules(self) -> Dict[str, Dict]:
        """
        Define synergy relationships based on the user's chart
        
        Returns mapping of spike_type -> {partners, reason, optimal_ratio}
        """
        return {
            'price_roc': {
                'partners': ['volume_roc', 'obv_roc'],
                'reason': 'Price + Volume = institutional flow confirmation',
                'optimal_ratio': 'price_spike + 2x volume spike',
                'anti_pattern': 'price spike + volume DROP'
            },
            'rsi_roc': {
                'partners': ['bollinger_pos_roc', 'price_roc'],
                'reason': 'RSI confirms price isn\'t overbought/oversold',
                'optimal_ratio': 'RSI rising + %B moving from 0.2→0.6',
                'anti_pattern': 'RSI >70 + price spike (exhaustion)'
            },
            'obv_roc': {
                'partners': ['price_roc', 'vwap_roc'],
                'reason': 'OBV = smart money, price follows',
                'optimal_ratio': 'OBV spike BEFORE price spike (leading)',
                'anti_pattern': 'OBV falls while price rises (divergence)'
            },
            'bollinger_pos_roc': {
                'partners': ['rsi_roc', 'price_roc'],
                'reason': '%B shows WHERE in range + momentum',
                'optimal_ratio': '%B: 0.2→0.5 + RSI rising from 30',
                'anti_pattern': '%B >0.9 (near top, about to reverse)'
            },
            'percent_b_roc': {
                'partners': ['price_roc'],
                'reason': 'Percent B acceleration during breakout',
                'optimal_ratio': '%B crossing 0.5 + breaking upper band',
                'anti_pattern': '%B oscillating 0.4-0.6 (choppy)'
            },
            'vwap_roc': {
                'partners': ['obv_roc', 'volume_roc'],
                'reason': 'VWAP + OBV = big money moving',
                'optimal_ratio': 'Price above VWAP + both accelerating up',
                'anti_pattern': 'Price below VWAP + trying to spike'
            },
            'volume_roc': {
                'partners': ['price_roc'],  # Volume confirms ALL spikes
                'reason': 'Volume validates ALL other signals',
                'optimal_ratio': '3x avg volume + any spike = real',
                'anti_pattern': 'Low volume + spike = noise'
            },
            'mfi_roc': {
                'partners': ['rsi_roc', 'price_roc', 'obv_roc'],
                'reason': 'Volume-weighted momentum confirms price momentum',
                'optimal_ratio': 'MFI rising + RSI rising (both positive)',
                'anti_pattern': 'MFI flat while RSI high (weak momentum without volume)'
            }
        }
        
    def _initialize_trend_analyzer(self):
        """Initialize trend analysis components"""
        return {
            'short_ma_period': max(1, int(20)),
            'long_ma_period': max(1, int(50)),
            'trend_strength_threshold': 0.02
        }
    
    def add_market_data(self, price: float, volume: float, timestamp: Optional[datetime] = None):
        """Add market data point for rolling analysis"""
        if timestamp is None:
            timestamp = datetime.now()
            
        self.price_history.append((timestamp, price))
        self.volume_history.append((timestamp, volume))
        
        volatility_window = max(1, min(20, len(self.price_history)))
        if len(self.price_history) >= volatility_window:
            prices = [p[1] for p in list(self.price_history)[-volatility_window:]]
            if len(prices) > 0:
                mean_price = np.mean(prices)
                if mean_price != 0:
                    volatility = np.std(prices) / mean_price
                else:
                    volatility = 0.0
                self.volatility_history.append((timestamp, volatility))
    
    def analyze_spike(self, spike_data: Dict) -> SpikeRecord:
        """Analyze a detected spike and create comprehensive record"""
        timestamp = spike_data.get('timestamp', datetime.now())
        
        spike_record = SpikeRecord(
            timestamp=timestamp,
            symbol=spike_data['symbol'],
            spike_type=spike_data['type'],
            magnitude=spike_data['magnitude'],
            duration=spike_data.get('duration', 0),
            price_at_spike=spike_data['price'],
            volume_at_spike=spike_data.get('volume', 0),
            rsi_at_spike=spike_data.get('rsi', 50),
            bollinger_position=spike_data.get('bollinger_position', 0.5),
            market_volatility=self._get_current_volatility(),
            time_of_day=timestamp.hour,
            day_of_week=timestamp.weekday(),
            obv_at_spike=spike_data.get('obv', 0),
            price_roc=spike_data.get('price_roc', 0),
            rsi_roc=spike_data.get('rsi_roc', 0),
            obv_roc=spike_data.get('obv_roc', 0),
            bollinger_pos_roc=spike_data.get('bollinger_pos_roc', 0),
            percent_b_roc=spike_data.get('percent_b_roc', 0),
            vwap_roc=spike_data.get('vwap_roc', 0),
            volume_roc=spike_data.get('volume_roc', 0),
            mfi_at_spike=spike_data.get('mfi', 50),  # MFI value at spike
            mfi_roc=spike_data.get('mfi_roc', 0)  # MFI rate of change
        )
        
        # Calculate statistics
        spike_record.statistical_z_score = self._calculate_statistical_significance(spike_record)
        spike_record.trend_context = self._analyze_trend_context()
        
        # Calculate spike quality
        if self.is_trained and len(self.spike_history) >= 100:
            spike_record.spike_quality_score = self._predict_spike_quality(spike_record)
        else:
            spike_record.spike_quality_score = self._calculate_z_score_probability(spike_record)
        
        # Calculate strength gradient and price impact
        spike_record.strength_gradient = self._calculate_strength_gradient(spike_record)
        spike_record.price_impact = self._calculate_price_impact(spike_record)
        
        # Identify root spikes
        self._identify_root_spike(spike_record)
        
        # Detect ramping effect
        self._detect_ramping_effect(spike_record)
        
        # NEW: Detect spike synergies
        self._detect_spike_synergies(spike_record)
        
        # NEW: Detect anti-patterns
        self._detect_anti_patterns(spike_record)
        
        # NEW: Calculate combination quality score
        spike_record.combination_quality_score = self._calculate_combination_quality(spike_record)
        
        # NEW: Update trend windows with this spike
        self.trend_window_manager.update_windows(
            spike_record.symbol, 
            spike_record, 
            spike_record.price_at_spike
        )
        
        # Add to history
        self.spike_history.append(spike_record)
        self._update_rolling_statistics()
        
        # Periodic model retraining
        if len(self.spike_history) % self.config.retrain_frequency == 0:
            self._retrain_models()
        
        # Clean up expired spikes
        self.quality_gate.clear_expired_spikes()
        
        return spike_record
    
    def _detect_spike_synergies(self, spike_record: SpikeRecord):
        """
        NEW: Detect synergistic spike combinations based on the chart
        
        Looks for co-occurring spikes that work together for stronger signals.
        FIXED: Also checks confirming metrics within the SAME spike record.
        """
        try:
            spike_type = spike_record.spike_type
            
            # Check if this spike type has defined synergy partners
            if spike_type not in self.synergy_rules:
                return
            
            synergy_rule = self.synergy_rules[spike_type]
            partner_types = synergy_rule['partners']
            
            # FIX: First check if the current spike HAS confirming partner metrics
            self._check_internal_synergies(spike_record, partner_types, synergy_rule)
            
            # Then look for recent partner spikes in history within time window
            time_window = timedelta(seconds=self.config.synergy_time_window_seconds)
            cutoff_time = spike_record.timestamp - time_window
            
            spike_history_snapshot = list(self.spike_history)
            recent_spikes = [
                s for s in spike_history_snapshot[-20:]
                if s.timestamp > cutoff_time and s.spike_type in partner_types
            ]
            
            # Process historical partner spikes
            for partner_spike in recent_spikes:
                synergy_score = self._calculate_synergy_score(
                    spike_record, partner_spike, synergy_rule
                )
                
                if synergy_score >= self.config.min_synergy_score:
                    # Valid synergy detected!
                    if partner_spike.spike_type not in spike_record.synergy_partners:
                        spike_record.synergy_partners.append(partner_spike.spike_type)
                    spike_record.synergy_score = max(spike_record.synergy_score, synergy_score)
                    
                    # Create synergy pattern record
                    synergy_pattern = SynergyPattern(
                        primary_spike_type=spike_type,
                        partner_spike_types=[partner_spike.spike_type],
                        synergy_name=f"{spike_type}+{partner_spike.spike_type}",
                        synergy_score=synergy_score,
                        timestamp=spike_record.timestamp,
                        reason=synergy_rule['reason'],
                        optimal_ratio_met=self._check_optimal_ratio(
                            spike_record, partner_spike, synergy_rule
                        )
                    )
                    
                    self.synergy_history.append(synergy_pattern)
                    
                    self.logger.info(
                        f"🤝 SYNERGY DETECTED: {synergy_pattern.synergy_name} on {spike_record.symbol} | "
                        f"Score: {synergy_score:.3f} | "
                        f"Reason: {synergy_pattern.reason} | "
                        f"Optimal Ratio: {'✓' if synergy_pattern.optimal_ratio_met else '✗'}"
                    )
                    
        except Exception as e:
            self.logger.error(f"Error detecting spike synergies: {e}")
    
    def _check_internal_synergies(self, spike_record: SpikeRecord, 
                                   partner_types: List[str], synergy_rule: Dict):
        """
        NEW: Check if current spike record contains confirming partner metrics
        
        Example: price_roc spike with high volume_roc = synergy without needing
        a separate volume_roc spike event
        """
        try:
            # Map spike types to their ROC fields in the spike record
            metric_mapping = {
                'price_roc': 'price_roc',
                'volume_roc': 'volume_roc',
                'rsi_roc': 'rsi_roc',
                'obv_roc': 'obv_roc',
                'bollinger_pos_roc': 'bollinger_pos_roc',
                'percent_b_roc': 'percent_b_roc',
                'vwap_roc': 'vwap_roc',
                'mfi_roc': 'mfi_roc'  # MFI ROC
            }
            
            for partner_type in partner_types:
                if partner_type in metric_mapping:
                    metric_name = metric_mapping[partner_type]
                    metric_value = getattr(spike_record, metric_name, None)
                    
                    # Check if this metric is strong enough to count as synergy
                    if metric_value is not None and abs(metric_value) >= 1.5:
                        # Calculate internal synergy score
                        synergy_score = self._calculate_internal_synergy_score(
                            spike_record, partner_type, metric_value, synergy_rule
                        )
                        
                        if synergy_score >= self.config.min_synergy_score:
                            # Add partner to synergy list
                            if partner_type not in spike_record.synergy_partners:
                                spike_record.synergy_partners.append(partner_type)
                            spike_record.synergy_score = max(spike_record.synergy_score, synergy_score)
                            
                            # Create synergy pattern record
                            synergy_pattern = SynergyPattern(
                                primary_spike_type=spike_record.spike_type,
                                partner_spike_types=[partner_type],
                                synergy_name=f"{spike_record.spike_type}+{partner_type}",
                                synergy_score=synergy_score,
                                timestamp=spike_record.timestamp,
                                reason=synergy_rule['reason'],
                                optimal_ratio_met=self._check_internal_optimal_ratio(
                                    spike_record, partner_type, metric_value, synergy_rule
                                )
                            )
                            
                            self.synergy_history.append(synergy_pattern)
                            
                            self.logger.info(
                                f"🤝 INTERNAL SYNERGY: {synergy_pattern.synergy_name} on {spike_record.symbol} | "
                                f"Score: {synergy_score:.3f} | "
                                f"Metric: {partner_type}={metric_value:.2f} | "
                                f"Reason: {synergy_pattern.reason}"
                            )
                            
        except Exception as e:
            self.logger.error(f"Error checking internal synergies: {e}")
    
    def _calculate_internal_synergy_score(self, spike_record: SpikeRecord,
                                          partner_type: str, metric_value: float,
                                          synergy_rule: Dict) -> float:
        """Calculate synergy score for internal metrics within the same spike"""
        try:
            score = 0.0
            
            # Factor 1: Both primary spike and partner metric are strong (0.4 weight)
            if spike_record.magnitude >= 2.0 and abs(metric_value) >= 2.0:
                score += 0.4
            elif spike_record.magnitude >= 1.5 or abs(metric_value) >= 1.5:
                score += 0.2
            
            # Factor 2: Same direction (both positive or both negative) (0.3 weight)
            if spike_record.magnitude * metric_value > 0:
                score += 0.3
            
            # Factor 3: Good individual quality score (0.3 weight)
            primary_quality = spike_record.spike_quality_score or 0.0
            score += 0.3 * primary_quality
            
            return min(1.0, score)
            
        except Exception as e:
            self.logger.error(f"Error calculating internal synergy score: {e}")
            return 0.0
    
    def _check_internal_optimal_ratio(self, spike_record: SpikeRecord,
                                      partner_type: str, metric_value: float,
                                      synergy_rule: Dict) -> bool:
        """Check if internal metrics meet optimal ratio criteria"""
        try:
            optimal_ratio = synergy_rule.get('optimal_ratio', '')
            
            # Price + Volume: volume should be 2x+ of price magnitude
            if 'price_spike + 2x volume spike' in optimal_ratio:
                if spike_record.spike_type == 'price_roc' and partner_type == 'volume_roc':
                    return abs(metric_value) >= abs(spike_record.magnitude) * 1.5
            
            # 3x volume: volume magnitude should be very high
            if '3x avg volume' in optimal_ratio:
                return abs(metric_value) >= 2.5
            
            # Both rising (same positive direction)
            if 'RSI rising + %B moving' in optimal_ratio or 'both accelerating up' in optimal_ratio:
                return (spike_record.magnitude > 0 and metric_value > 0)
            
            return True  # Default to True if no specific check
            
        except Exception as e:
            self.logger.error(f"Error checking internal optimal ratio: {e}")
            return False
    
    def _calculate_synergy_score(self, primary_spike: SpikeRecord, 
                                  partner_spike: SpikeRecord, 
                                  synergy_rule: Dict) -> float:
        """Calculate synergy score between two spikes"""
        try:
            score = 0.0
            
            # Factor 1: Both spikes have high magnitude (0.3 weight)
            if primary_spike.magnitude >= 2.0 and partner_spike.magnitude >= 2.0:
                score += 0.3
            elif primary_spike.magnitude >= 1.5 or partner_spike.magnitude >= 1.5:
                score += 0.15
            
            # Factor 2: Temporal proximity (0.2 weight)
            time_diff = abs((primary_spike.timestamp - partner_spike.timestamp).total_seconds())
            if time_diff < 30:  # Very close in time
                score += 0.2
            elif time_diff < 60:
                score += 0.1
            
            # Factor 3: Both have good individual quality scores (0.3 weight)
            primary_quality = primary_spike.spike_quality_score or 0.0
            partner_quality = partner_spike.spike_quality_score or 0.0
            avg_quality = (primary_quality + partner_quality) / 2.0
            score += 0.3 * avg_quality
            
            # Factor 4: Same trend context (0.2 weight)
            if primary_spike.trend_context == partner_spike.trend_context:
                score += 0.2
            
            return min(1.0, score)
            
        except Exception as e:
            self.logger.error(f"Error calculating synergy score: {e}")
            return 0.0
    
    def _check_optimal_ratio(self, primary_spike: SpikeRecord,
                            partner_spike: SpikeRecord,
                            synergy_rule: Dict) -> bool:
        """Check if spike combination meets optimal ratio criteria"""
        try:
            optimal_ratio = synergy_rule.get('optimal_ratio', '')
            
            # Price + Volume: volume should be 2x+ of price magnitude
            if 'price_spike + 2x volume spike' in optimal_ratio:
                if primary_spike.spike_type == 'price_roc' and partner_spike.spike_type == 'volume_roc':
                    return abs(partner_spike.magnitude) >= abs(primary_spike.magnitude) * 1.5
            
            # OBV leading: OBV spike should occur before price spike
            if 'OBV spike BEFORE price spike' in optimal_ratio:
                if primary_spike.spike_type == 'obv_roc' and partner_spike.spike_type == 'price_roc':
                    return partner_spike.timestamp > primary_spike.timestamp
            
            # RSI + %B: both should be rising
            if 'RSI rising + %B moving' in optimal_ratio:
                return (primary_spike.magnitude > 0 and partner_spike.magnitude > 0)
            
            # 3x volume: volume magnitude should be very high
            if '3x avg volume' in optimal_ratio:
                return abs(partner_spike.magnitude) >= 2.5
            
            return True  # Default to True if no specific check
            
        except Exception as e:
            self.logger.error(f"Error checking optimal ratio: {e}")
            return False
    
    def _detect_anti_patterns(self, spike_record: SpikeRecord):
        """
        NEW: Detect anti-patterns (fake spikes) based on the chart
        
        Identifies divergences and conditions that indicate false signals
        """
        try:
            spike_type = spike_record.spike_type
            anti_patterns_detected = []
            
            # Get synergy rule for this spike type
            if spike_type not in self.synergy_rules:
                return
            
            synergy_rule = self.synergy_rules[spike_type]
            anti_pattern_desc = synergy_rule.get('anti_pattern', '')
            
            # ANTI-PATTERN 1: Price spike + volume DROP
            if spike_type == 'price_roc' and 'volume DROP' in anti_pattern_desc:
                if spike_record.volume_roc is not None and spike_record.volume_roc < -0.5:
                    severity = min(1.0, abs(spike_record.volume_roc) / 2.0)
                    anti_pattern = AntiPattern(
                        spike_type=spike_type,
                        anti_pattern_type='price_volume_divergence',
                        timestamp=spike_record.timestamp,
                        reason='Price spike with volume DROP - likely fake move',
                        severity=severity
                    )
                    anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 2: RSI >70 + price spike (exhaustion)
            if spike_type == 'rsi_roc' and 'RSI >70' in anti_pattern_desc:
                if spike_record.rsi_at_spike > 70 and spike_record.price_roc and spike_record.price_roc > 0:
                    severity = min(1.0, (spike_record.rsi_at_spike - 70) / 30.0)
                    anti_pattern = AntiPattern(
                        spike_type=spike_type,
                        anti_pattern_type='rsi_exhaustion',
                        timestamp=spike_record.timestamp,
                        reason=f'RSI overbought ({spike_record.rsi_at_spike:.1f}) + price spike = exhaustion',
                        severity=severity
                    )
                    anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 3: OBV falls while price rises (divergence = reversal)
            if spike_type == 'obv_roc' and 'divergence' in anti_pattern_desc:
                if (spike_record.obv_roc is not None and spike_record.obv_roc < -0.3 and
                    spike_record.price_roc is not None and spike_record.price_roc > 0.3):
                    severity = min(1.0, abs(spike_record.obv_roc + spike_record.price_roc) / 2.0)
                    anti_pattern = AntiPattern(
                        spike_type=spike_type,
                        anti_pattern_type='obv_price_divergence',
                        timestamp=spike_record.timestamp,
                        reason='OBV falling while price rising - smart money exiting',
                        severity=severity
                    )
                    anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 4: %B >0.9 (near top, about to reverse)
            if spike_type == 'bollinger_pos_roc' and '%B >0.9' in anti_pattern_desc:
                if spike_record.bollinger_position > 0.9:
                    severity = min(1.0, (spike_record.bollinger_position - 0.9) / 0.1)
                    anti_pattern = AntiPattern(
                        spike_type=spike_type,
                        anti_pattern_type='bollinger_overextension',
                        timestamp=spike_record.timestamp,
                        reason=f'%B at {spike_record.bollinger_position:.2f} - near upper band, reversal risk',
                        severity=severity
                    )
                    anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 5: %B oscillating 0.4-0.6 (choppy)
            if spike_type == 'percent_b_roc' and 'choppy' in anti_pattern_desc:
                if 0.4 <= spike_record.bollinger_position <= 0.6:
                    severity = 0.4  # Moderate severity for choppiness
                    anti_pattern = AntiPattern(
                        spike_type=spike_type,
                        anti_pattern_type='choppy_price_action',
                        timestamp=spike_record.timestamp,
                        reason=f'%B at {spike_record.bollinger_position:.2f} - choppy midrange',
                        severity=severity
                    )
                    anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 6: Price below VWAP + trying to spike
            if spike_type == 'vwap_roc' and 'Price below VWAP' in anti_pattern_desc:
                # Assuming price is below VWAP if VWAP ROC is negative
                if spike_record.vwap_roc is not None and spike_record.vwap_roc < -0.2:
                    if spike_record.price_roc is not None and spike_record.price_roc > 0.3:
                        severity = 0.6
                        anti_pattern = AntiPattern(
                            spike_type=spike_type,
                            anti_pattern_type='vwap_resistance',
                            timestamp=spike_record.timestamp,
                            reason='Price below VWAP trying to spike - gets sold into',
                            severity=severity
                        )
                        anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 7: Low volume + spike = noise
            if spike_type == 'volume_roc' and 'Low volume' in anti_pattern_desc:
                if spike_record.volume_roc is not None and abs(spike_record.volume_roc) < 0.5:
                    if spike_record.price_roc is not None and abs(spike_record.price_roc) > 0.5:
                        severity = 0.5
                        anti_pattern = AntiPattern(
                            spike_type=spike_type,
                            anti_pattern_type='low_volume_spike',
                            timestamp=spike_record.timestamp,
                            reason='Low volume with price spike - likely noise',
                            severity=severity
                        )
                        anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 8: MFI Overbought Without Volume
            if spike_type == 'mfi_roc' and 'MFI flat while RSI high' in anti_pattern_desc:
                if (spike_record.mfi_at_spike is not None and spike_record.mfi_at_spike > 80 and
                    spike_record.volume_roc is not None and spike_record.volume_roc < 0):
                    severity = 0.8
                    anti_pattern = AntiPattern(
                        spike_type=spike_type,
                        anti_pattern_type='mfi_overbought_no_volume',
                        timestamp=spike_record.timestamp,
                        reason=f'MFI overbought ({spike_record.mfi_at_spike:.1f}) on declining volume - likely reversal',
                        severity=severity
                    )
                    anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 9: RSI/MFI Divergence
            if (spike_record.rsi_at_spike is not None and spike_record.rsi_at_spike > 70 and
                spike_record.mfi_at_spike is not None and spike_record.mfi_at_spike < 50):
                severity = 0.6
                anti_pattern = AntiPattern(
                    spike_type=spike_type,
                    anti_pattern_type='rsi_mfi_divergence',
                    timestamp=spike_record.timestamp,
                    reason=f'RSI={spike_record.rsi_at_spike:.1f} high but MFI={spike_record.mfi_at_spike:.1f} low - weak rally',
                    severity=severity
                )
                anti_patterns_detected.append(anti_pattern)
            
            # ANTI-PATTERN 10: MFI Exhaustion
            if (spike_record.mfi_at_spike is not None and spike_record.mfi_at_spike > 80 and
                spike_record.mfi_roc is not None and spike_record.mfi_roc < -0.5):
                severity = 0.9
                anti_pattern = AntiPattern(
                    spike_type=spike_type,
                    anti_pattern_type='mfi_exhaustion',
                    timestamp=spike_record.timestamp,
                    reason=f'MFI at {spike_record.mfi_at_spike:.1f} falling (ROC={spike_record.mfi_roc:.2f}) - momentum exhaustion',
                    severity=severity
                )
                anti_patterns_detected.append(anti_pattern)
            
            # Update spike record with anti-patterns
            if anti_patterns_detected:
                spike_record.has_anti_pattern = True
                spike_record.anti_pattern_flags = [ap.anti_pattern_type for ap in anti_patterns_detected]
                
                # Store in history
                for anti_pattern in anti_patterns_detected:
                    self.anti_pattern_history.append(anti_pattern)
                
                # Log anti-patterns
                for anti_pattern in anti_patterns_detected:
                    self.logger.warning(
                        f"⚠️ ANTI-PATTERN: {anti_pattern.anti_pattern_type} on {spike_record.symbol} | "
                        f"Spike: {spike_type} | "
                        f"Severity: {anti_pattern.severity:.2f} | "
                        f"Reason: {anti_pattern.reason}"
                    )
                    
        except Exception as e:
            self.logger.error(f"Error detecting anti-patterns: {e}")
    
    def _calculate_combination_quality(self, spike_record: SpikeRecord) -> float:
        """
        NEW: Calculate overall quality score combining:
        - Individual spike quality
        - Synergy score (if present)
        - Anti-pattern penalty (if present)
        """
        try:
            base_quality = spike_record.spike_quality_score or 0.0
            
            # Synergy bonus (up to +30%)
            synergy_bonus = 0.0
            if spike_record.synergy_score > 0:
                synergy_bonus = min(0.3, spike_record.synergy_score * 0.3)
            
            # Anti-pattern penalty (up to -50%)
            anti_pattern_penalty = 0.0
            if spike_record.has_anti_pattern:
                # Average severity of all anti-patterns
                avg_severity = 0.0
                if spike_record.anti_pattern_flags:
                    severities = []
                    for ap in list(self.anti_pattern_history)[-10:]:
                        if ap.spike_type == spike_record.spike_type and ap.timestamp == spike_record.timestamp:
                            severities.append(ap.severity)
                    if severities:
                        avg_severity = np.mean(severities)
                
                anti_pattern_penalty = avg_severity * 0.5
            
            # Combined score
            combination_score = base_quality + synergy_bonus - anti_pattern_penalty
            combination_score = max(0.0, min(1.0, combination_score))
            
            return float(combination_score)
            
        except Exception as e:
            self.logger.error(f"Error calculating combination quality: {e}")
            return spike_record.spike_quality_score or 0.0
    
    def can_use_for_signal(self, spike_record: SpikeRecord) -> Tuple[bool, str]:
        """
        Check if spike can be used for buy signal
        
        NEW: Also checks for anti-patterns
        """
        # First check anti-patterns
        if spike_record.has_anti_pattern:
            # Calculate average severity
            severities = []
            for ap in list(self.anti_pattern_history)[-10:]:
                if ap.spike_type == spike_record.spike_type and ap.timestamp == spike_record.timestamp:
                    severities.append(ap.severity)
            
            if severities:
                avg_severity = np.mean(severities)
                if avg_severity >= self.config.anti_pattern_severity_threshold:
                    return False, f"Anti-pattern detected (severity: {avg_severity:.2f})"
        
        # Then check quality gate
        return self.quality_gate.can_use_spike(spike_record)
    
    def _calculate_strength_gradient(self, spike_record: SpikeRecord) -> float:
        """Calculate strength gradient (rate of change of magnitude)"""
        try:
            spike_history_snapshot = list(self.spike_history)
            recent_spikes = [
                s for s in spike_history_snapshot[-10:]
                if s.spike_type == spike_record.spike_type
            ]
            
            if len(recent_spikes) < 2:
                return 0.0
            
            magnitudes = [s.magnitude for s in recent_spikes] + [spike_record.magnitude]
            
            if len(magnitudes) < 2:
                return 0.0
            
            gradient = magnitudes[-1] - magnitudes[-2]
            
            if abs(magnitudes[-2]) > 0.01:
                gradient = gradient / abs(magnitudes[-2])
            
            return float(gradient)
            
        except Exception as e:
            self.logger.error(f"Error calculating strength gradient: {e}")
            return 0.0
    
    def _calculate_price_impact(self, spike_record: SpikeRecord) -> float:
        """Calculate price impact following the spike"""
        try:
            if len(self.price_history) < 2:
                return 0.0
            
            current_price = spike_record.price_at_spike
            recent_prices = [p[1] for p in list(self.price_history)[-10:]]
            
            if len(recent_prices) < 2:
                return 0.0
            
            price_5min_ago = recent_prices[max(0, len(recent_prices) - 5)]
            
            if price_5min_ago == 0:
                return 0.0
            
            impact = ((current_price - price_5min_ago) / price_5min_ago) * 100
            return float(impact)
            
        except Exception as e:
            self.logger.error(f"Error calculating price impact: {e}")
            return 0.0
    
    def _identify_root_spike(self, spike_record: SpikeRecord):
        """Identify if spike is a 'root spike' (major price-moving event)"""
        try:
            is_root = False
            root_score = 0.0
            
            if spike_record.magnitude >= self.config.root_spike_min_magnitude:
                root_score += 0.3
            
            if spike_record.spike_quality_score >= self.config.root_spike_min_quality:
                root_score += 0.3
            
            if spike_record.strength_gradient > 0.1:
                root_score += 0.2
            
            if abs(spike_record.price_impact) > 0.5:
                root_score += 0.2
            
            if self.root_model_trained:
                try:
                    features = self._extract_root_spike_features(spike_record).reshape(1, -1)
                    features_scaled = self.root_scaler.transform(features)
                    probabilities = self.root_spike_classifier.predict_proba(features_scaled)
                    ml_root_score = probabilities[0][1] if len(probabilities[0]) > 1 else root_score
                    root_score = (0.4 * root_score) + (0.6 * ml_root_score)
                except:
                    pass
            
            spike_record.is_root_spike = root_score >= 0.6
            spike_record.root_spike_score = float(root_score)
            
            if spike_record.is_root_spike:
                self.logger.info(
                    f"🌟 ROOT SPIKE DETECTED: {spike_record.spike_type} on {spike_record.symbol} | "
                    f"Magnitude: {spike_record.magnitude:.2f}, Quality: {spike_record.spike_quality_score:.3f}, "
                    f"Root Score: {root_score:.3f}"
                )
            
        except Exception as e:
            self.logger.error(f"Error identifying root spike: {e}")
    
    def _extract_root_spike_features(self, spike_record: SpikeRecord) -> np.array:
        """Extract features for root spike classification"""
        features = [
            spike_record.magnitude,
            spike_record.spike_quality_score or 0.0,
            spike_record.statistical_z_score or 0.0,
            spike_record.strength_gradient,
            spike_record.price_impact,
            spike_record.market_volatility,
            1.0 if spike_record.is_ramping_spike else 0.0,
            float(spike_record.prior_spike_count) / 10.0,
            spike_record.ramp_momentum,
            abs(spike_record.price_roc or 0.0),
            abs(spike_record.rsi_roc or 0.0),
            abs(spike_record.obv_roc or 0.0)
        ]
        return np.array(features)
    
    def _detect_ramping_effect(self, current_spike: SpikeRecord):
        """Detect if current spike is part of a ramping sequence"""
        try:
            lookback_time = current_spike.timestamp - timedelta(minutes=self.config.ramp_lookback_minutes)
            spike_history_snapshot = list(self.spike_history)
            
            recent_spikes = [
                s for s in spike_history_snapshot
                if s.spike_type == current_spike.spike_type and
                s.timestamp > lookback_time and
                s.magnitude >= self.config.ramp_magnitude_threshold
            ]
            
            current_spike.prior_spike_count = len(recent_spikes)
            
            if len(recent_spikes) >= self.config.min_spikes_for_ramp:
                current_spike.is_ramping_spike = True
                magnitudes = [s.magnitude for s in recent_spikes]
                current_spike.ramp_position = len(recent_spikes)
                
                if len(magnitudes) > 1:
                    x = np.arange(len(magnitudes))
                    slope = np.polyfit(x, magnitudes, 1)[0]
                    current_spike.ramp_momentum = float(slope)
                
                if recent_spikes:
                    first_spike_time = recent_spikes[0].timestamp.strftime('%Y%m%d%H%M%S')
                    current_spike.ramp_sequence_id = f"{current_spike.symbol}_{current_spike.spike_type}_{first_spike_time}"
                    
                    for spike in recent_spikes:
                        spike.is_ramping_spike = True
                        spike.ramp_sequence_id = current_spike.ramp_sequence_id
            
        except Exception as e:
            self.logger.error(f"Error detecting ramping effect: {e}")
    
    def _get_current_volatility(self) -> float:
        """Get current market volatility"""
        if len(self.volatility_history) == 0:
            return 0.0
        return self.volatility_history[-1][1] if self.volatility_history else 0.0
    
    def _calculate_statistical_significance(self, spike_record: SpikeRecord) -> float:
        """Calculate statistical z-score for spike significance"""
        try:
            spike_history_snapshot = list(self.spike_history)
            cutoff_time = spike_record.timestamp - timedelta(hours=self.config.rolling_window_hours)
            
            recent_spikes = [
                s for s in spike_history_snapshot[-100:]
                if s.spike_type == spike_record.spike_type and
                s.timestamp > cutoff_time
            ]
            
            if len(recent_spikes) < 10:
                return 0.0
            
            magnitudes = [s.magnitude for s in recent_spikes]
            mean_magnitude = np.mean(magnitudes)
            std_magnitude = np.std(magnitudes)
            
            if std_magnitude == 0:
                return 0.0
            
            z_score = (spike_record.magnitude - mean_magnitude) / std_magnitude
            return abs(z_score)
            
        except Exception as e:
            self.logger.error(f"Error calculating statistical significance: {e}")
            return 0.0
    
    def _analyze_trend_context(self) -> str:
        """Analyze current market trend context"""
        try:
            long_ma_period = max(1, int(self.trend_analyzer['long_ma_period']))
            short_ma_period = max(1, int(self.trend_analyzer['short_ma_period']))
            
            if len(self.price_history) < long_ma_period:
                return 'insufficient_data'
            
            prices = [p[1] for p in list(self.price_history)]
            
            if len(prices) < long_ma_period:
                return 'insufficient_data'
            
            short_ma = np.mean(prices[-short_ma_period:])
            long_ma = np.mean(prices[-long_ma_period:])
            
            trend_strength = abs(short_ma - long_ma) / long_ma if long_ma != 0 else 0
            
            if trend_strength < self.trend_analyzer['trend_strength_threshold']:
                return 'sideways'
            elif short_ma > long_ma:
                return 'uptrend'
            else:
                return 'downtrend'
                
        except Exception as e:
            self.logger.error(f"Error analyzing trend context: {e}")
            return 'unknown'
    
    def _extract_features(self, spike_record: SpikeRecord) -> np.array:
        """
        Extract features for ML model
        
        NEW: Includes synergy and anti-pattern features
        """
        features = [
            spike_record.magnitude,
            spike_record.duration,
            spike_record.rsi_at_spike,
            spike_record.bollinger_position,
            spike_record.market_volatility,
            spike_record.time_of_day / 24.0,
            spike_record.day_of_week / 7.0,
            spike_record.statistical_z_score or 0.0,
            spike_record.obv_at_spike or 0.0,
            spike_record.price_roc or 0.0,
            spike_record.rsi_roc or 0.0,
            spike_record.obv_roc or 0.0,
            spike_record.bollinger_pos_roc or 0.0,
            spike_record.volume_roc or 0.0,
            1.0 if spike_record.trend_context == 'uptrend' else 0.0,
            1.0 if spike_record.trend_context == 'downtrend' else 0.0,
            1.0 if spike_record.spike_type == 'price_roc' else 0.0,
            1.0 if spike_record.spike_type == 'rsi_roc' else 0.0,
            1.0 if spike_record.spike_type == 'obv_roc' else 0.0,
            1.0 if spike_record.spike_type == 'bollinger_pos_roc' else 0.0,
            1.0 if spike_record.spike_type == 'volume_roc' else 0.0,
            1.0 if spike_record.is_ramping_spike else 0.0,
            float(spike_record.prior_spike_count) / 10.0,
            float(spike_record.ramp_position) / 10.0,
            spike_record.ramp_momentum,
            spike_record.strength_gradient,
            spike_record.price_impact,
            # NEW: Synergy and anti-pattern features
            spike_record.synergy_score,
            1.0 if len(spike_record.synergy_partners) > 0 else 0.0,
            float(len(spike_record.synergy_partners)) / 3.0,
            1.0 if spike_record.has_anti_pattern else 0.0,
            float(len(spike_record.anti_pattern_flags)) / 3.0,
            spike_record.combination_quality_score
        ]
        return np.array(features)
    
    def _calculate_z_score_probability(self, spike_record: SpikeRecord) -> float:
        """Calculate probability based on z-score"""
        try:
            z_score = spike_record.statistical_z_score or 0.0
            
            if z_score < 1.5:
                prob = 0.0
            elif z_score < 2.5:
                prob = (z_score - 1.5) * 0.7
            else:
                import math
                prob = 0.5 + 0.5 / (1.0 + math.exp(-(z_score - 3.0)))
            
            if spike_record.is_ramping_spike:
                ramp_bonus = min(0.2, spike_record.prior_spike_count * 0.05)
                prob = min(0.95, prob + ramp_bonus)
            
            roc_bonus = 0.0
            if spike_record.price_roc and abs(spike_record.price_roc) > 0.05:
                roc_bonus += min(0.1, abs(spike_record.price_roc) * 2)
            if spike_record.rsi_roc and abs(spike_record.rsi_roc) > 0.05:
                roc_bonus += min(0.1, abs(spike_record.rsi_roc) * 2)
            
            prob = min(0.95, prob + roc_bonus)
            return float(prob)
            
        except Exception as e:
            self.logger.error(f"Error calculating z-score probability: {e}")
            return 0.0
    
    def _predict_spike_quality(self, spike_record: SpikeRecord) -> float:
        """Predict spike quality using trained ML model"""
        try:
            features = self._extract_features(spike_record).reshape(1, -1)
            features_scaled = self.scaler.transform(features)
            probabilities = self.quality_classifier.predict_proba(features_scaled)
            ml_prob = probabilities[0][1] if len(probabilities[0]) > 1 else 0.5
            z_prob = self._calculate_z_score_probability(spike_record)
            combined_prob = (0.7 * ml_prob) + (0.3 * z_prob)
            return float(combined_prob)
        except Exception as e:
            self.logger.error(f"Error predicting spike quality: {e}")
            return self._calculate_z_score_probability(spike_record)
    
    def update_spike_outcome(self, spike_timestamp: datetime, profitable: bool, profit_percentage: float):
        """Update spike outcome after evaluation period"""
        for spike in list(self.spike_history):
            if spike.timestamp == spike_timestamp:
                spike.outcome_profitable = profitable
                spike.outcome_score = profit_percentage
                break
    
    def _retrain_models(self):
        """
        Retrain ML models with latest spike data
        
        NEW: Also trains combination classifier
        """
        try:
            spike_history_snapshot = list(self.spike_history)
            labeled_spikes = [s for s in spike_history_snapshot if s.outcome_profitable is not None]
            
            if len(labeled_spikes) < self.config.min_spike_samples:
                self.logger.info(f"Insufficient labeled data: {len(labeled_spikes)}")
                return
            
            # Train quality classifier
            X = np.array([self._extract_features(spike) for spike in labeled_spikes])
            y = np.array([1 if spike.outcome_profitable else 0 for spike in labeled_spikes])
            
            X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
            
            X_train_scaled = self.scaler.fit_transform(X_train)
            X_test_scaled = self.scaler.transform(X_test)
            
            self.quality_classifier.fit(X_train_scaled, y_train)
            
            y_pred = self.quality_classifier.predict(X_test_scaled)
            accuracy = accuracy_score(y_test, y_pred)
            
            profitable_count = sum(1 for s in labeled_spikes if s.outcome_profitable)
            unprofitable_count = len(labeled_spikes) - profitable_count
            
            # Get feature importance
            feature_importance = self.quality_classifier.feature_importances_
            feature_names = [
                'magnitude', 'duration', 'rsi', 'bollinger_pos', 'volatility',
                'time_of_day', 'day_of_week', 'z_score', 'obv', 'price_roc',
                'rsi_roc', 'obv_roc', 'bollinger_pos_roc', 'volume_roc',
                'uptrend', 'downtrend', 'is_price_roc', 'is_rsi_roc',
                'is_obv_roc', 'is_bollinger_roc', 'is_volume_roc',
                'is_ramping', 'prior_spike_count', 'ramp_position', 'ramp_momentum',
                'strength_gradient', 'price_impact',
                'synergy_score', 'has_synergy', 'synergy_count',
                'has_anti_pattern', 'anti_pattern_count', 'combination_quality'
            ]
            
            # Get top 5 most important features
            top_indices = np.argsort(feature_importance)[-5:]
            top_features = [(feature_names[i] if i < len(feature_names) else f'feature_{i}', 
                           feature_importance[i]) for i in top_indices]
            
            self.logger.info("=" * 80)
            self.logger.info(f"ML MODEL TRAINED SUCCESSFULLY")
            self.logger.info(f"   Accuracy: {accuracy:.3f} ({accuracy*100:.1f}%)")
            self.logger.info(f"   Training samples: {len(labeled_spikes)} ({profitable_count} profitable, {unprofitable_count} unprofitable)")
            self.logger.info(f"   Top 5 Features: {', '.join([f'{name}={imp:.3f}' for name, imp in reversed(top_features)])}")
            
            # Train root spike classifier
            root_labeled = [(spike, spike.outcome_score > 1.5) for spike in labeled_spikes 
                           if spike.outcome_score is not None]
            
            if len(root_labeled) >= 30:
                X_root = np.array([self._extract_root_spike_features(spike) for spike, _ in root_labeled])
                y_root = np.array([1 if is_root else 0 for _, is_root in root_labeled])
                
                X_root_train, X_root_test, y_root_train, y_root_test = train_test_split(
                    X_root, y_root, test_size=0.2, random_state=42
                )
                
                X_root_train_scaled = self.root_scaler.fit_transform(X_root_train)
                X_root_test_scaled = self.root_scaler.transform(X_root_test)
                
                self.root_spike_classifier.fit(X_root_train_scaled, y_root_train)
                
                y_root_pred = self.root_spike_classifier.predict(X_root_test_scaled)
                root_accuracy = accuracy_score(y_root_test, y_root_pred)
                
                self.root_model_trained = True
                self.logger.info(f"   Root Spike Model Accuracy: {root_accuracy:.3f} ({root_accuracy*100:.1f}%)")
            
            # NEW: Train trend sequence models
            self._train_trend_models(labeled_spikes)
            
            self.logger.info("=" * 80)
            self.is_trained = True
            
        except Exception as e:
            self.logger.error(f"Error retraining models: {e}")
    
    def _train_trend_models(self, labeled_spikes: List[SpikeRecord]):
        """Train trend sequence analysis ML models"""
        try:
            # Filter spikes with trend phase labels
            trend_labeled = [s for s in labeled_spikes if s.trend_phase is not None]
            
            if len(trend_labeled) < 30:
                self.logger.debug(f"Insufficient trend-labeled data: {len(trend_labeled)}")
                return
            
            # Train piggyback phase classifier (exhaustion vs continuation)
            piggyback_spikes = [s for s in trend_labeled if s.trend_phase in ['piggyback', 'exhaustion']]
            
            if len(piggyback_spikes) >= 20:
                X_piggyback = np.array([self._extract_trend_features(s) for s in piggyback_spikes])
                y_piggyback = np.array([1 if s.trend_phase == 'exhaustion' else 0 for s in piggyback_spikes])
                
                if len(set(y_piggyback)) > 1:  # Need both classes
                    X_pb_train, X_pb_test, y_pb_train, y_pb_test = train_test_split(
                        X_piggyback, y_piggyback, test_size=0.2, random_state=42
                    )
                    
                    X_pb_train_scaled = self.piggyback_scaler.fit_transform(X_pb_train)
                    X_pb_test_scaled = self.piggyback_scaler.transform(X_pb_test)
                    
                    self.piggyback_phase_classifier.fit(X_pb_train_scaled, y_pb_train)
                    
                    y_pb_pred = self.piggyback_phase_classifier.predict(X_pb_test_scaled)
                    pb_accuracy = accuracy_score(y_pb_test, y_pb_pred)
                    
                    self.piggyback_model_trained = True
                    self.logger.info(f"   Piggyback Phase Model Accuracy: {pb_accuracy:.3f} ({pb_accuracy*100:.1f}%)")
            
            # Train failure predictor
            failure_spikes = [s for s in trend_labeled if s.trend_phase in ['piggyback', 'failure']]
            
            if len(failure_spikes) >= 20:
                X_failure = np.array([self._extract_trend_features(s) for s in failure_spikes])
                y_failure = np.array([1 if s.trend_phase == 'failure' else 0 for s in failure_spikes])
                
                if len(set(y_failure)) > 1:  # Need both classes
                    X_f_train, X_f_test, y_f_train, y_f_test = train_test_split(
                        X_failure, y_failure, test_size=0.2, random_state=42
                    )
                    
                    X_f_train_scaled = self.failure_scaler.fit_transform(X_f_train)
                    X_f_test_scaled = self.failure_scaler.transform(X_f_test)
                    
                    self.failure_predictor.fit(X_f_train_scaled, y_f_train)
                    
                    y_f_pred = self.failure_predictor.predict(X_f_test_scaled)
                    f_accuracy = accuracy_score(y_f_test, y_f_pred)
                    
                    self.failure_model_trained = True
                    self.logger.info(f"   Failure Prediction Model Accuracy: {f_accuracy:.3f} ({f_accuracy*100:.1f}%)")
            
            # Train trend direction classifier
            direction_labeled = [s for s in trend_labeled if s.trend_direction in ['up', 'down']]
            
            if len(direction_labeled) >= 30:
                X_direction = np.array([self._extract_trend_features(s) for s in direction_labeled])
                y_direction = np.array([1 if s.trend_direction == 'up' else 0 for s in direction_labeled])
                
                if len(set(y_direction)) > 1:  # Need both classes
                    X_d_train, X_d_test, y_d_train, y_d_test = train_test_split(
                        X_direction, y_direction, test_size=0.2, random_state=42
                    )
                    
                    X_d_train_scaled = self.trend_scaler.fit_transform(X_d_train)
                    X_d_test_scaled = self.trend_scaler.transform(X_d_test)
                    
                    self.trend_direction_classifier.fit(X_d_train_scaled, y_d_train)
                    
                    y_d_pred = self.trend_direction_classifier.predict(X_d_test_scaled)
                    d_accuracy = accuracy_score(y_d_test, y_d_pred)
                    
                    self.trend_model_trained = True
                    self.logger.info(f"   Trend Direction Model Accuracy: {d_accuracy:.3f} ({d_accuracy*100:.1f}%)")
                    
        except Exception as e:
            self.logger.error(f"Error training trend models: {e}")
    
    def _extract_trend_features(self, spike_record: SpikeRecord) -> np.array:
        """Extract features for trend sequence analysis"""
        features = [
            spike_record.magnitude,
            spike_record.spike_quality_score or 0.0,
            spike_record.cumulative_return,
            float(spike_record.consecutive_piggyback_count),
            spike_record.exhaustion_score,
            spike_record.failure_risk_score,
            1.0 if spike_record.is_root_spike else 0.0,
            spike_record.strength_gradient,
            abs(spike_record.price_roc or 0.0),
            abs(spike_record.volume_roc or 0.0),
            spike_record.market_volatility,
            spike_record.synergy_score
        ]
        return np.array(features)
    
    def evaluate_trend_context(self, spike_record: SpikeRecord) -> Tuple[bool, str, Dict]:
        """
        Evaluate spike using trend sequence analysis
        
        Returns:
            (should_permit, reason, context_data)
            
        Rules:
        - Always permit root spikes (start of trends)
        - Permit early piggybacks (1-3 consecutive)
        - Block exhausted piggybacks (>5 consecutive or high exhaustion score)
        - Block failure patterns (trend reversal detected)
        """
        try:
            context_data = {
                'trend_phase': spike_record.trend_phase,
                'trend_direction': spike_record.trend_direction,
                'consecutive_piggybacks': spike_record.consecutive_piggyback_count,
                'exhaustion_score': spike_record.exhaustion_score,
                'failure_risk': spike_record.failure_risk_score
            }
            
            # Always allow root spikes
            if spike_record.trend_phase == 'root':
                return True, "Root spike - permitted", context_data
            
            # Block failure patterns
            if spike_record.trend_phase == 'failure':
                return False, "Failure pattern - trend reversal detected", context_data
            
            # Check for exhaustion
            if spike_record.trend_phase == 'exhaustion':
                if not self.config.exhaustion_detection_enabled:
                    return True, "Exhaustion detected but not enforced", context_data
                return False, f"Exhaustion detected ({spike_record.consecutive_piggyback_count} consecutive piggybacks)", context_data
            
            # Evaluate piggybacks
            if spike_record.trend_phase == 'piggyback':
                # Use ML prediction if available
                if self.piggyback_model_trained:
                    try:
                        features = self._extract_trend_features(spike_record).reshape(1, -1)
                        features_scaled = self.piggyback_scaler.transform(features)
                        exhaustion_prob = self.piggyback_phase_classifier.predict_proba(features_scaled)[0][1]
                        
                        context_data['ml_exhaustion_prob'] = exhaustion_prob
                        
                        if exhaustion_prob > 0.7:
                            return False, f"ML predicts exhaustion (prob={exhaustion_prob:.2f})", context_data
                    except Exception as e:
                        self.logger.debug(f"Error using piggyback ML model: {e}")
                
                # Rule-based fallback
                if spike_record.consecutive_piggyback_count >= self.config.piggyback_exhaustion_limit:
                    return False, f"Too many piggybacks ({spike_record.consecutive_piggyback_count})", context_data
                
                # Early piggybacks are good
                if spike_record.consecutive_piggyback_count <= 3:
                    return True, f"Early piggyback ({spike_record.consecutive_piggyback_count}) - permitted", context_data
                
                # Mid-range piggybacks with caution
                return True, f"Mid-range piggyback ({spike_record.consecutive_piggyback_count}) - caution", context_data
            
            # Check failure risk if prediction enabled
            if self.config.failure_prediction_enabled and self.failure_model_trained:
                try:
                    features = self._extract_trend_features(spike_record).reshape(1, -1)
                    features_scaled = self.failure_scaler.transform(features)
                    failure_prob = self.failure_predictor.predict_proba(features_scaled)[0][1]
                    
                    context_data['ml_failure_prob'] = failure_prob
                    
                    if failure_prob >= self.config.failure_reversal_threshold:
                        return False, f"High failure risk (prob={failure_prob:.2f})", context_data
                except Exception as e:
                    self.logger.debug(f"Error using failure ML model: {e}")
            
            # Default: permit unclassified spikes
            return True, "Spike permitted (no restrictive patterns)", context_data
            
        except Exception as e:
            self.logger.error(f"Error evaluating trend context: {e}")
            return True, "Error in trend evaluation - permitting by default", {}
    
    def _update_rolling_statistics(self):
        """Update rolling window statistics"""
        try:
            if self.spike_history:
                reference_time = self.spike_history[-1].timestamp
            else:
                reference_time = datetime.now()
            
            cutoff_time = reference_time - timedelta(hours=self.config.rolling_window_hours)
            spike_history_snapshot = list(self.spike_history)
            recent_spikes = [s for s in spike_history_snapshot if s.timestamp > cutoff_time]
            
            root_spikes = [s for s in recent_spikes if s.is_root_spike]
            synergy_spikes = [s for s in recent_spikes if s.synergy_score > 0]
            anti_pattern_spikes = [s for s in recent_spikes if s.has_anti_pattern]
            
            self.rolling_statistics = {
                'total_spikes': len(recent_spikes),
                'spike_rate': len(recent_spikes) / max(1, self.config.rolling_window_hours),
                'avg_magnitude': np.mean([s.magnitude for s in recent_spikes]) if recent_spikes else 0.0,
                'root_spike_count': len(root_spikes),
                'root_spike_rate': len(root_spikes) / max(1, len(recent_spikes)) if recent_spikes else 0.0,
                'synergy_spike_count': len(synergy_spikes),
                'synergy_rate': len(synergy_spikes) / max(1, len(recent_spikes)) if recent_spikes else 0.0,
                'anti_pattern_count': len(anti_pattern_spikes),
                'anti_pattern_rate': len(anti_pattern_spikes) / max(1, len(recent_spikes)) if recent_spikes else 0.0
            }
        except Exception as e:
            self.logger.error(f"Error updating rolling statistics: {e}")
    
    def get_statistics(self) -> Dict:
        """Get current statistics"""
        return self.rolling_statistics.copy()
    
    def _get_trend_window_summary(self) -> Dict[str, Any]:
        """Get summary of trend window analysis for analytics dashboard
        
        Returns:
            Dictionary with trend window statistics including:
            - Active windows count
            - Trends by direction (up/down/sideways)
            - Root spike detection rate
            - Exhaustion patterns detected
            - Average returns by trend direction
        """
        try:
            with self.trend_window_manager.lock:
                windows = list(self.trend_window_manager.windows.values())
            
            if not windows:
                return {
                    'active_windows': 0,
                    'trends_up': 0,
                    'trends_down': 0,
                    'trends_sideways': 0,
                    'root_spikes_detected': 0,
                    'exhaustion_patterns': 0,
                    'avg_return_up': 0.0,
                    'avg_return_down': 0.0,
                    'total_piggybacks': 0
                }
            
            # Count trends by direction
            trends_up = sum(1 for w in windows if w.trend_direction == 'up')
            trends_down = sum(1 for w in windows if w.trend_direction == 'down')
            trends_sideways = sum(1 for w in windows if w.trend_direction == 'sideways')
            
            # Count root spikes and exhaustion patterns
            root_spikes = sum(1 for w in windows if w.root_spike is not None)
            exhaustion_patterns = sum(1 for w in windows if w.exhaustion_detected)
            total_piggybacks = sum(w.piggyback_count for w in windows)
            
            # Calculate average returns by direction
            up_returns = [w.price_return for w in windows if w.trend_direction == 'up' and w.price_return is not None]
            down_returns = [w.price_return for w in windows if w.trend_direction == 'down' and w.price_return is not None]
            
            avg_return_up = (sum(up_returns) / len(up_returns) * 100) if up_returns else 0.0
            avg_return_down = (sum(down_returns) / len(down_returns) * 100) if down_returns else 0.0
            
            return {
                'active_windows': len(windows),
                'trends_up': trends_up,
                'trends_down': trends_down,
                'trends_sideways': trends_sideways,
                'root_spikes_detected': root_spikes,
                'exhaustion_patterns': exhaustion_patterns,
                'avg_return_up': avg_return_up,
                'avg_return_down': avg_return_down,
                'total_piggybacks': total_piggybacks
            }
        except Exception as e:
            self.logger.error(f"Error getting trend window summary: {e}")
            return {
                'active_windows': 0,
                'trends_up': 0,
                'trends_down': 0,
                'trends_sideways': 0,
                'root_spikes_detected': 0,
                'exhaustion_patterns': 0,
                'avg_return_up': 0.0,
                'avg_return_down': 0.0,
                'total_piggybacks': 0
            }
    
    def get_analytics_data(self) -> Dict[str, Any]:
        """
        Get comprehensive analytics data for UI dashboard
        
        Returns dictionary with:
        - total_spikes: Total number of spikes recorded
        - recent_spikes: Number of spikes in rolling window
        - model_trained: Whether ML model has been trained
        - success_rates: Success rate by spike type (dict)
        - spike_type_distribution: Spike count by type (dict)
        - quality_scores: Average quality scores by type
        - synergy_counts: Number of synergistic spike combinations
        - anti_pattern_counts: Number of anti-patterns detected
        """
        try:
            spike_history_snapshot = list(self.spike_history)
            
            # Count total spikes
            total_spikes = len(spike_history_snapshot)
            
            # Count recent spikes (within rolling window)
            if spike_history_snapshot:
                reference_time = spike_history_snapshot[-1].timestamp
            else:
                reference_time = datetime.now()
            
            cutoff_time = reference_time - timedelta(hours=self.config.rolling_window_hours)
            recent_spikes = [s for s in spike_history_snapshot if s.timestamp > cutoff_time]
            recent_spike_count = len(recent_spikes)
            
            # Calculate spike type distribution
            spike_type_distribution = {}
            for spike in spike_history_snapshot:
                spike_type = spike.spike_type
                spike_type_distribution[spike_type] = spike_type_distribution.get(spike_type, 0) + 1
            
            # Calculate success rates by spike type (only for labeled spikes)
            labeled_spikes = [s for s in spike_history_snapshot if s.outcome_profitable is not None]
            success_rates = {}
            
            if labeled_spikes:
                spike_types_with_outcomes = {}
                for spike in labeled_spikes:
                    spike_type = spike.spike_type
                    if spike_type not in spike_types_with_outcomes:
                        spike_types_with_outcomes[spike_type] = {'total': 0, 'profitable': 0}
                    
                    spike_types_with_outcomes[spike_type]['total'] += 1
                    if spike.outcome_profitable:
                        spike_types_with_outcomes[spike_type]['profitable'] += 1
                
                # Calculate success rate for each type
                for spike_type, counts in spike_types_with_outcomes.items():
                    if counts['total'] > 0:
                        success_rates[spike_type] = counts['profitable'] / counts['total']
            
            # Calculate average quality scores by spike type
            quality_scores_by_type = {}
            for spike in spike_history_snapshot:
                if spike.spike_quality_score is not None:
                    spike_type = spike.spike_type
                    if spike_type not in quality_scores_by_type:
                        quality_scores_by_type[spike_type] = []
                    quality_scores_by_type[spike_type].append(spike.spike_quality_score)
            
            avg_quality_scores = {}
            for spike_type, scores in quality_scores_by_type.items():
                if scores:
                    avg_quality_scores[spike_type] = np.mean(scores)
            
            # Count synergies and anti-patterns
            synergy_count = len([s for s in spike_history_snapshot if s.synergy_score > 0])
            anti_pattern_count = len([s for s in spike_history_snapshot if s.has_anti_pattern])
            
            # Get labeled data statistics
            labeled_count = len(labeled_spikes)
            profitable_count = sum(1 for s in labeled_spikes if s.outcome_profitable)
            
            # NEW: Track root spikes vs piggybacking signals
            root_spikes = [s for s in spike_history_snapshot if s.is_root_spike or (s.used_for_signal and not hasattr(s, '_is_piggyback'))]
            piggybacking_signals = [s for s in spike_history_snapshot if s.used_for_signal and hasattr(s, '_is_piggyback') and s._is_piggyback]
            
            root_spike_count = len(root_spikes)
            piggybacking_count = len(piggybacking_signals)
            total_signals = root_spike_count + piggybacking_count
            
            # Calculate piggybacking ratio
            piggybacking_ratio = (total_signals / root_spike_count) if root_spike_count > 0 else 0.0
            
            # Calculate average profit per root spike from labeled data
            root_profits = []
            for spike in root_spikes:
                if spike.outcome_profitable is not None and spike.outcome_score is not None:
                    root_profits.append(spike.outcome_score)
            
            avg_profit_per_root_spike = np.mean(root_profits) if root_profits else 0.0
            
            # Calculate cooldown override statistics from quality gate
            cooldown_override_count = 0
            cooldown_block_count = 0
            if hasattr(self.quality_gate, 'active_spikes'):
                for key, spike in self.quality_gate.active_spikes.items():
                    if spike.used_for_signal:
                        # Check if this was an override by looking at timestamp gaps
                        pass  # This is tracked in real-time logging
            
            # NEW: Trend Window Manager analytics
            trend_windows_data = self._get_trend_window_summary()
            
            return {
                'total_spikes': total_spikes,
                'recent_spikes': recent_spike_count,
                'model_trained': self.is_trained,
                'success_rates': success_rates,
                'spike_type_distribution': spike_type_distribution,
                'quality_scores': avg_quality_scores,
                'synergy_count': synergy_count,
                'anti_pattern_count': anti_pattern_count,
                'labeled_count': labeled_count,
                'profitable_count': profitable_count,
                'unprofitable_count': labeled_count - profitable_count,
                'overall_success_rate': (profitable_count / labeled_count) if labeled_count > 0 else 0.0,
                'rolling_window_hours': self.config.rolling_window_hours,
                'ml_training_samples': len(labeled_spikes),
                # NEW: Root spike analytics
                'root_spike_count': root_spike_count,
                'piggybacking_signal_count': piggybacking_count,
                'total_signal_count': total_signals,
                'piggybacking_ratio': piggybacking_ratio,
                'avg_profit_per_root_spike': avg_profit_per_root_spike,
                'root_spike_quality_avg': np.mean([s.spike_quality_score for s in root_spikes if s.spike_quality_score is not None]) if root_spikes else 0.0,
                # NEW: Trend Window Manager data
                'trend_windows': trend_windows_data
            }
            
        except Exception as e:
            self.logger.error(f"Error getting analytics data: {e}")
            # Return safe defaults
            return {
                'total_spikes': 0,
                'recent_spikes': 0,
                'model_trained': False,
                'success_rates': {},
                'spike_type_distribution': {},
                'quality_scores': {},
                'synergy_count': 0,
                'anti_pattern_count': 0,
                'labeled_count': 0,
                'profitable_count': 0,
                'unprofitable_count': 0,
                'overall_success_rate': 0.0,
                'rolling_window_hours': self.config.rolling_window_hours,
                'ml_training_samples': 0,
                # NEW: Root spike analytics safe defaults
                'root_spike_count': 0,
                'piggybacking_signal_count': 0,
                'total_signal_count': 0,
                'piggybacking_ratio': 0.0,
                'avg_profit_per_root_spike': 0.0,
                'root_spike_quality_avg': 0.0,
                'trend_windows': {}
            }
