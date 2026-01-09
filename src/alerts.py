"""
Logging and alerting module.
Configures structured logging and optional Telegram notifications.
"""
import logging
import sys
from typing import Optional
import requests

from .config import KalshiConfig

# ANSI color codes for terminal output
class Colors:
    RESET = "\033[0m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    MAGENTA = "\033[95m"
    CYAN = "\033[96m"


class ColoredFormatter(logging.Formatter):
    """Formatter that adds colors to log levels."""

    LEVEL_COLORS = {
        logging.DEBUG: Colors.BLUE,
        logging.INFO: Colors.GREEN,
        logging.WARNING: Colors.YELLOW,
        logging.ERROR: Colors.RED,
        logging.CRITICAL: Colors.MAGENTA
    }

    def format(self, record):
        # Add color to level name
        levelname = record.levelname
        if record.levelno in self.LEVEL_COLORS:
            colored_levelname = (
                f"{self.LEVEL_COLORS[record.levelno]}{levelname}{Colors.RESET}"
            )
            record.levelname = colored_levelname

        return super().format(record)


def setup_logging(config: KalshiConfig) -> None:
    """
    Configure logging for the application.

    Args:
        config: Application configuration
    """
    # Create logs directory if needed
    import os
    log_dir = os.path.dirname(config.log_file)
    if log_dir and not os.path.exists(log_dir):
        os.makedirs(log_dir)

    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, config.log_level.upper(), logging.INFO))

    # Remove existing handlers
    root_logger.handlers.clear()

    # Console handler with colors
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG)
    console_formatter = ColoredFormatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    console_handler.setFormatter(console_formatter)
    root_logger.addHandler(console_handler)

    # File handler (no colors)
    file_handler = logging.FileHandler(config.log_file)
    file_handler.setLevel(logging.DEBUG)
    file_formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(file_formatter)
    root_logger.addHandler(file_handler)

    # Reduce noise from third-party libraries
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("websockets").setLevel(logging.WARNING)

    logger = logging.getLogger(__name__)
    logger.info("Logging configured")
    logger.info(f"Log level: {config.log_level}")
    logger.info(f"Log file: {config.log_file}")


class TelegramNotifier:
    """Sends notifications via Telegram bot."""

    def __init__(self, config: KalshiConfig):
        self.enabled = config.enable_telegram
        self.token = config.telegram_token
        self.chat_id = config.telegram_chat_id
        self.logger = logging.getLogger(__name__)

        if self.enabled:
            if not self.token or not self.chat_id:
                self.logger.error("Telegram enabled but token/chat_id not configured")
                self.enabled = False
            else:
                self.logger.info("Telegram notifications enabled")

    def send_message(
        self,
        message: str,
        parse_mode: Optional[str] = None
    ) -> bool:
        """
        Send message via Telegram.

        Args:
            message: Message text
            parse_mode: "Markdown" or "HTML" (optional)

        Returns:
            True if sent successfully
        """
        if not self.enabled:
            return False

        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": message
        }

        if parse_mode:
            payload["parse_mode"] = parse_mode

        try:
            response = requests.post(url, json=payload, timeout=5)
            response.raise_for_status()
            self.logger.debug("Telegram message sent")
            return True

        except Exception as e:
            self.logger.warning(f"Failed to send Telegram message: {e}")
            return False

    def send_alert(self, title: str, message: str) -> bool:
        """
        Send formatted alert.

        Args:
            title: Alert title
            message: Alert message

        Returns:
            True if sent successfully
        """
        formatted = f"🚨 *{title}*\n\n{message}"
        return self.send_message(formatted, parse_mode="Markdown")

    def send_opportunity(
        self,
        ticker: str,
        yes_bid: float,
        no_bid: float,
        size: int,
        net_profit: float,
        margin: float
    ) -> bool:
        """
        Send arbitrage opportunity notification.

        Args:
            ticker: Market ticker
            yes_bid: YES bid price
            no_bid: NO bid price
            size: Optimal trade size
            net_profit: Net profit
            margin: Profit margin

        Returns:
            True if sent successfully
        """
        message = (
            f"💰 *Arbitrage Opportunity*\n\n"
            f"Market: `{ticker}`\n"
            f"YES: ${yes_bid:.3f} | NO: ${no_bid:.3f}\n"
            f"Total: ${yes_bid + no_bid:.3f}\n"
            f"Size: {size} contracts\n"
            f"Net Profit: ${net_profit:.2f} ({margin*100:.2f}%)"
        )
        return self.send_message(message, parse_mode="Markdown")

    def send_execution(
        self,
        ticker: str,
        success: bool,
        yes_filled: int,
        no_filled: int,
        error: Optional[str] = None
    ) -> bool:
        """
        Send execution result notification.

        Args:
            ticker: Market ticker
            success: Whether execution succeeded
            yes_filled: YES contracts filled
            no_filled: NO contracts filled
            error: Error message if failed

        Returns:
            True if sent successfully
        """
        if success:
            message = (
                f"✅ *Execution Complete*\n\n"
                f"Market: `{ticker}`\n"
                f"YES filled: {yes_filled}\n"
                f"NO filled: {no_filled}"
            )
        else:
            message = (
                f"❌ *Execution Failed*\n\n"
                f"Market: `{ticker}`\n"
                f"Error: {error or 'Unknown'}"
            )

        return self.send_message(message, parse_mode="Markdown")

    def send_circuit_breaker(self, pnl: float, threshold: float) -> bool:
        """
        Send circuit breaker notification.

        Args:
            pnl: Current PnL
            threshold: Circuit breaker threshold

        Returns:
            True if sent successfully
        """
        message = (
            f"🛑 *CIRCUIT BREAKER TRIGGERED*\n\n"
            f"Current PnL: ${pnl:.2f}\n"
            f"Threshold: -${threshold:.2f}\n\n"
            f"Trading paused!"
        )
        return self.send_message(message, parse_mode="Markdown")
