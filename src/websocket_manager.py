"""
WebSocket manager for real-time Kalshi orderbook updates.
Maintains live orderbook state and notifies subscribers of changes.
"""
import asyncio
import json
import logging
from typing import Dict, List, Callable, Optional, Any
import websockets
from websockets.client import WebSocketClientProtocol

from .config import KalshiConfig

logger = logging.getLogger(__name__)


class OrderbookSnapshot:
    """Represents a live orderbook for a market."""

    def __init__(self, ticker: str):
        self.ticker = ticker
        self.yes_bids: List[Dict[str, Any]] = []  # [{"price": 0.42, "volume": 100}, ...]
        self.no_bids: List[Dict[str, Any]] = []
        self.last_update: float = 0

    def apply_snapshot(self, data: Dict[str, Any]) -> None:
        """Apply full orderbook snapshot."""
        self.yes_bids = data.get("yes", {}).get("bids", [])
        self.no_bids = data.get("no", {}).get("bids", [])
        self.last_update = asyncio.get_event_loop().time()

    def apply_delta(self, data: Dict[str, Any]) -> None:
        """Apply incremental orderbook update."""
        # Delta format: {"yes": {"bids": [...]}, "no": {"bids": [...]}}
        # Bids are sorted by price descending
        if "yes" in data:
            yes_data = data["yes"]
            if "bids" in yes_data:
                self._update_bids(self.yes_bids, yes_data["bids"])

        if "no" in data:
            no_data = data["no"]
            if "bids" in no_data:
                self._update_bids(self.no_bids, no_data["bids"])

        self.last_update = asyncio.get_event_loop().time()

    def _update_bids(self, current_bids: List[Dict], new_bids: List[Dict]) -> None:
        """Update bid list with new data."""
        # Simple implementation: replace entire list
        # More sophisticated: merge by price level
        if new_bids:
            current_bids.clear()
            current_bids.extend(new_bids)

    def get_best_yes_bid(self) -> Optional[Dict[str, Any]]:
        """Get best (highest) YES bid."""
        if self.yes_bids:
            return self.yes_bids[0]  # Sorted descending
        return None

    def get_best_no_bid(self) -> Optional[Dict[str, Any]]:
        """Get best (highest) NO bid."""
        if self.no_bids:
            return self.no_bids[0]  # Sorted descending
        return None


