"""
Configuration module for Kalshi Arbitrage Bot.
Loads settings from environment variables with sensible defaults.
"""
import os
from dataclasses import dataclass
from typing import Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


@dataclass
class KalshiConfig:
    """Configuration for Kalshi API and bot settings."""

    # Kalshi API credentials
    email: str
    password: str
    api_key: Optional[str] = None

    # API endpoints
    base_url: str = "https://trading-api.kalshi.com/trade-api/v2"
    ws_url: str = "wss://trading-api.kalshi.com/trade-api/ws/v2"

    # Trading parameters
    min_profit_threshold: float = 0.02  # Minimum 2% net profit after fees
    max_contracts_per_trade: int = 100
    max_lock_hours: float = 4.0  # Maximum time to resolution in hours

    # Risk controls
    max_exposure_per_market: int = 500  # Max contracts per market
    max_total_exposure: int = 2000  # Max total contracts across all markets
    circuit_breaker_loss: float = 100.0  # Pause trading if losses exceed this

    # Execution settings
    order_timeout_seconds: int = 10
    max_retries: int = 3
    retry_delay_seconds: float = 1.0

    # Operational modes
    dry_run: bool = True  # If True, log trades but don't execute
    enable_telegram: bool = False
    telegram_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None

    # Logging
    log_level: str = "INFO"
    log_file: str = "logs/kalshi_arb.log"

    @classmethod
    def from_env(cls) -> "KalshiConfig":
        """Load configuration from environment variables."""
        return cls(
            email=os.getenv("KALSHI_EMAIL", ""),
            password=os.getenv("KALSHI_PASSWORD", ""),
            api_key=os.getenv("KALSHI_API_KEY"),
            base_url=os.getenv("KALSHI_BASE_URL", cls.base_url),
            ws_url=os.getenv("KALSHI_WS_URL", cls.ws_url),
            min_profit_threshold=float(os.getenv("MIN_PROFIT_THRESHOLD", "0.02")),
            max_contracts_per_trade=int(os.getenv("MAX_CONTRACTS_PER_TRADE", "100")),
            max_lock_hours=float(os.getenv("MAX_LOCK_HOURS", "4.0")),
            max_exposure_per_market=int(os.getenv("MAX_EXPOSURE_PER_MARKET", "500")),
            max_total_exposure=int(os.getenv("MAX_TOTAL_EXPOSURE", "2000")),
            circuit_breaker_loss=float(os.getenv("CIRCUIT_BREAKER_LOSS", "100.0")),
            order_timeout_seconds=int(os.getenv("ORDER_TIMEOUT_SECONDS", "10")),
            max_retries=int(os.getenv("MAX_RETRIES", "3")),
            retry_delay_seconds=float(os.getenv("RETRY_DELAY_SECONDS", "1.0")),
            dry_run=os.getenv("DRY_RUN", "True").lower() in ("true", "1", "yes"),
            enable_telegram=os.getenv("ENABLE_TELEGRAM", "False").lower() in ("true", "1", "yes"),
            telegram_token=os.getenv("TELEGRAM_TOKEN"),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            log_file=os.getenv("LOG_FILE", "logs/kalshi_arb.log"),
        )

    def validate(self) -> None:
        """Validate configuration and raise ValueError if invalid."""
        if not self.email or not self.password:
            raise ValueError("KALSHI_EMAIL and KALSHI_PASSWORD must be set")

        if self.min_profit_threshold <= 0:
            raise ValueError("MIN_PROFIT_THRESHOLD must be positive")

        if self.max_lock_hours <= 0:
            raise ValueError("MAX_LOCK_HOURS must be positive")

        if self.enable_telegram and (not self.telegram_token or not self.telegram_chat_id):
            raise ValueError("TELEGRAM_TOKEN and TELEGRAM_CHAT_ID required when ENABLE_TELEGRAM=True")
