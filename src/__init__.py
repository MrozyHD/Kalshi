"""
Kalshi Arbitrage Bot - Pure intra-market arbitrage on Kalshi binary markets.

This bot detects and executes risk-free arbitrage opportunities when:
    best_yes_bid + best_no_bid < 1.00 (after fees)

Focuses on short-term markets (resolving within 1-4 hours) to minimize capital lockup.
"""

__version__ = "1.0.0"
__author__ = "Kalshi Arbitrage Bot"

from .config import KalshiConfig
from .api_client import KalshiAPIClient
from .fee_calculator import KalshiFeeCalculator
from .market_scanner import MarketScanner
from .websocket_manager import KalshiWebSocketManager, OrderbookSnapshot
from .arb_detector import ArbitrageDetector, ArbitrageOpportunity
from .executor import ArbitrageExecutor, ExecutionResult, OrderStatus
from .risk_manager import RiskManager, Position, RiskMetrics
from .alerts import setup_logging, TelegramNotifier
from .bot import KalshiArbitrageBot

__all__ = [
    "KalshiConfig",
    "KalshiAPIClient",
    "KalshiFeeCalculator",
    "MarketScanner",
    "KalshiWebSocketManager",
    "OrderbookSnapshot",
    "ArbitrageDetector",
    "ArbitrageOpportunity",
    "ArbitrageExecutor",
    "ExecutionResult",
    "OrderStatus",
    "RiskManager",
    "Position",
    "RiskMetrics",
    "setup_logging",
    "TelegramNotifier",
    "KalshiArbitrageBot",
]
