#!/usr/bin/env python3
"""
Market Scanner Launcher
Launch the market scanner as a standalone application
Scans top 50 stocks by volume for momentum plays
Uses Questrade API with yfinance fallback
"""

import sys
import os
import logging
import json

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.market_scanner import MarketScanner
from src.questrade_client import QuestradeClient

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%H:%M:%S'
)

def load_refresh_token():
    """Load refresh token from trading_settings.json"""
    try:
        with open('trading_settings.json', 'r') as f:
            settings = json.load(f)
            token = settings.get('token', '').strip()
            if token:
                return token
    except Exception as e:
        logging.warning(f"Could not load refresh token: {e}")
    return None

def main():
    """Launch the market scanner"""
    print("\n" + "=" * 60)
    print("  🔍 MARKET SCANNER - Momentum Stock Detector")
    print("=" * 60)
    print()
    print("This scanner continuously monitors the top 50 stocks by volume")
    print("and alerts you when NEW stocks meet your momentum criteria.")
    print()
    print("Features:")
    print("  • Scans top 50 stocks by volume (dynamically updated)")
    print("  • Detects momentum plays (12%+ gains)")
    print("  • Extended hours support (pre-market & after-hours)")
    print("  • Desktop notifications for newcomers")
    print("  • Uses Questrade API with yfinance fallback")
    print()
    print("Press Ctrl+C to stop the scanner")
    print("=" * 60)
    print()
    
    try:
        # Try to create Questrade client
        questrade_client = None
        refresh_token = load_refresh_token()
        
        if refresh_token:
            print("📡 Initializing Questrade connection...")
            try:
                questrade_client = QuestradeClient(refresh_token)
                if questrade_client.authenticate():
                    print("✅ Questrade connected - using reliable API data")
                else:
                    print("⚠️  Questrade unavailable - using yfinance fallback")
                    questrade_client = None
            except Exception as e:
                print(f"⚠️  Questrade error: {e}")
                print("   Using yfinance fallback")
                questrade_client = None
        else:
            print("⚠️  No Questrade token found - using yfinance only")
        
        print()
        
        # Create scanner with or without Questrade client
        scanner = MarketScanner(
            questrade_client=questrade_client,
            notification_manager=None
        )
        
        # Configure settings (can be adjusted)
        scanner.config['min_price'] = 1.50
        scanner.config['max_price'] = 10.00
        scanner.config['min_volume'] = 750_000
        scanner.config['min_intraday_gain_pct'] = 12.0
        scanner.config['scan_interval_seconds'] = 60
        scanner.config['top_n_stocks'] = 50
        scanner.config['scan_extended_hours'] = True
        
        # Start scanning
        scanner.start_scanning()
        
    except KeyboardInterrupt:
        print("\n\n✅ Scanner stopped by user. Goodbye!")
        sys.exit(0)
    except Exception as e:
        print(f"\n\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
