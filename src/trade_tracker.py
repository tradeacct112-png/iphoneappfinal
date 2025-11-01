"""
Trade Tracker - Records and manages complete trade history

Tracks buy/sell trade pairs with entry/exit prices, profit/loss, timestamps,
and the signals that triggered them. Provides export functionality for analysis.
"""

import json
import csv
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict
import threading


@dataclass
class Trade:
    """Represents a complete trade from entry to exit"""
    trade_id: str
    symbol: str
    entry_time: str
    entry_price: float
    entry_signal: str
    exit_time: Optional[str] = None
    exit_price: Optional[float] = None
    exit_signal: Optional[str] = None
    profit_loss_pct: Optional[float] = None
    profit_loss_dollar: Optional[float] = None
    shares: float = 0.0
    status: str = "OPEN"
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization"""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'Trade':
        """Create Trade from dictionary"""
        return cls(**data)


class TradeTracker:
    """
    Manages complete trade history with buy/sell pairs.
    
    Features:
    - Thread-safe trade recording
    - Automatic P/L calculation
    - Export to CSV/JSON
    - Trade filtering and statistics
    """
    
    def __init__(self, save_path: str = "trade_history.json"):
        self.save_path = save_path
        self.trades: List[Trade] = []
        self.lock = threading.Lock()
        self.trade_counter = 0
        
        self.load_trades()
    
    def open_trade(self, symbol: str, entry_price: float, entry_signal: str, 
                   shares: float = 1.0) -> str:
        """
        Open a new trade position.
        
        Args:
            symbol: Ticker symbol
            entry_price: Entry price
            entry_signal: Description of buy signal that triggered entry
            shares: Number of shares (default 1.0 for percentage tracking)
            
        Returns:
            trade_id: Unique identifier for this trade
        """
        with self.lock:
            self.trade_counter += 1
            trade_id = f"{symbol}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{self.trade_counter}"
            
            trade = Trade(
                trade_id=trade_id,
                symbol=symbol,
                entry_time=datetime.now().isoformat(),
                entry_price=entry_price,
                entry_signal=entry_signal,
                shares=shares,
                status="OPEN"
            )
            
            self.trades.append(trade)
            self.save_trades()
            
            return trade_id
    
    def close_trade(self, trade_id: str, exit_price: float, exit_signal: str) -> Optional[Trade]:
        """
        Close an open trade position.
        
        Args:
            trade_id: Trade identifier
            exit_price: Exit price
            exit_signal: Description of sell signal that triggered exit
            
        Returns:
            Updated Trade object or None if not found
        """
        with self.lock:
            for trade in self.trades:
                if trade.trade_id == trade_id and trade.status == "OPEN":
                    trade.exit_time = datetime.now().isoformat()
                    trade.exit_price = exit_price
                    trade.exit_signal = exit_signal
                    trade.status = "CLOSED"
                    
                    trade.profit_loss_pct = ((exit_price - trade.entry_price) / trade.entry_price) * 100
                    trade.profit_loss_dollar = (exit_price - trade.entry_price) * trade.shares
                    
                    self.save_trades()
                    return trade
            
            return None
    
    def close_trade_by_symbol(self, symbol: str, exit_price: float, exit_signal: str) -> Optional[Trade]:
        """
        Close the most recent open trade for a symbol.
        
        Args:
            symbol: Ticker symbol
            exit_price: Exit price
            exit_signal: Description of sell signal
            
        Returns:
            Updated Trade object or None if no open trade found
        """
        with self.lock:
            open_trades = [t for t in self.trades if t.symbol == symbol and t.status == "OPEN"]
            
            if not open_trades:
                return None
            
            most_recent = open_trades[-1]
            return self.close_trade(most_recent.trade_id, exit_price, exit_signal)
    
    def get_open_trades(self, symbol: Optional[str] = None) -> List[Trade]:
        """
        Get all open trades, optionally filtered by symbol.
        
        Args:
            symbol: Optional ticker symbol to filter by
            
        Returns:
            List of open Trade objects
        """
        with self.lock:
            open_trades = [t for t in self.trades if t.status == "OPEN"]
            
            if symbol:
                open_trades = [t for t in open_trades if t.symbol == symbol]
            
            return open_trades
    
    def get_closed_trades(self, symbol: Optional[str] = None) -> List[Trade]:
        """Get all closed trades, optionally filtered by symbol"""
        with self.lock:
            closed_trades = [t for t in self.trades if t.status == "CLOSED"]
            
            if symbol:
                closed_trades = [t for t in closed_trades if t.symbol == symbol]
            
            return closed_trades
    
    def get_all_trades(self, symbol: Optional[str] = None) -> List[Trade]:
        """Get all trades, optionally filtered by symbol"""
        with self.lock:
            if symbol:
                return [t for t in self.trades if t.symbol == symbol]
            return self.trades.copy()
    
    def get_trade_statistics(self) -> Dict:
        """
        Calculate comprehensive trade statistics.
        
        Returns:
            Dictionary with win rate, average profit, total trades, etc.
        """
        with self.lock:
            closed_trades = [t for t in self.trades if t.status == "CLOSED"]
            
            if not closed_trades:
                return {
                    'total_trades': 0,
                    'open_trades': len([t for t in self.trades if t.status == "OPEN"]),
                    'closed_trades': 0,
                    'winning_trades': 0,
                    'losing_trades': 0,
                    'win_rate': 0.0,
                    'avg_profit_pct': 0.0,
                    'avg_loss_pct': 0.0,
                    'total_profit_pct': 0.0,
                    'largest_win_pct': 0.0,
                    'largest_loss_pct': 0.0
                }
            
            # Filter out trades with None profit_loss_pct (defensive coding)
            valid_closed_trades = [t for t in closed_trades if t.profit_loss_pct is not None]
            winning_trades = [t for t in valid_closed_trades if t.profit_loss_pct > 0]
            losing_trades = [t for t in valid_closed_trades if t.profit_loss_pct <= 0]
            
            stats = {
                'total_trades': len(self.trades),
                'open_trades': len([t for t in self.trades if t.status == "OPEN"]),
                'closed_trades': len(valid_closed_trades),
                'winning_trades': len(winning_trades),
                'losing_trades': len(losing_trades),
                'win_rate': (len(winning_trades) / len(valid_closed_trades)) * 100 if valid_closed_trades else 0.0,
                'avg_profit_pct': sum(t.profit_loss_pct for t in winning_trades) / len(winning_trades) if winning_trades else 0.0,
                'avg_loss_pct': sum(t.profit_loss_pct for t in losing_trades) / len(losing_trades) if losing_trades else 0.0,
                'total_profit_pct': sum(t.profit_loss_pct for t in valid_closed_trades),
                'largest_win_pct': max((t.profit_loss_pct for t in winning_trades), default=0.0),
                'largest_loss_pct': min((t.profit_loss_pct for t in losing_trades), default=0.0)
            }
            
            return stats
    
    def export_to_csv(self, filepath: str, include_open: bool = True) -> bool:
        """
        Export trade history to CSV file.
        
        Args:
            filepath: Path for CSV export
            include_open: Whether to include open trades
            
        Returns:
            True if successful, False otherwise
        """
        try:
            with self.lock:
                trades_to_export = self.trades if include_open else self.get_closed_trades()
                
                if not trades_to_export:
                    return False
                
                with open(filepath, 'w', newline='') as csvfile:
                    fieldnames = ['trade_id', 'symbol', 'entry_time', 'entry_price', 'entry_signal',
                                'exit_time', 'exit_price', 'exit_signal', 'profit_loss_pct',
                                'profit_loss_dollar', 'shares', 'status']
                    
                    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                    writer.writeheader()
                    
                    for trade in trades_to_export:
                        writer.writerow(trade.to_dict())
                
                return True
        except Exception as e:
            print(f"Error exporting to CSV: {e}")
            return False
    
    def save_trades(self) -> bool:
        """Save trades to JSON file"""
        try:
            with open(self.save_path, 'w') as f:
                trades_data = [t.to_dict() for t in self.trades]
                json.dump(trades_data, f, indent=2)
            return True
        except Exception as e:
            print(f"Error saving trades: {e}")
            return False
    
    def load_trades(self) -> bool:
        """Load trades from JSON file"""
        try:
            with open(self.save_path, 'r') as f:
                trades_data = json.load(f)
                self.trades = [Trade.from_dict(t) for t in trades_data]
                
                if self.trades:
                    max_counter = max(int(t.trade_id.split('_')[-1]) for t in self.trades)
                    self.trade_counter = max_counter
                
            return True
        except FileNotFoundError:
            self.trades = []
            return True
        except Exception as e:
            print(f"Error loading trades: {e}")
            self.trades = []
            return False
    
    def clear_all_trades(self, confirm: bool = False) -> bool:
        """
        Clear all trade history.
        
        Args:
            confirm: Must be True to actually clear
            
        Returns:
            True if cleared, False if not confirmed
        """
        if not confirm:
            return False
        
        with self.lock:
            self.trades = []
            self.trade_counter = 0
            self.save_trades()
            return True


if __name__ == '__main__':
    tracker = TradeTracker()
    
    print("=== Trade Tracker Demo ===\n")
    
    trade1_id = tracker.open_trade("AAPL", 150.00, "Price ROC spike + RSI divergence", shares=10)
    print(f"Opened trade: {trade1_id}")
    
    trade2_id = tracker.open_trade("GOOGL", 2800.00, "Volume spike + Bollinger breakout", shares=5)
    print(f"Opened trade: {trade2_id}")
    
    closed = tracker.close_trade(trade1_id, 157.50, "Fibonacci 5% target reached")
    if closed:
        print(f"\nClosed trade: {closed.trade_id}")
        print(f"  P/L: {closed.profit_loss_pct:.2f}% (${closed.profit_loss_dollar:.2f})")
    
    print(f"\nOpen trades: {len(tracker.get_open_trades())}")
    print(f"Closed trades: {len(tracker.get_closed_trades())}")
    
    stats = tracker.get_trade_statistics()
    print(f"\nStatistics:")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    
    tracker.export_to_csv("demo_trades.csv")
    print(f"\nExported to demo_trades.csv")
