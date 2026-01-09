"""
Market scanner for identifying short-term arbitrage opportunities.
Filters markets by resolution time and other criteria.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional

from .api_client import KalshiAPIClient
from .config import KalshiConfig

logger = logging.getLogger(__name__)


class MarketScanner:
    """Scans Kalshi markets for short-term arbitrage candidates."""

    # Categories likely to have short-term markets
    SHORT_TERM_CATEGORIES = [
        "sports",  # Live sports (quarters, halves, drives)
        "weather",  # Hourly weather updates
        "news",  # Breaking news
        "politics",  # Fast-resolving political events
    ]

    # Keywords indicating short-term markets
    SHORT_TERM_KEYWORDS = [
        "quarter",
        "half",
        "inning",
        "period",
        "hour",
        "minute",
        "live",
        "next",
        "current",
        "today",
    ]

    def __init__(self, config: KalshiConfig, api_client: KalshiAPIClient):
        self.config = config
        self.api = api_client
        self.max_lock_hours = config.max_lock_hours

    def _parse_time(self, time_str: Optional[str]) -> Optional[datetime]:
        """Parse ISO format timestamp to datetime."""
        if not time_str:
            return None

        try:
            # Handle various ISO formats
            if time_str.endswith('Z'):
                time_str = time_str[:-1] + '+00:00'

            dt = datetime.fromisoformat(time_str)

            # Ensure timezone aware
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)

            return dt

        except (ValueError, AttributeError) as e:
            logger.warning(f"Failed to parse time '{time_str}': {e}")
            return None

    def _is_short_term(self, market: Dict[str, Any]) -> bool:
        """
        Check if a market resolves within max_lock_hours.

        Args:
            market: Market data from API

        Returns:
            True if market is short-term
        """
        now = datetime.now(timezone.utc)
        max_resolution_time = now + timedelta(hours=self.max_lock_hours)

        # Check close_time first (when market stops trading)
        close_time_str = market.get("close_time")
        if close_time_str:
            close_time = self._parse_time(close_time_str)
            if close_time and close_time <= max_resolution_time:
                return True

        # Check expected_expiration_time or expiration_time
        expiration_str = market.get("expected_expiration_time") or market.get("expiration_time")
        if expiration_str:
            expiration = self._parse_time(expiration_str)
            if expiration and expiration <= max_resolution_time:
                return True

        # Check if title/subtitle contains short-term keywords
        title = market.get("title", "").lower()
        subtitle = market.get("subtitle", "").lower()
        combined_text = f"{title} {subtitle}"

        for keyword in self.SHORT_TERM_KEYWORDS:
            if keyword in combined_text:
                # Keyword found - likely short-term, but verify time if available
                if close_time_str or expiration_str:
                    # Already checked times above
                    pass
                else:
                    # No time data but has short-term keyword
                    logger.debug(f"Market {market.get('ticker')} has short-term keyword '{keyword}'")
                    return True

        return False

    def _is_tradeable(self, market: Dict[str, Any]) -> bool:
        """
        Check if market is currently tradeable.

        Args:
            market: Market data from API

        Returns:
            True if market can be traded
        """
        # Must be open status
        if market.get("status") != "open":
            return False

        # Must not be paused
        if market.get("is_paused", False):
            return False

        # Check if close time has passed
        close_time_str = market.get("close_time")
        if close_time_str:
            close_time = self._parse_time(close_time_str)
            if close_time and close_time < datetime.now(timezone.utc):
                return False

        return True

    def scan_markets(self, limit: int = 1000) -> List[Dict[str, Any]]:
        """
        Scan for short-term, tradeable markets.

        Args:
            limit: Maximum markets to fetch per request

        Returns:
            List of candidate markets
        """
        logger.info(f"Scanning markets (max_lock_hours={self.max_lock_hours})...")

        candidates = []
        cursor = None
        total_scanned = 0
        page = 0

        try:
            while True:
                page += 1
                logger.debug(f"Fetching markets page {page}...")

                response = self.api.get_markets(
                    status="open",
                    limit=limit,
                    cursor=cursor
                )

                markets = response.get("markets", [])
                if not markets:
                    break

                total_scanned += len(markets)

                # Filter for short-term and tradeable markets
                for market in markets:
                    ticker = market.get("ticker", "UNKNOWN")

                    # Check if tradeable
                    if not self._is_tradeable(market):
                        logger.debug(f"Market {ticker} not tradeable")
                        continue

                    # Check if short-term
                    if self._is_short_term(market):
                        logger.info(f"Found short-term candidate: {ticker} - {market.get('title')}")
                        candidates.append(market)

                # Check for pagination
                cursor = response.get("cursor")
                if not cursor:
                    break  # No more pages

                # Safety limit to avoid infinite loops
                if page >= 10:
                    logger.warning("Reached pagination limit (10 pages)")
                    break

            logger.info(
                f"Scan complete: {len(candidates)} candidates found "
                f"from {total_scanned} markets"
            )

            return candidates

        except Exception as e:
            logger.error(f"Market scan failed: {e}", exc_info=True)
            return candidates  # Return partial results

    def get_market_tickers(self, markets: List[Dict[str, Any]]) -> List[str]:
        """Extract tickers from market list."""
        return [m.get("ticker") for m in markets if m.get("ticker")]

    def refresh_market_data(self, ticker: str) -> Optional[Dict[str, Any]]:
        """
        Refresh data for a specific market.

        Args:
            ticker: Market ticker

        Returns:
            Updated market data or None if failed
        """
        try:
            response = self.api.get_market(ticker)
            market = response.get("market")

            if market and self._is_tradeable(market):
                return market
            else:
                logger.debug(f"Market {ticker} no longer tradeable")
                return None

        except Exception as e:
            logger.warning(f"Failed to refresh market {ticker}: {e}")
            return None
