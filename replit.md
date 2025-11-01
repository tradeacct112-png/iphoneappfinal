# SpikeTrade - Sophisticated Spike Trading Application

## Overview
SpikeTrade is a machine learning-powered trading signal analysis system designed to identify and act on market momentum opportunities. It features intelligent spike filtering with a standard deviation-based cooldown override to prevent over-trading on single market events. The system includes a separate market scanner for real-time discovery of new momentum stocks and a warning system for detecting potential stock declines. SpikeTrade aims to provide a robust, configurable, and ML-enhanced solution for advanced spike trading.

## User Preferences
- Conservative approach to spike filtering (avoid false positives)
- Comprehensive logging for debugging and analysis
- Configuration-driven behavior (avoid hard-coded values)
- Machine learning enhanced when training data available

## System Architecture
SpikeTrade is built around a modular architecture with core components for configuration, spike analysis, and trading.

### UI/UX Decisions
- **GUI-driven interaction**: The main trading application and market scanner utilize desktop GUIs for user interaction.
- **Real-time feedback**: Settings changes, scan results, and notifications are designed for immediate user feedback.
- **Simplified Configuration Tab** (October 2025): Consolidated 100+ configuration parameters into 12 intuitive sliders:
  - **Standard Deviation Control** (1 slider): Controls sensitivity for all 9 z-score spike detection thresholds
  - **Period Control** (1 slider): Controls calculation periods for all indicators with intelligent multipliers
  - **RSI Controls** (3 sliders): Separate section with RSI period, negative-only threshold for mean reversion, and z-score
  - **Acceleration ROC Periods** (7 sliders): Individual fine-tuning controls for each indicator's rate-of-change period
  - RSI threshold enforcement ensures values remain negative for mean reversion strategy
  - All slider changes immediately update the underlying parameter dictionary

### Technical Implementations
- **Machine Learning**: Utilizes RandomForest classifiers for spike quality assessment, root spike identification, piggyback classification, and failure prediction.
- **Spike Cooldown Override**: Implements a standard deviation-based mechanism to intelligently filter consecutive spikes, preventing redundant trades from the same market movement.
- **Dynamic Warmup**: `warmup_data_points` can be dynamically updated without reconnection.
- **Optimized Backtesting**: Replaced `df.iterrows()` with `df.itertuples()` for significant backtesting performance gains.
- **Decline Risk Detection**: A warning system uses inverted buy signal logic and negative ROC indicators (Price, RSI, OBV, MFI, Bollinger, %B, VWAP, Volume) to detect potential stock declines.

### Feature Specifications
- **Main Trading App**: Desktop GUI with ML-powered spike detection and analysis.
- **Market Scanner GUI**:
    - Real-time momentum stock detection.
    - Questrade API integration with yfinance fallback.
    - Configurable scanning parameters (price, volume, gain, interval).
    - Desktop notifications and activity logging.
    - Extended hours support (pre-market & after-hours).
- **Intelligent Spike Filtering**:
    - Standard deviation-based cooldown override (`spike_cooldown_stddev_threshold`).
    - Prototypical spike tracking with rolling statistics.
    - Conservative logic requiring a minimum of 5 historical samples.
- **Trend Sequence Analysis**:
    - `Trend Window Manager` analyzes spikes over configurable time windows.
    - Identifies trend direction, root spikes, piggyback phases, and exhaustion/failure patterns.
    - Three ML models (`trend_direction_classifier`, `piggyback_phase_classifier`, `failure_predictor`) for smart signal filtering.
- **Enhanced Notifications**: Sell signals now include comprehensive indicator information.

### System Design Choices
- **Configuration System**: A robust `ConfigValidator` (`src/config_validator.py`) handles parameter validation, type safety, range enforcement, and legacy parameter migration.
- **Spike Analysis Engine**: The `SpikeAnalyzer` (`src/spike_analyzer.py`) integrates `SpikeQualityGate` for intelligent filtering and various ML models for comprehensive spike understanding.
- **Modular Components**: The system is broken down into distinct components like `QuestradeClient`, `AutomaticSpikeLabeler`, and `TradeTracker` for maintainability and scalability.
- **Replit Environment**: Configured to run in the Replit cloud environment using Python 3.11, `uv` for package management, and VNC Desktop for GUI access.

