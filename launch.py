#!/usr/bin/env python3
"""
SpikeTrade Desktop Application Launcher
Simple launcher script for the SpikeTrade trading application
"""

import sys
import os
import subprocess

def main():
    """Launch SpikeTrade Desktop Application"""
    print("=" * 60)
    print("  SpikeTrade Desktop - Professional Trading Application")
    print("=" * 60)
    print()
    print("Starting application...")
    print()
    
    try:
        # Run the main application
        subprocess.run([sys.executable, "main.py"], check=True)
    except KeyboardInterrupt:
        print("\n\nApplication closed by user.")
        sys.exit(0)
    except Exception as e:
        print(f"\n\nError launching application: {e}")
        print("\nPlease ensure all dependencies are installed:")
        print("  uv sync")
        sys.exit(1)

if __name__ == "__main__":
    main()
