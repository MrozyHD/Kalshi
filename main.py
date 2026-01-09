#!/usr/bin/env python3
"""
Kalshi Arbitrage Bot - Main Entry Point

Pure intra-market arbitrage on Kalshi binary markets.
Detects when best_yes_bid + best_no_bid < 1.00 (after fees).
Focuses on short-term markets resolving within 1-4 hours.

Usage:
    python main.py

Configuration:
    Set environment variables in .env file (see .env.example)
"""

import asyncio
import sys
import os

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from src.bot import main

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\nBot stopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n\nFatal error: {e}")
        sys.exit(1)
