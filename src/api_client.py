"""
Kalshi REST API client with authentication and token management.
"""
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import KalshiConfig

logger = logging.getLogger(__name__)


class KalshiAPIClient:
    """Client for Kalshi REST API with automatic token refresh."""

    def __init__(self, config: KalshiConfig):
        self.config = config
        self.base_url = config.base_url.rstrip("/")
        self.session = self._create_session()
        self.token: Optional[str] = None
        self.token_expiry: Optional[datetime] = None

    def _create_session(self) -> requests.Session:
        """Create requests session with retry logic."""
        session = requests.Session()

        # Configure retries for network errors
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "POST", "DELETE"]
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        return session

    def _ensure_authenticated(self) -> None:
        """Ensure we have a valid authentication token."""
        # Check if token exists and is not expired (with 5-minute buffer)
        if self.token and self.token_expiry:
            if datetime.utcnow() < self.token_expiry - timedelta(minutes=5):
                return  # Token still valid

        # Need to authenticate
        logger.info("Authenticating with Kalshi API...")
        self._login()

    def _login(self) -> None:
        """Authenticate with Kalshi API and obtain access token."""
        url = f"{self.base_url}/login"
        payload = {
            "email": self.config.email,
            "password": self.config.password
        }

        try:
            response = self.session.post(url, json=payload, timeout=10)
            response.raise_for_status()
            data = response.json()

            self.token = data.get("token")
            if not self.token:
                raise ValueError("No token in login response")

            # Kalshi tokens typically expire after 24 hours
            # Set expiry to 23 hours from now to be safe
            self.token_expiry = datetime.utcnow() + timedelta(hours=23)

            logger.info("Successfully authenticated with Kalshi API")

        except requests.exceptions.RequestException as e:
            logger.error(f"Authentication failed: {e}")
            raise

    def _get_headers(self) -> Dict[str, str]:
        """Get headers for authenticated requests."""
        self._ensure_authenticated()
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json"
        }

    def get_markets(
        self,
        status: str = "open",
        limit: int = 1000,
        cursor: Optional[str] = None,
        **filters
    ) -> Dict[str, Any]:
        """
        Fetch markets from Kalshi API.

        Args:
            status: Market status filter ("open", "closed", "settled")
            limit: Maximum number of markets to return
            cursor: Pagination cursor
            **filters: Additional filters (event_ticker, series_ticker, etc.)

        Returns:
            API response containing markets list and cursor
        """
        url = f"{self.base_url}/markets"
        params = {"status": status, "limit": limit}

        if cursor:
            params["cursor"] = cursor

        params.update(filters)

        try:
            response = self.session.get(
                url,
                headers=self._get_headers(),
                params=params,
                timeout=10
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch markets: {e}")
            raise

    def get_market(self, ticker: str) -> Dict[str, Any]:
        """
        Get details for a specific market.

        Args:
            ticker: Market ticker symbol

        Returns:
            Market details
        """
        url = f"{self.base_url}/markets/{ticker}"

        try:
            response = self.session.get(
                url,
                headers=self._get_headers(),
                timeout=10
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch market {ticker}: {e}")
            raise

    def get_orderbook(self, ticker: str, depth: int = 10) -> Dict[str, Any]:
        """
        Get orderbook for a specific market.

        Args:
            ticker: Market ticker symbol
            depth: Number of price levels to return

        Returns:
            Orderbook with yes and no bids/asks
        """
        url = f"{self.base_url}/markets/{ticker}/orderbook"
        params = {"depth": depth}

        try:
            response = self.session.get(
                url,
                headers=self._get_headers(),
                params=params,
                timeout=5  # Orderbook requests should be fast
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch orderbook for {ticker}: {e}")
            raise

    def create_order(
        self,
        ticker: str,
        side: str,  # "yes" or "no"
        action: str,  # "buy" or "sell"
        count: int,
        order_type: str = "limit",
        yes_price: Optional[int] = None,
        no_price: Optional[int] = None,
        expiration_ts: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Create an order on Kalshi.

        Args:
            ticker: Market ticker
            side: "yes" or "no"
            action: "buy" or "sell"
            count: Number of contracts
            order_type: "limit" or "market"
            yes_price: Limit price for YES in cents (1-99)
            no_price: Limit price for NO in cents (1-99)
            expiration_ts: Order expiration timestamp (optional)

        Returns:
            Order creation response
        """
        url = f"{self.base_url}/portfolio/orders"

        payload: Dict[str, Any] = {
            "ticker": ticker,
            "client_order_id": f"arb_{int(time.time() * 1000)}",
            "side": side.lower(),
            "action": action.lower(),
            "count": count,
            "type": order_type.lower()
        }

        if order_type.lower() == "limit":
            if side.lower() == "yes" and yes_price is not None:
                payload["yes_price"] = yes_price
            elif side.lower() == "no" and no_price is not None:
                payload["no_price"] = no_price
            else:
                raise ValueError("Limit orders require yes_price or no_price")

        if expiration_ts:
            payload["expiration_ts"] = expiration_ts

        try:
            response = self.session.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=self.config.order_timeout_seconds
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to create order: {e}")
            raise

    def cancel_order(self, order_id: str) -> Dict[str, Any]:
        """Cancel an order."""
        url = f"{self.base_url}/portfolio/orders/{order_id}"

        try:
            response = self.session.delete(
                url,
                headers=self._get_headers(),
                timeout=5
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to cancel order {order_id}: {e}")
            raise

    def get_fills(self, ticker: Optional[str] = None) -> Dict[str, Any]:
        """Get recent fills."""
        url = f"{self.base_url}/portfolio/fills"
        params = {}
        if ticker:
            params["ticker"] = ticker

        try:
            response = self.session.get(
                url,
                headers=self._get_headers(),
                params=params,
                timeout=5
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch fills: {e}")
            raise

    def get_positions(self) -> Dict[str, Any]:
        """Get current positions."""
        url = f"{self.base_url}/portfolio/positions"

        try:
            response = self.session.get(
                url,
                headers=self._get_headers(),
                timeout=5
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch positions: {e}")
            raise

    def get_balance(self) -> Dict[str, Any]:
        """Get account balance."""
        url = f"{self.base_url}/portfolio/balance"

        try:
            response = self.session.get(
                url,
                headers=self._get_headers(),
                timeout=5
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to fetch balance: {e}")
            raise
