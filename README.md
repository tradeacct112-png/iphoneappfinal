# SpikeTrade Desktop Trading Application

Advanced spike detection trading application with machine learning-powered signal analysis.

## 🚀 Key Features

### ✅ NEWLY IMPLEMENTED
- **MFI (Money Flow Index) Spike Detection** - Volume-weighted RSI indicator (0-100 scale)
- **MFI ROC Integration** - Rate of change tracking for acceleration signals
- **Intelligent Data Retrieval** - Smart yfinance period selection based on interval
- **8-Indicator Signal System** - Complete probability calculation with all indicators

### Core Capabilities
- Real-time spike detection and analysis
- Machine learning classification (quality, root, combination)
- Backtesting with up to 1 year of historical data
- Live trading with Questrade integration
- yfinance fallback for data reliability
- Advanced indicator analysis (RSI, OBV, MFI, VWAP, Bollinger Bands, Volume)
- **🆕 Market Scanner**: Separate system that scans top 50 stocks by volume for newcomer detection

## 📊 Indicator System (8 Total)

| Indicator | Weight | Description |
|-----------|--------|-------------|
| Price ROC | 20% | Rate of change in price |
| RSI ROC | 15% | Acceleration of RSI |
| OBV ROC | 15% | On-balance volume momentum |
| **MFI ROC** | **15%** | **Money flow acceleration (NEW)** |
| BB Position ROC | 10% | Bollinger Band position change |
| Percent B ROC | 10% | %B indicator momentum |
| VWAP ROC | 10% | Volume-weighted average price change |
| Volume ROC | 5% | Volume momentum |

**Total**: 100% weighted probability calculation

## 🎯 Current Status

### ✅ Production Ready
- All dependencies installed and verified
- All modules loading successfully
- MFI calculation validated with test data
- Validation workflow passing all tests
- Architect-reviewed and approved

### 📈 Data Retrieval Limits (yfinance)
The system intelligently selects the maximum safe period based on interval:
- **1-minute data**: Last 30 days
- **5-minute data**: Last 60 days
- **Hourly data**: Last 730 days (2 years)
- **Daily data**: Last 3650 days (10 years)

## 🏃 How to Launch

### Main Trading Application

#### Windows (Recommended)
```cmd
launch.bat
```

#### All Platforms
```bash
python launch.py
```

or directly:
```bash
python main.py
```

### 🔍 Market Scanner GUI (Separate Application)

**NEW**: Discover momentum stocks you're not watching!

#### GUI Application (Runs via VNC)
The scanner GUI is configured to run automatically in Replit's VNC desktop. Access it through the Replit interface.

**How It Works:**
1. ✅ **GUI Launches Automatically** - The window opens when you start the Repl
2. 🎛️ **Configure Settings** - Set your Questrade token (optional), price range, volume, gain %
3. ▶️ **Click "Start Scanning"** - YOU control when scanning begins
4. 🔔 **Get Notifications** - Pop-ups appear when stocks meet your criteria
5. ⏹️ **Click "Stop Scanning"** - Stop anytime you want

**Features:**
- 📊 **Full GUI Interface** - Easy-to-use graphical interface (no auto-start!)
- 🔐 **Questrade Token Input** - Enter your API token directly in the app
- ⚙️ **Configurable Scanning** - Customize price range, volume, gain thresholds
- 🔔 **Desktop Notifications** - Pop-up alerts when stocks meet criteria
- 📈 **Real-time Results** - Live scan results and statistics
- 💾 **Save Settings** - Settings persist across sessions
- 🌅 **Extended Hours** - Scan pre-market and after-hours

**Scanner Criteria (Configurable):**
- Price Range: $1.50 - $10.00 (default)
- Minimum Volume: 750,000 shares (default)
- Minimum Intraday Gain: 12% (default)
- Scan Interval: 60 seconds (default)
- Top N Stocks: 50 by volume (default)

#### Command-Line Mode (Alternative)
```bash
# Launch the standalone market scanner (console only - auto-starts)
uv run python scanner_launcher.py
```

## 📝 Configuration

Settings are stored in `trading_settings.json` and can be modified through the UI:
- Trading symbols
- Risk parameters
- Indicator weights
- Spike detection thresholds
- Backtesting parameters

## 🔧 Validation

Run the validation script to verify all dependencies:
```bash
python validate.py
```

This checks:
- ✓ Core Python libraries
- ✓ Scientific libraries (NumPy, Pandas, Scikit-learn)
- ✓ Data libraries (Requests, yfinance)
- ✓ Plotting libraries (Matplotlib)
- ✓ All custom modules
- ✓ MFI calculation correctness

## 📦 Dependencies

- Python 3.11
- matplotlib - Charting and visualization
- numpy - Numerical computing
- pandas - Data analysis
- requests - HTTP requests
- scikit-learn - Machine learning
- yfinance - Market data retrieval

All dependencies are managed via `uv` package manager.

## 🛠️ Future Enhancements

See `IMPLEMENTATION_SCHEDULE.md` for detailed roadmap:
- ML model persistence (save/load trained models)
- Enhanced settings persistence
- UI theme updates (grey/blue scheme)
- Backtest equity configuration improvements

## 📄 Project Structure

```
SpikeTrade/
├── main.py                    # Main application entry point
├── launch.py                  # Cross-platform launcher
├── launch.bat                 # Windows launcher
├── validate.py                # Dependency validation script
├── trading_settings.json      # Configuration file
├── src/                       # Source modules
│   ├── questrade_client.py    # Trading API client
│   ├── spike_analyzer.py      # Spike detection & ML
│   ├── spike_labeler.py       # Automatic spike labeling
│   ├── trade_tracker.py       # Trade tracking & P/L
│   └── config_validator.py    # Configuration validation
├── README.md                  # This file
└── IMPLEMENTATION_SCHEDULE.md # Development roadmap
```

## ⚠️ Important Notes

- This is a desktop application requiring a display server for the GUI
- In cloud/headless environments, use the validation script to verify setup
- MFI spike detection is the core feature - now fully functional
- The application uses tkinter for the GUI interface

## 🎓 Technical Details

### MFI Calculation
```
Typical Price = (High + Low + Close) / 3
Raw Money Flow = Typical Price × Volume
Money Flow Ratio = (Sum of Positive Money Flow) / (Sum of Negative Money Flow)
MFI = 100 - (100 / (1 + Money Flow Ratio))
```

MFI ranges from 0 to 100, with:
- MFI > 80: Overbought (potential selling pressure)
- MFI < 20: Oversold (potential buying opportunity)

### Signal Probability
Buy signal probability is calculated by:
1. Computing ROC (rate of change) for each of the 8 indicators
2. Calculating z-scores for each ROC
3. Weighting z-scores according to the table above
4. Normalizing to 0-100% probability

---

**Last Updated**: 2025-10-25  
**Version**: 1.0 (MFI Implementation Complete)  
**Status**: Production Ready ✅
