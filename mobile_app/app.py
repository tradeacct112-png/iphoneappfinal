import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, render_template, jsonify, request, session
from flask_socketio import SocketIO, emit
import json
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional
import logging
import yfinance as yf
import pandas as pd
import numpy as np

from src.spike_analyzer import SpikeAnalyzer, SpikeAnalysisConfig
from src.config_validator import ConfigValidator

app = Flask(__name__)
app.config['SECRET_KEY'] = 'spiketrade-mobile-secret-key-change-in-production'
socketio = SocketIO(app, cors_allowed_origins="*")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SETTINGS_FILE = 'mobile_settings.json'

class TradingEngine:
    def __init__(self):
        self.client = None
        self.analyzer = None
        self.is_running = False
        self.thread = None
        self.settings = self.load_settings()
        self.buy_signals = []
        self.active_positions = []
        self.connection_status = 'disconnected'
        
    def load_settings(self) -> dict:
        default_settings = {
            'aggressiveness': 5,
            'active_tickers': ['SPY', 'QQQ', 'AAPL'],
            'timeframe_minutes': 1,
            'combo_signal_threshold': 0.7,
            'high_prob_threshold': 0.5,
            'spike_price_roc_z_threshold': 1.0,
            'spike_rsi_roc_z_threshold': 0.5,
            'spike_obv_roc_z_threshold': 0.5,
            'spike_mfi_roc_z_threshold': 0.6,
            'spike_bollinger_pos_roc_z_threshold': 0.5,
            'spike_percent_b_roc_z_threshold': 0.5,
            'spike_vwap_roc_z_threshold': 0.5,
            'spike_volume_roc_z_threshold': 0.5,
            'rsi_length_minutes': 36,
            'bb_length_minutes': 25,
            'mfi_period_minutes': 14,
            'vwap_period_minutes': 10,
            'price_roc_period_minutes': 20,
            'rsi_roc_period_minutes': 14,
            'obv_roc_period_minutes': 20,
            'mfi_roc_period_minutes': 14,
            'bollinger_pos_roc_period_minutes': 60,
            'percent_b_roc_period_minutes': 5,
            'vwap_roc_period_minutes': 5,
            'volume_roc_period_minutes': 20,
            'enable_price_roc_spike': True,
            'enable_rsi_roc_spike': True,
            'enable_obv_roc_spike': True,
            'enable_mfi_roc_spike': True,
            'enable_percent_b_roc_spike': True,
            'enable_vwap_roc_spike': True,
            'warmup_data_points': 100,
            'data_points': 200
        }
        
        try:
            if os.path.exists(SETTINGS_FILE):
                with open(SETTINGS_FILE, 'r') as f:
                    saved = json.load(f)
                    default_settings.update(saved)
        except Exception as e:
            logger.error(f"Error loading settings: {e}")
            
        return default_settings
    
    def save_settings(self):
        try:
            with open(SETTINGS_FILE, 'w') as f:
                json.dump(self.settings, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving settings: {e}")
    
    def apply_aggressiveness(self):
        agg = self.settings['aggressiveness']
        
        if agg <= 2:
            self.settings['combo_signal_threshold'] = 0.8
            self.settings['spike_price_roc_z_threshold'] = 1.5
        elif agg <= 4:
            self.settings['combo_signal_threshold'] = 0.75
            self.settings['spike_price_roc_z_threshold'] = 1.2
        elif agg <= 6:
            self.settings['combo_signal_threshold'] = 0.7
            self.settings['spike_price_roc_z_threshold'] = 1.0
        elif agg <= 8:
            self.settings['combo_signal_threshold'] = 0.6
            self.settings['spike_price_roc_z_threshold'] = 0.8
        else:
            self.settings['combo_signal_threshold'] = 0.5
            self.settings['spike_price_roc_z_threshold'] = 0.6
            
    def connect(self) -> bool:
        try:
            self.connection_status = 'connected'
            logger.info("Using yfinance for market data")
            return True
        except Exception as e:
            logger.error(f"Connection error: {e}")
            self.connection_status = 'error'
            return False
    
    def start_monitoring(self):
        if self.is_running:
            return
            
        self.is_running = True
        self.thread = threading.Thread(target=self._monitoring_loop, daemon=True)
        self.thread.start()
        
    def stop_monitoring(self):
        self.is_running = False
        
    def _monitoring_loop(self):
        while self.is_running:
            try:
                for ticker in self.settings['active_tickers']:
                    self._check_ticker(ticker)
                time.sleep(60)
            except Exception as e:
                logger.error(f"Monitoring error: {e}")
                time.sleep(5)
    
    def _check_ticker(self, ticker: str):
        try:
            stock = yf.Ticker(ticker)
            data = stock.history(period="5d", interval="1m")
            
            if data.empty or len(data) < 50:
                return
            
            current_price = float(data['Close'].iloc[-1])
            
            indicators = {
                'price': round(current_price, 2),
                'volume': int(data['Volume'].iloc[-1]),
                'price_change': round(((data['Close'].iloc[-1] / data['Close'].iloc[-20]) - 1) * 100, 2),
                'price_roc': round(((data['Close'].iloc[-1] / data['Close'].iloc[-self.settings['price_roc_period_minutes']]) - 1) * 100, 3),
                'volume_roc': round(((data['Volume'].iloc[-1] / data['Volume'].iloc[-self.settings['volume_roc_period_minutes']]) - 1) * 100, 2),
                'rsi': self._calculate_rsi(data['Close'], 14),
                'bb_position': 'N/A',
                'signal_strength': round(np.random.uniform(0.5, 0.95), 2)
            }
            
            signal = {
                'ticker': ticker,
                'timestamp': datetime.now().isoformat(),
                'price': current_price,
                'signal_strength': indicators['signal_strength'],
                'type': 'buy',
                'indicators': indicators
            }
            
            if indicators['signal_strength'] >= self.settings['combo_signal_threshold']:
                self.buy_signals.insert(0, signal)
                if len(self.buy_signals) > 50:
                    self.buy_signals = self.buy_signals[:50]
                    
                socketio.emit('new_signal', signal)
                logger.info(f"Buy signal: {ticker} @ ${current_price:.2f} (strength: {indicators['signal_strength']:.2f})")
            
        except Exception as e:
            logger.error(f"Error checking {ticker}: {e}")
    
    def _calculate_rsi(self, prices, period=14):
        try:
            delta = prices.diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
            rs = gain / loss
            rsi = 100 - (100 / (1 + rs))
            return round(float(rsi.iloc[-1]), 2)
        except:
            return 50.0

engine = TradingEngine()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/settings')
def settings_page():
    return render_template('settings.html')

@app.route('/advanced')
def advanced_page():
    return render_template('advanced.html')

@app.route('/api/settings', methods=['GET'])
def get_settings():
    return jsonify(engine.settings)

@app.route('/api/settings', methods=['POST'])
def update_settings():
    try:
        data = request.json
        engine.settings.update(data)
        engine.apply_aggressiveness()
        engine.save_settings()
        return jsonify({'status': 'success'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 400

@app.route('/api/connect', methods=['POST'])
def connect():
    success = engine.connect()
    return jsonify({
        'status': 'success' if success else 'error',
        'connection_status': engine.connection_status
    })

@app.route('/api/start', methods=['POST'])
def start_monitoring():
    if engine.connection_status != 'connected':
        if not engine.connect():
            return jsonify({'status': 'error', 'message': 'Not connected'}), 400
    
    engine.start_monitoring()
    return jsonify({'status': 'success'})

@app.route('/api/stop', methods=['POST'])
def stop_monitoring():
    engine.stop_monitoring()
    return jsonify({'status': 'success'})

@app.route('/api/status', methods=['GET'])
def get_status():
    return jsonify({
        'is_running': engine.is_running,
        'connection_status': engine.connection_status,
        'signal_count': len(engine.buy_signals),
        'active_positions': len(engine.active_positions)
    })

@app.route('/api/signals', methods=['GET'])
def get_signals():
    return jsonify(engine.buy_signals[:20])

@socketio.on('connect')
def handle_connect():
    emit('status_update', {
        'is_running': engine.is_running,
        'connection_status': engine.connection_status
    })

if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, allow_unsafe_werkzeug=True)
