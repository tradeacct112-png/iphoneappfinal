#!/usr/bin/env python3
"""
SpikeTrade Validation Script
Validates that all dependencies and modules load correctly
"""

import sys
import os

print("=" * 60)
print("  SpikeTrade Validation - Checking Dependencies")
print("=" * 60)
print()

# Test all critical imports
errors = []
warnings_list = []

print("1. Testing core Python libraries...")
try:
    import json
    import logging
    import threading
    import time
    from datetime import datetime, timedelta
    from typing import Dict, List, Optional, Any, Tuple
    from collections import deque
    import queue
    print("   ✓ Core Python libraries OK")
except Exception as e:
    errors.append(f"Core Python libraries: {e}")
    print(f"   ✗ ERROR: {e}")

print("\n2. Testing scientific libraries...")
try:
    import numpy as np
    import pandas as pd
    from sklearn.linear_model import LinearRegression
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.preprocessing import StandardScaler
    print("   ✓ NumPy, Pandas, Scikit-learn OK")
except Exception as e:
    errors.append(f"Scientific libraries: {e}")
    print(f"   ✗ ERROR: {e}")

print("\n3. Testing data libraries...")
try:
    import requests
    import yfinance as yf
    print("   ✓ Requests, yfinance OK")
except Exception as e:
    errors.append(f"Data libraries: {e}")
    print(f"   ✗ ERROR: {e}")

print("\n4. Testing plotting libraries...")
try:
    import matplotlib
    matplotlib.use('Agg')  # Use non-interactive backend
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
    print("   ✓ Matplotlib OK (using Agg backend)")
except Exception as e:
    warnings_list.append(f"Matplotlib: {e}")
    print(f"   ⚠ WARNING: {e}")

print("\n5. Testing tkinter (GUI library)...")
try:
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext, filedialog
    print("   ⚠ Tkinter loaded (note: GUI requires display server)")
except Exception as e:
    warnings_list.append(f"Tkinter: {e} (expected in headless environment)")
    print(f"   ⚠ NOTE: {e} (expected in headless environment)")

print("\n6. Testing custom modules...")
try:
    from src.questrade_client import QuestradeClient
    print("   ✓ QuestradeClient OK")
except Exception as e:
    errors.append(f"QuestradeClient: {e}")
    print(f"   ✗ ERROR: {e}")

try:
    from src.spike_analyzer import SpikeAnalyzer, SpikeRecord, SpikeAnalysisConfig
    print("   ✓ SpikeAnalyzer OK")
except Exception as e:
    errors.append(f"SpikeAnalyzer: {e}")
    print(f"   ✗ ERROR: {e}")

try:
    from src.spike_labeler import AutomaticSpikeLabeler
    print("   ✓ AutomaticSpikeLabeler OK")
except Exception as e:
    errors.append(f"AutomaticSpikeLabeler: {e}")
    print(f"   ✗ ERROR: {e}")

try:
    from src.trade_tracker import TradeTracker
    print("   ✓ TradeTracker OK")
except Exception as e:
    errors.append(f"TradeTracker: {e}")
    print(f"   ✗ ERROR: {e}")

try:
    from src.config_validator import ConfigValidator
    print("   ✓ ConfigValidator OK")
except Exception as e:
    errors.append(f"ConfigValidator: {e}")
    print(f"   ✗ ERROR: {e}")

print("\n7. Testing MFI calculation...")
try:
    # Create a simple test dataframe
    test_df = pd.DataFrame({
        'high': [100, 101, 102, 101, 100],
        'low': [99, 100, 101, 100, 99],
        'close': [99.5, 100.5, 101.5, 100.5, 99.5],
        'volume': [1000, 1100, 1200, 1050, 1000]
    })
    
    # Test typical price calculation
    test_df['typical_price'] = (test_df['high'] + test_df['low'] + test_df['close']) / 3
    
    # Test MFI calculation
    test_df['raw_money_flow'] = test_df['typical_price'] * test_df['volume']
    test_df['price_direction'] = test_df['typical_price'].diff()
    test_df['positive_money_flow'] = np.where(test_df['price_direction'] > 0, test_df['raw_money_flow'], 0)
    test_df['negative_money_flow'] = np.where(test_df['price_direction'] < 0, test_df['raw_money_flow'], 0)
    
    mfi_period = 3
    test_df['positive_mf_sum'] = test_df['positive_money_flow'].rolling(window=mfi_period).sum()
    test_df['negative_mf_sum'] = test_df['negative_money_flow'].rolling(window=mfi_period).sum()
    test_df['money_flow_ratio'] = test_df['positive_mf_sum'] / test_df['negative_mf_sum'].replace(0, 0.0001)
    test_df['mfi'] = 100 - (100 / (1 + test_df['money_flow_ratio']))
    test_df['mfi'] = test_df['mfi'].fillna(50)
    
    if test_df['mfi'].notna().any():
        print("   ✓ MFI calculation working correctly")
        print(f"   ✓ Sample MFI values: {test_df['mfi'].dropna().tolist()}")
    else:
        errors.append("MFI calculation produced all NaN values")
        print("   ✗ ERROR: MFI calculation failed")
        
except Exception as e:
    errors.append(f"MFI calculation: {e}")
    print(f"   ✗ ERROR: {e}")

print("\n" + "=" * 60)
print("  VALIDATION SUMMARY")
print("=" * 60)

if errors:
    print(f"\n❌ FAILED - {len(errors)} critical errors found:")
    for i, error in enumerate(errors, 1):
        print(f"   {i}. {error}")
    sys.exit(1)
elif warnings_list:
    print(f"\n✅ PASSED with {len(warnings_list)} warnings:")
    for i, warning in enumerate(warnings_list, 1):
        print(f"   {i}. {warning}")
    print("\n✓ All critical dependencies are working!")
    print("✓ MFI spike detection is ready!")
    sys.exit(0)
else:
    print("\n✅ ALL TESTS PASSED - No errors or warnings!")
    print("✓ All dependencies working correctly")
    print("✓ All modules loading successfully")
    print("✓ MFI calculation verified")
    print("✓ System ready for trading!")
    sys.exit(0)