## External Dependencies
- **Questrade API**: Primary broker integration for real-time market data and trading.
- **yfinance**: Fallback data source for market data when Questrade API is unavailable.
- **uv**: Python package manager for dependency resolution and virtual environment management.
- **VNC Desktop**: Used within Replit for interacting with GUI applications.
- **Python 3.11**: The core programming language environment.

## Mobile Web Application (NEW - November 2025)

### Features
SpikeTrade Mobile is a Flask-based web application optimized for iPhone and mobile devices:

#### Core Features
- **Real-time Buy Signals**: WebSocket-powered live updates of buy signals
- **Strategy Aggressiveness Control**: 1-10 slider that automatically adjusts:
  - Signal quality thresholds (combo_signal_threshold)
  - Price ROC spike detection sensitivity
  - Stop loss percentages
  - Conservative (1-2): Highest quality signals, tightest stops
  - Balanced (5): Moderate risk/reward
  - Aggressive (9-10): Maximum signals, wider stops
  
- **Basic Settings**: 
  - Questrade API token configuration
  - Trading parameters (equity per trade, max trades, stop loss)
  - Active tickers management
  - Signal thresholds

- **Advanced Settings**:
  - Indicator periods (RSI, Bollinger Bands, MFI, VWAP)
  - ROC periods for all 8 indicators
  - Spike detection z-score thresholds for each indicator
  - Data warmup and collection settings
  - Toggle switches for individual spike detection features

#### Technical Implementation
- **Framework**: Flask with Flask-SocketIO
- **Real-time Updates**: WebSocket connections for live signal streaming
- **Mobile-First Design**: iOS-optimized UI with responsive layout
- **Settings Persistence**: JSON-based configuration storage
- **Port**: 5000 (required for Replit webview)

#### Pages
1. **Signals Dashboard** (`/`): Live buy signals, connection controls, statistics
2. **Basic Settings** (`/settings`): Core trading parameters and aggressiveness
3. **Advanced Settings** (`/advanced`): Full parameter control for experienced traders

## Replit Environment Setup

### Current Configuration (as of November 2025)
- **Python Version**: 3.11.13
- **Package Manager**: uv (all dependencies managed via `pyproject.toml`)
- **GUI Environment**: VNC Desktop (for tkinter GUI applications)
- **Default Workflow**: SpikeTrade Mobile (Flask web app on port 5000)

### Running the Application in Replit
1. **Mobile Web App (Default)**: The workflow automatically launches the Flask mobile app on port 5000
   - Access via the Webview at the top of the page
   - Mobile-optimized interface for iPhone and other devices
   - Real-time buy signals with WebSocket updates
   - Basic and advanced settings pages
   - Aggressiveness slider for strategy control
   
2. **Desktop Trading Application**: To run the full desktop GUI app:
   - Stop the current workflow
   - Run: `uv run python main.py` or `uv run python launch.py`
   - On Windows: Double-click `launch_desktop.bat`
   - Access through VNC desktop (in Replit)

3. **Market Scanner GUI**: To run the market scanner:
   - Run: `uv run python scanner_gui.py`
   - Access through VNC desktop

4. **Command-Line Scanner**: For console-only mode:
   - Run: `uv run python scanner_launcher.py`
   - This mode auto-starts scanning (no GUI)

### Validation
Run `uv run python validate.py` to verify all dependencies and modules are working correctly.

### Dependencies Installed
All dependencies are automatically synced via `uv sync`:
- matplotlib (3.10.7) - Charting and visualization
- numpy (2.3.4) - Numerical computing
- pandas (2.3.3) - Data analysis
- pillow (12.0.0) - Image processing
- requests (2.32.5) - HTTP requests
- scikit-learn (1.7.2) - Machine learning
- yfinance (0.2.66) - Market data retrieval