class KalshiWebSocketManager:
    """Manages WebSocket connection and orderbook subscriptions."""

    def __init__(self, config: KalshiConfig, token: str):
        self.config = config
        self.ws_url = config.ws_url
        self.token = token
        self.websocket: Optional[WebSocketClientProtocol] = None
        self.running = False

        # Orderbook state
        self.orderbooks: Dict[str, OrderbookSnapshot] = {}

        # Subscriptions
        self.subscribed_tickers: set = set()
        self.update_callbacks: List[Callable[[str, OrderbookSnapshot], None]] = []

    async def connect(self) -> None:
        """Establish WebSocket connection to Kalshi."""
        try:
            # Connect with authentication header
            headers = {
                "Authorization": f"Bearer {self.token}"
            }

            logger.info(f"Connecting to WebSocket: {self.ws_url}")
            self.websocket = await websockets.connect(
                self.ws_url,
                extra_headers=headers,
                ping_interval=20,
                ping_timeout=10
            )
            logger.info("WebSocket connected successfully")

        except Exception as e:
            logger.error(f"WebSocket connection failed: {e}")
            raise

    async def disconnect(self) -> None:
        """Close WebSocket connection."""
        self.running = False
        if self.websocket:
            await self.websocket.close()
            logger.info("WebSocket disconnected")

    async def subscribe_orderbook(self, ticker: str) -> None:
        """
        Subscribe to orderbook updates for a market.

        Args:
            ticker: Market ticker to subscribe to
        """
        if not self.websocket:
            raise RuntimeError("WebSocket not connected")

        if ticker in self.subscribed_tickers:
            logger.debug(f"Already subscribed to {ticker}")
            return

        # Subscribe message format
        subscribe_msg = {
            "id": 1,
            "cmd": "subscribe",
            "params": {
                "channels": [f"orderbook_delta:{ticker}"]
            }
        }

        try:
            await self.websocket.send(json.dumps(subscribe_msg))
            self.subscribed_tickers.add(ticker)

            # Initialize orderbook snapshot
            if ticker not in self.orderbooks:
                self.orderbooks[ticker] = OrderbookSnapshot(ticker)

            logger.info(f"Subscribed to orderbook: {ticker}")

        except Exception as e:
            logger.error(f"Failed to subscribe to {ticker}: {e}")
            raise

    async def unsubscribe_orderbook(self, ticker: str) -> None:
        """Unsubscribe from orderbook updates."""
        if not self.websocket or ticker not in self.subscribed_tickers:
            return

        unsubscribe_msg = {
            "id": 2,
            "cmd": "unsubscribe",
            "params": {
                "channels": [f"orderbook_delta:{ticker}"]
            }
        }

        try:
            await self.websocket.send(json.dumps(unsubscribe_msg))
            self.subscribed_tickers.discard(ticker)
            logger.info(f"Unsubscribed from orderbook: {ticker}")

        except Exception as e:
            logger.warning(f"Failed to unsubscribe from {ticker}: {e}")

    def register_callback(self, callback: Callable[[str, OrderbookSnapshot], None]) -> None:
        """Register callback for orderbook updates."""
        self.update_callbacks.append(callback)

    async def _handle_message(self, message: Dict[str, Any]) -> None:
        """Process incoming WebSocket message."""
        msg_type = message.get("type")

        if msg_type == "orderbook_snapshot":
            # Full snapshot
            ticker = message.get("msg", {}).get("market_ticker")
            if ticker:
                if ticker not in self.orderbooks:
                    self.orderbooks[ticker] = OrderbookSnapshot(ticker)

                snapshot_data = message.get("msg", {})
                self.orderbooks[ticker].apply_snapshot(snapshot_data)

                logger.debug(f"Applied orderbook snapshot: {ticker}")

                # Notify callbacks
                await self._notify_callbacks(ticker)

        elif msg_type == "orderbook_delta":
            # Incremental update
            ticker = message.get("msg", {}).get("market_ticker")
            if ticker and ticker in self.orderbooks:
                delta_data = message.get("msg", {})
                self.orderbooks[ticker].apply_delta(delta_data)

                logger.debug(f"Applied orderbook delta: {ticker}")

                # Notify callbacks
                await self._notify_callbacks(ticker)

        elif msg_type == "subscribed":
            # Subscription confirmation
            channel = message.get("msg", {}).get("channel")
            logger.debug(f"Subscription confirmed: {channel}")

        elif msg_type == "error":
            # Error message
            error_msg = message.get("msg", {})
            logger.error(f"WebSocket error: {error_msg}")

        else:
            logger.debug(f"Unknown message type: {msg_type}")

    async def _notify_callbacks(self, ticker: str) -> None:
        """Notify all callbacks of orderbook update."""
        orderbook = self.orderbooks.get(ticker)
        if not orderbook:
            return

        for callback in self.update_callbacks:
            try:
                # Call callback (may be sync or async)
                result = callback(ticker, orderbook)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as e:
                logger.error(f"Callback error for {ticker}: {e}", exc_info=True)

    async def listen(self) -> None:
        """
        Listen for WebSocket messages.
        Runs until stopped or connection fails.
        """
        if not self.websocket:
            raise RuntimeError("WebSocket not connected")

        self.running = True
        logger.info("Starting WebSocket listener...")

        try:
            while self.running:
                try:
                    # Receive message with timeout
                    message_str = await asyncio.wait_for(
                        self.websocket.recv(),
                        timeout=30.0
                    )

                    message = json.loads(message_str)
                    await self._handle_message(message)

                except asyncio.TimeoutError:
                    # No message received - send ping to keep alive
                    if self.websocket:
                        try:
                            await self.websocket.ping()
                        except Exception as e:
                            logger.warning(f"Ping failed: {e}")
                            break

                except json.JSONDecodeError as e:
                    logger.warning(f"Invalid JSON received: {e}")

                except Exception as e:
                    logger.error(f"Error processing message: {e}", exc_info=True)

        except websockets.exceptions.ConnectionClosed:
            logger.warning("WebSocket connection closed")

        except Exception as e:
            logger.error(f"WebSocket listener error: {e}", exc_info=True)

        finally:
            self.running = False
            logger.info("WebSocket listener stopped")

    async def run_with_reconnect(
        self,
        max_reconnect_attempts: int = 5,
        reconnect_delay: float = 5.0
    ) -> None:
        """
        Run WebSocket with automatic reconnection.

        Args:
            max_reconnect_attempts: Maximum reconnection attempts
            reconnect_delay: Delay between reconnect attempts (seconds)
        """
        attempt = 0

        while attempt < max_reconnect_attempts:
            try:
                await self.connect()
                await self.listen()

                # If we get here, connection closed gracefully
                if not self.running:
                    logger.info("WebSocket stopped by user")
                    break

            except Exception as e:
                attempt += 1
                logger.error(
                    f"WebSocket error (attempt {attempt}/{max_reconnect_attempts}): {e}"
                )

                if attempt < max_reconnect_attempts:
                    logger.info(f"Reconnecting in {reconnect_delay} seconds...")
                    await asyncio.sleep(reconnect_delay)
                else:
                    logger.error("Max reconnection attempts reached")
                    raise

    def get_orderbook(self, ticker: str) -> Optional[OrderbookSnapshot]:
        """Get current orderbook snapshot for a ticker."""
        return self.orderbooks.get(ticker)
