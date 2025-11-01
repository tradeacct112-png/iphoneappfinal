#!/usr/bin/env python3
"""
Market Scanner GUI Application
Standalone GUI for discovering momentum stocks
Features: Questrade token input, configurable scanning, desktop notifications
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import threading
import logging
import json
import os
import time
from datetime import datetime
from typing import Dict, List, Optional
import sys

# Import custom modules
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from src.market_scanner import MarketScanner
from src.questrade_client import QuestradeClient

# Try to import Windows toast notifications
try:
    from win10toast import ToastNotifier
    WINDOWS_TOAST_AVAILABLE = True
except ImportError:
    WINDOWS_TOAST_AVAILABLE = False

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Theme colors - matching SpikeTrade
COLORS = {
    'bg_dark': '#FAFBFC',
    'bg_medium': '#FFFFFF',
    'bg_light': '#F5F7FA',
    'accent_blue': '#3B5A7D',
    'accent_cyan': '#4A6B8A',
    'text_dark': '#1A2332',
    'text_gray': '#4A5A6D',
    'border': '#D4DAE4',
    'primary': '#3B5A7D',
    'success_green': '#10B981',
    'warning_amber': '#D97706',
    'error_red': '#EF4444',
}


class RoundedButton(tk.Canvas):
    """Modern rounded button"""
    def __init__(self, parent, text="", command=None, width=120, height=36, **kwargs):
        try:
            parent_bg = parent['bg']
        except (KeyError, tk.TclError):
            parent_bg = COLORS['bg_dark']
        
        super().__init__(parent, width=width, height=height, 
                       highlightthickness=0, bg=parent_bg)
        
        self.command = command
        self.bg_color = COLORS['primary']
        self.hover_color = COLORS['accent_cyan']
        self.text = text
        self.width = width
        self.height = height
        
        self.draw_button(self.bg_color)
        self.bind('<Enter>', self.on_enter)
        self.bind('<Leave>', self.on_leave)
        self.bind('<Button-1>', self.on_click)
    
    def draw_button(self, bg_color):
        self.delete('all')
        self.create_rounded_rect(0, 0, self.width, self.height, 10, 
                                fill=bg_color, outline=COLORS['accent_cyan'])
        self.create_text(self.width//2, self.height//2, 
                       text=self.text, fill='#FFFFFF', 
                       font=('Segoe UI', 10, 'bold'))
    
    def create_rounded_rect(self, x1, y1, x2, y2, radius, **kwargs):
        points = [x1+radius, y1, x2-radius, y1, x2, y1, x2, y1+radius,
                 x2, y2-radius, x2, y2, x2-radius, y2, x1+radius, y2,
                 x1, y2, x1, y2-radius, x1, y1+radius, x1, y1]
        return self.create_polygon(points, smooth=True, **kwargs)
    
    def on_enter(self, event):
        self.draw_button(self.hover_color)
    
    def on_leave(self, event):
        self.draw_button(self.bg_color)
    
    def on_click(self, event):
        if self.command:
            self.command()


class NotificationManagerAdapter:
    """Notification manager adapter for GUI integration"""
    def __init__(self, gui_instance):
        self.gui = gui_instance
        self.logger = logging.getLogger(__name__)
    
    def send_windows_notification(self, title, message, duration=10):
        """Send Windows desktop notification"""
        self.gui.root.after(0, lambda: self.gui.show_notification_from_thread(title, message))


class MarketScannerGUI:
    """GUI Application for Market Scanner"""
    
    def __init__(self, root):
        self.root = root
        self.root.title("SpikeTrade Market Scanner - Momentum Stock Detector")
        self.root.geometry("900x700")
        self.root.configure(bg=COLORS['bg_dark'])
        
        # State
        self.scanner = None
        self.scanner_thread = None
        self.is_scanning = False
        self.stop_event = threading.Event()
        self.questrade_client = None
        self.toast_notifier = ToastNotifier() if WINDOWS_TOAST_AVAILABLE else None
        self.notification_manager = NotificationManagerAdapter(self)
        
        # Settings file
        self.settings_file = "scanner_settings.json"
        
        # Create UI
        self.create_ui()
        
        # Load saved settings
        self.load_settings()
        
        self.logger = logging.getLogger(__name__)
    
    def create_ui(self):
        """Create the user interface"""
        # Main container
        main_frame = tk.Frame(self.root, bg=COLORS['bg_dark'])
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Header
        header_frame = tk.Frame(main_frame, bg=COLORS['bg_dark'])
        header_frame.pack(fill=tk.X, pady=(0, 10))
        
        title_label = tk.Label(header_frame, text="🔍 Market Scanner", 
                              font=('Segoe UI', 18, 'bold'),
                              bg=COLORS['bg_dark'], fg=COLORS['text_dark'])
        title_label.pack(side=tk.LEFT)
        
        subtitle_label = tk.Label(header_frame, 
                                 text="Discover momentum stocks automatically",
                                 font=('Segoe UI', 10),
                                 bg=COLORS['bg_dark'], fg=COLORS['text_gray'])
        subtitle_label.pack(side=tk.LEFT, padx=(10, 0))
        
        # Create notebook for tabs
        self.notebook = ttk.Notebook(main_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True)
        
        # Tab 1: Configuration
        self.create_config_tab()
        
        # Tab 2: Scanner Status
        self.create_status_tab()
        
        # Tab 3: Results
        self.create_results_tab()
        
        # Bottom controls
        control_frame = tk.Frame(main_frame, bg=COLORS['bg_dark'])
        control_frame.pack(fill=tk.X, pady=(10, 0))
        
        self.start_btn = RoundedButton(control_frame, text="Start Scanning", 
                                      command=self.start_scanning, 
                                      width=150, height=40)
        self.start_btn.pack(side=tk.LEFT, padx=5)
        
        self.stop_btn = RoundedButton(control_frame, text="Stop Scanning",
                                     command=self.stop_scanning,
                                     width=150, height=40)
        self.stop_btn.pack(side=tk.LEFT, padx=5)
        
        save_btn = RoundedButton(control_frame, text="Save Settings",
                                command=self.save_settings,
                                width=150, height=40)
        save_btn.pack(side=tk.RIGHT, padx=5)
    
    def create_config_tab(self):
        """Create configuration tab"""
        config_frame = tk.Frame(self.notebook, bg=COLORS['bg_medium'])
        self.notebook.add(config_frame, text="Configuration")
        
        # Scrollable frame
        canvas = tk.Canvas(config_frame, bg=COLORS['bg_medium'], highlightthickness=0)
        scrollbar = ttk.Scrollbar(config_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=COLORS['bg_medium'])
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=10)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Questrade API Section
        api_section = tk.LabelFrame(scrollable_frame, text="Questrade API Configuration",
                                   bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                   font=('Segoe UI', 11, 'bold'), padx=10, pady=10)
        api_section.pack(fill=tk.X, padx=10, pady=10)
        
        tk.Label(api_section, text="Refresh Token:", bg=COLORS['bg_medium'],
                fg=COLORS['text_dark'], font=('Segoe UI', 10)).grid(row=0, column=0, sticky='w', pady=5)
        
        self.token_entry = tk.Entry(api_section, width=50, font=('Segoe UI', 10), show='*')
        self.token_entry.grid(row=0, column=1, padx=10, pady=5)
        
        test_btn = RoundedButton(api_section, text="Test Connection", 
                                command=self.test_connection, width=120, height=30)
        test_btn.grid(row=0, column=2, padx=5, pady=5)
        
        tk.Label(api_section, text="Optional - Leave blank to use yfinance only",
                bg=COLORS['bg_medium'], fg=COLORS['text_gray'],
                font=('Segoe UI', 9)).grid(row=1, column=1, sticky='w', pady=(0, 5))
        
        # Scanning Criteria Section
        criteria_section = tk.LabelFrame(scrollable_frame, text="Scanning Criteria",
                                        bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                        font=('Segoe UI', 11, 'bold'), padx=10, pady=10)
        criteria_section.pack(fill=tk.X, padx=10, pady=10)
        
        # Price Range
        tk.Label(criteria_section, text="Min Price ($):", bg=COLORS['bg_medium'],
                fg=COLORS['text_dark']).grid(row=0, column=0, sticky='w', pady=5)
        self.min_price_var = tk.DoubleVar(value=1.50)
        tk.Spinbox(criteria_section, from_=0.10, to=100.0, increment=0.10,
                  textvariable=self.min_price_var, width=15).grid(row=0, column=1, padx=10, pady=5)
        
        tk.Label(criteria_section, text="Max Price ($):", bg=COLORS['bg_medium'],
                fg=COLORS['text_dark']).grid(row=0, column=2, sticky='w', pady=5)
        self.max_price_var = tk.DoubleVar(value=10.00)
        tk.Spinbox(criteria_section, from_=0.10, to=1000.0, increment=0.10,
                  textvariable=self.max_price_var, width=15).grid(row=0, column=3, padx=10, pady=5)
        
        # Volume
        tk.Label(criteria_section, text="Min Volume:", bg=COLORS['bg_medium'],
                fg=COLORS['text_dark']).grid(row=1, column=0, sticky='w', pady=5)
        self.min_volume_var = tk.IntVar(value=750000)
        tk.Spinbox(criteria_section, from_=10000, to=10000000, increment=50000,
                  textvariable=self.min_volume_var, width=15).grid(row=1, column=1, padx=10, pady=5)
        
        # Gain %
        tk.Label(criteria_section, text="Min Gain (%):", bg=COLORS['bg_medium'],
                fg=COLORS['text_dark']).grid(row=1, column=2, sticky='w', pady=5)
        self.min_gain_var = tk.DoubleVar(value=12.0)
        tk.Spinbox(criteria_section, from_=1.0, to=100.0, increment=1.0,
                  textvariable=self.min_gain_var, width=15).grid(row=1, column=3, padx=10, pady=5)
        
        # Scanning Settings Section
        scan_section = tk.LabelFrame(scrollable_frame, text="Scanning Settings",
                                    bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                    font=('Segoe UI', 11, 'bold'), padx=10, pady=10)
        scan_section.pack(fill=tk.X, padx=10, pady=10)
        
        tk.Label(scan_section, text="Scan Interval (seconds):", bg=COLORS['bg_medium'],
                fg=COLORS['text_dark']).grid(row=0, column=0, sticky='w', pady=5)
        self.scan_interval_var = tk.IntVar(value=60)
        tk.Spinbox(scan_section, from_=10, to=600, increment=10,
                  textvariable=self.scan_interval_var, width=15).grid(row=0, column=1, padx=10, pady=5)
        
        tk.Label(scan_section, text="Top N Stocks:", bg=COLORS['bg_medium'],
                fg=COLORS['text_dark']).grid(row=0, column=2, sticky='w', pady=5)
        self.top_n_var = tk.IntVar(value=50)
        tk.Spinbox(scan_section, from_=10, to=200, increment=10,
                  textvariable=self.top_n_var, width=15).grid(row=0, column=3, padx=10, pady=5)
        
        # Extended Hours
        self.extended_hours_var = tk.BooleanVar(value=True)
        tk.Checkbutton(scan_section, text="Scan Extended Hours (Pre-Market & After-Hours)",
                      variable=self.extended_hours_var, bg=COLORS['bg_medium'],
                      fg=COLORS['text_dark'], font=('Segoe UI', 10)).grid(row=1, column=0, columnspan=4, sticky='w', pady=10)
        
        # Notifications
        self.notifications_var = tk.BooleanVar(value=True)
        tk.Checkbutton(scan_section, text="Enable Desktop Notifications",
                      variable=self.notifications_var, bg=COLORS['bg_medium'],
                      fg=COLORS['text_dark'], font=('Segoe UI', 10)).grid(row=2, column=0, columnspan=4, sticky='w', pady=5)
    
    def create_status_tab(self):
        """Create status monitoring tab"""
        status_frame = tk.Frame(self.notebook, bg=COLORS['bg_medium'])
        self.notebook.add(status_frame, text="Scanner Status")
        
        # Status display
        status_info = tk.LabelFrame(status_frame, text="Current Status",
                                   bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                   font=('Segoe UI', 11, 'bold'), padx=10, pady=10)
        status_info.pack(fill=tk.X, padx=10, pady=10)
        
        self.status_label = tk.Label(status_info, text="Status: Idle",
                                    bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                    font=('Segoe UI', 12, 'bold'))
        self.status_label.pack(pady=5)
        
        self.market_status_label = tk.Label(status_info, text="Market: Not Checked",
                                           bg=COLORS['bg_medium'], fg=COLORS['text_gray'],
                                           font=('Segoe UI', 10))
        self.market_status_label.pack(pady=5)
        
        # Statistics
        stats_frame = tk.LabelFrame(status_frame, text="Statistics",
                                   bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                   font=('Segoe UI', 11, 'bold'), padx=10, pady=10)
        stats_frame.pack(fill=tk.X, padx=10, pady=10)
        
        self.scans_label = tk.Label(stats_frame, text="Scans Completed: 0",
                                   bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                   font=('Segoe UI', 10))
        self.scans_label.pack(anchor='w', pady=2)
        
        self.newcomers_label = tk.Label(stats_frame, text="Newcomers Found: 0",
                                       bg=COLORS['bg_medium'], fg=COLORS['success_green'],
                                       font=('Segoe UI', 10, 'bold'))
        self.newcomers_label.pack(anchor='w', pady=2)
        
        self.tracking_label = tk.Label(stats_frame, text="Currently Tracking: 0 stocks",
                                      bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                      font=('Segoe UI', 10))
        self.tracking_label.pack(anchor='w', pady=2)
        
        self.uptime_label = tk.Label(stats_frame, text="Uptime: --",
                                    bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                    font=('Segoe UI', 10))
        self.uptime_label.pack(anchor='w', pady=2)
        
        # Activity Log
        log_frame = tk.LabelFrame(status_frame, text="Activity Log",
                                 bg=COLORS['bg_medium'], fg=COLORS['text_dark'],
                                 font=('Segoe UI', 11, 'bold'), padx=10, pady=10)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        self.log_text = scrolledtext.ScrolledText(log_frame, height=15, 
                                                 bg='#FFFFFF', fg=COLORS['text_dark'],
                                                 font=('Consolas', 9))
        self.log_text.pack(fill=tk.BOTH, expand=True)
    
    def create_results_tab(self):
        """Create results display tab"""
        results_frame = tk.Frame(self.notebook, bg=COLORS['bg_medium'])
        self.notebook.add(results_frame, text="Scan Results")
        
        # Results table
        table_frame = tk.Frame(results_frame, bg=COLORS['bg_medium'])
        table_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        columns = ('Symbol', 'Price', 'Gain %', 'Volume', 'Time')
        self.results_tree = ttk.Treeview(table_frame, columns=columns, show='headings', height=20)
        
        # Define headings
        self.results_tree.heading('Symbol', text='Symbol')
        self.results_tree.heading('Price', text='Price ($)')
        self.results_tree.heading('Gain %', text='Gain %')
        self.results_tree.heading('Volume', text='Volume')
        self.results_tree.heading('Time', text='Time')
        
        # Define column widths
        self.results_tree.column('Symbol', width=100)
        self.results_tree.column('Price', width=100)
        self.results_tree.column('Gain %', width=100)
        self.results_tree.column('Volume', width=150)
        self.results_tree.column('Time', width=150)
        
        # Scrollbar
        scrollbar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.results_tree.yview)
        self.results_tree.configure(yscroll=scrollbar.set)
        
        self.results_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Clear button
        clear_btn = RoundedButton(results_frame, text="Clear Results",
                                 command=self.clear_results, width=120, height=30)
        clear_btn.pack(pady=10)
    
    def test_connection(self):
        """Test Questrade connection"""
        token = self.token_entry.get().strip()
        
        if not token:
            messagebox.showwarning("No Token", "Please enter a Questrade refresh token first.")
            return
        
        try:
            self.log("Testing Questrade connection...")
            client = QuestradeClient(token)
            
            if client.authenticate():
                self.questrade_client = client
                messagebox.showinfo("Success", "✅ Questrade connection successful!")
                self.log("✅ Questrade connected successfully")
            else:
                messagebox.showerror("Error", "❌ Failed to authenticate with Questrade")
                self.log("❌ Questrade authentication failed")
        except Exception as e:
            messagebox.showerror("Error", f"Connection error: {str(e)}")
            self.log(f"❌ Connection error: {e}")
    
    def start_scanning(self):
        """Start the scanner"""
        if self.is_scanning:
            messagebox.showwarning("Already Running", "Scanner is already running!")
            return
        
        # Get Questrade client if token provided
        token = self.token_entry.get().strip()
        if token and not self.questrade_client:
            try:
                self.questrade_client = QuestradeClient(token)
                if not self.questrade_client.authenticate():
                    self.log("⚠️ Questrade unavailable - using yfinance only")
                    self.questrade_client = None
            except Exception as e:
                self.log(f"⚠️ Questrade error: {e} - using yfinance only")
                self.questrade_client = None
        
        # Create scanner with notification manager
        self.scanner = MarketScanner(
            questrade_client=self.questrade_client,
            notification_manager=self.notification_manager
        )
        
        # Configure scanner
        self.scanner.config['min_price'] = self.min_price_var.get()
        self.scanner.config['max_price'] = self.max_price_var.get()
        self.scanner.config['min_volume'] = self.min_volume_var.get()
        self.scanner.config['min_intraday_gain_pct'] = self.min_gain_var.get()
        self.scanner.config['scan_interval_seconds'] = self.scan_interval_var.get()
        self.scanner.config['top_n_stocks'] = self.top_n_var.get()
        self.scanner.config['scan_extended_hours'] = self.extended_hours_var.get()
        
        # Clear stop event
        self.stop_event.clear()
        
        # Start scanner in thread
        self.is_scanning = True
        self.scanner_thread = threading.Thread(target=self.run_scanner, daemon=True)
        self.scanner_thread.start()
        
        self.status_label.config(text="Status: 🟢 Scanning", fg=COLORS['success_green'])
        self.log("🚀 Scanner started!")
        
        # Start status updater
        self.update_status()
    
    def run_scanner(self):
        """Run scanner in background thread with GUI-controlled loop"""
        try:
            self.log("=" * 60)
            self.log("🔍 MARKET SCANNER STARTED - Newcomer Detection")
            self.log("=" * 60)
            self.log(f"Criteria: ${self.scanner.config['min_price']}-${self.scanner.config['max_price']}, "
                    f"Vol>{self.scanner.config['min_volume']:,}, "
                    f"Gain>{self.scanner.config['min_intraday_gain_pct']}%")
            self.log(f"Scanning: Top {self.scanner.config['top_n_stocks']} stocks by volume")
            self.log(f"Extended Hours: {'Enabled' if self.scanner.config['scan_extended_hours'] else 'Disabled'}")
            self.log("=" * 60)
            
            while not self.stop_event.is_set():
                scan_start = time.time()
                
                # Check if market is open
                is_open, market_status = self.scanner.is_market_open()
                
                if not is_open:
                    self.log(f"⏸️  {market_status} - Waiting...")
                    # Wait with frequent stop checks
                    for _ in range(30):  # 30 x 10 sec = 5 min
                        if self.stop_event.is_set():
                            break
                        time.sleep(10)
                    continue
                
                self.scanner.scan_count += 1
                self.log(f"\n📊 Scan #{self.scanner.scan_count} - {market_status}")
                
                # Run scan
                qualifiers = self.scanner.scan_market()
                
                # Check for newcomers
                newcomers = self.scanner.detect_newcomers(qualifiers)
                
                if newcomers:
                    # Process each newcomer
                    for stock in newcomers:
                        # Add to results table (thread-safe)
                        self.root.after(0, lambda s=stock, ms=market_status: self.add_result(s, ms))
                        
                    # Send alerts
                    self.scanner.alert_newcomers(newcomers, market_status)
                
                # Performance logging
                scan_duration = time.time() - scan_start
                uptime_mins = (datetime.now() - self.scanner.start_time).total_seconds() / 60
                
                self.log(f"✅ Scan complete: {len(qualifiers)} qualified, "
                        f"{len(newcomers)} newcomers, "
                        f"{scan_duration:.1f}s, "
                        f"Uptime: {uptime_mins:.0f}m")
                
                # Wait before next scan (with frequent stop checks)
                scan_interval = self.scanner.config['scan_interval_seconds']
                for _ in range(scan_interval):
                    if self.stop_event.is_set():
                        break
                    time.sleep(1)
            
            self.log("\n🛑 Scanner stopped by user")
            
        except Exception as e:
            self.logger.error(f"Scanner error: {e}", exc_info=True)
            self.log(f"❌ Scanner error: {e}")
        finally:
            self.is_scanning = False
            self.root.after(0, lambda: self.status_label.config(
                text="Status: ⭕ Stopped", fg=COLORS['warning_amber']))
    
    def stop_scanning(self):
        """Stop the scanner"""
        if not self.is_scanning:
            messagebox.showinfo("Not Running", "Scanner is not currently running.")
            return
        
        self.log("Stopping scanner...")
        self.stop_event.set()
        self.status_label.config(text="Status: ⏸️ Stopping...", fg=COLORS['warning_amber'])
    
    def update_status(self):
        """Update status display continuously"""
        if self.is_scanning and self.scanner:
            try:
                status = self.scanner.get_status()
                
                self.scans_label.config(text=f"Scans Completed: {status['scans_completed']}")
                self.newcomers_label.config(text=f"Newcomers Found: {status['newcomers_found']}")
                self.tracking_label.config(text=f"Currently Tracking: {status['currently_tracking']} stocks")
                self.uptime_label.config(text=f"Uptime: {status['uptime_str']}")
                
                # Check market status
                is_open, market_status = self.scanner.is_market_open()
                self.market_status_label.config(text=f"Market: {market_status}")
            except Exception as e:
                self.logger.debug(f"Status update error: {e}")
            
            # Schedule next update (continue while scanning)
            self.root.after(1000, self.update_status)
    
    def add_result(self, stock, market_status):
        """Add result to table"""
        self.results_tree.insert('', 0, values=(
            stock['symbol'],
            f"${stock['price']:.2f}",
            f"{stock['intraday_gain_pct']:+.1f}%",
            f"{stock['volume']:,}",
            stock['timestamp'].strftime('%H:%M:%S')
        ))
        
        self.log(f"🆕 {stock['symbol']}: ${stock['price']:.2f} ({stock['intraday_gain_pct']:+.1f}%) - {market_status}")
    
    def show_notification_from_thread(self, title, message):
        """Show notification from background thread (called via root.after)"""
        if not self.notifications_var.get():
            return
        
        if self.toast_notifier and WINDOWS_TOAST_AVAILABLE:
            try:
                threading.Thread(target=lambda: self.toast_notifier.show_toast(
                    title, message, duration=10, threaded=True
                ), daemon=True).start()
            except Exception as e:
                self.logger.debug(f"Toast notification error: {e}")
                # Fallback to tkinter popup
                self.show_tkinter_notification(title, message)
        else:
            # Fallback: Show tkinter notification
            self.show_tkinter_notification(title, message)
    
    def show_tkinter_notification(self, title, message):
        """Show notification using tkinter popup"""
        notification = tk.Toplevel(self.root)
        notification.title("Scanner Alert")
        notification.geometry("350x150")
        notification.configure(bg=COLORS['success_green'])
        
        # Make it stay on top
        notification.attributes('-topmost', True)
        
        title_label = tk.Label(notification, text=title, 
                              bg=COLORS['success_green'], fg='#FFFFFF',
                              font=('Segoe UI', 12, 'bold'))
        title_label.pack(pady=10)
        
        message_label = tk.Label(notification, text=message,
                                bg=COLORS['success_green'], fg='#FFFFFF',
                                font=('Segoe UI', 10), justify=tk.LEFT)
        message_label.pack(pady=10)
        
        close_btn = RoundedButton(notification, text="Close", 
                                  command=notification.destroy,
                                  width=100, height=30)
        close_btn.pack(pady=10)
        
        # Auto-close after 10 seconds
        notification.after(10000, notification.destroy)
    
    def clear_results(self):
        """Clear results table"""
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)
        self.log("Results cleared")
    
    def log(self, message):
        """Add message to log (thread-safe)"""
        timestamp = datetime.now().strftime('%H:%M:%S')
        # Use root.after to ensure thread-safe widget access
        self.root.after(0, self._log_internal, f"[{timestamp}] {message}\n")
    
    def _log_internal(self, formatted_message):
        """Internal log method that runs on main thread"""
        self.log_text.insert(tk.END, formatted_message)
        self.log_text.see(tk.END)
    
    def save_settings(self):
        """Save settings to file"""
        settings = {
            'refresh_token': self.token_entry.get().strip(),
            'min_price': self.min_price_var.get(),
            'max_price': self.max_price_var.get(),
            'min_volume': self.min_volume_var.get(),
            'min_gain_pct': self.min_gain_var.get(),
            'scan_interval': self.scan_interval_var.get(),
            'top_n_stocks': self.top_n_var.get(),
            'extended_hours': self.extended_hours_var.get(),
            'notifications': self.notifications_var.get(),
        }
        
        try:
            with open(self.settings_file, 'w') as f:
                json.dump(settings, f, indent=2)
            messagebox.showinfo("Success", "Settings saved successfully!")
            self.log("✅ Settings saved")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save settings: {e}")
            self.log(f"❌ Save error: {e}")
    
    def load_settings(self):
        """Load settings from file"""
        if not os.path.exists(self.settings_file):
            return
        
        try:
            with open(self.settings_file, 'r') as f:
                settings = json.load(f)
            
            self.token_entry.delete(0, tk.END)
            self.token_entry.insert(0, settings.get('refresh_token', ''))
            
            self.min_price_var.set(settings.get('min_price', 1.50))
            self.max_price_var.set(settings.get('max_price', 10.00))
            self.min_volume_var.set(settings.get('min_volume', 750000))
            self.min_gain_var.set(settings.get('min_gain_pct', 12.0))
            self.scan_interval_var.set(settings.get('scan_interval', 60))
            self.top_n_var.set(settings.get('top_n_stocks', 50))
            self.extended_hours_var.set(settings.get('extended_hours', True))
            self.notifications_var.set(settings.get('notifications', True))
            
            self.log("✅ Settings loaded")
        except Exception as e:
            self.log(f"⚠️ Could not load settings: {e}")


def main():
    """Main entry point"""
    root = tk.Tk()
    app = MarketScannerGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
