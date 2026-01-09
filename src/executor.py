"""
Order execution module for Kalshi arbitrage trades.
Handles concurrent order placement with retry logic and fill monitoring.
"""
import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Optional, Tuple
from enum import Enum

from .api_client import KalshiAPIClient
from .config import KalshiConfig
from .arb_detector import ArbitrageOpportunity

logger = logging.getLogger(__name__)


class OrderStatus(Enum):
    """Order execution status."""
    PENDING = "pending"
    PLACED = "placed"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class ExecutionResult:
    """Result of an arbitrage execution attempt."""

    success: bool
    ticker: str
    yes_order_id: Optional[str] = None
    no_order_id: Optional[str] = None
    yes_filled: int = 0
    no_filled: int = 0
    yes_status: OrderStatus = OrderStatus.PENDING
    no_status: OrderStatus = OrderStatus.PENDING
    error_message: Optional[str] = None
    execution_time_ms: float = 0

    def is_complete(self) -> bool:
        """Check if both orders are fully filled."""
        return (
            self.yes_status == OrderStatus.FILLED and
            self.no_status == OrderStatus.FILLED
        )

    def is_partial(self) -> bool:
        """Check if execution is partially complete."""
        filled_statuses = {OrderStatus.FILLED, OrderStatus.PARTIALLY_FILLED}
        return (
            self.yes_status in filled_statuses or
            self.no_status in filled_statuses
        )


class ArbitrageExecutor:
    """Executes arbitrage trades on Kalshi."""

    def __init__(self, config: KalshiConfig, api_client: KalshiAPIClient):
        self.config = config
        self.api = api_client
        self.dry_run = config.dry_run

    async def execute_arbitrage(
        self,
        opportunity: ArbitrageOpportunity
    ) -> ExecutionResult:
        """
        Execute an arbitrage trade by buying both YES and NO.

        Args:
            opportunity: Detected arbitrage opportunity

        Returns:
            ExecutionResult with order details and status
        """
        if self.dry_run:
            logger.info(f"[DRY RUN] Would execute: {opportunity}")
            return self._create_dry_run_result(opportunity)

        start_time = time.time()
        result = ExecutionResult(
            success=False,
            ticker=opportunity.ticker
        )

        try:
            # Place both orders concurrently for speed
            logger.info(f"Executing arbitrage: {opportunity}")

            yes_task = asyncio.create_task(
                self._place_order_with_retry(
                    ticker=opportunity.ticker,
                    side="yes",
                    price=opportunity.yes_bid_price,
                    size=opportunity.optimal_size
                )
            )

            no_task = asyncio.create_task(
                self._place_order_with_retry(
                    ticker=opportunity.ticker,
                    side="no",
                    price=opportunity.no_bid_price,
                    size=opportunity.optimal_size
                )
            )

            # Wait for both orders
            yes_response, no_response = await asyncio.gather(
                yes_task,
                no_task,
                return_exceptions=True
            )

            # Process YES order response
            if isinstance(yes_response, Exception):
                logger.error(f"YES order failed: {yes_response}")
                result.yes_status = OrderStatus.FAILED
                result.error_message = f"YES: {str(yes_response)}"
            else:
                result.yes_order_id = yes_response.get("order", {}).get("order_id")
                result.yes_status = OrderStatus.PLACED
                logger.info(f"YES order placed: {result.yes_order_id}")

            # Process NO order response
            if isinstance(no_response, Exception):
                logger.error(f"NO order failed: {no_response}")
                result.no_status = OrderStatus.FAILED
                if result.error_message:
                    result.error_message += f" | NO: {str(no_response)}"
                else:
                    result.error_message = f"NO: {str(no_response)}"
            else:
                result.no_order_id = no_response.get("order", {}).get("order_id")
                result.no_status = OrderStatus.PLACED
                logger.info(f"NO order placed: {result.no_order_id}")

            # Check if at least one order succeeded
            if result.yes_status == OrderStatus.PLACED or result.no_status == OrderStatus.PLACED:
                # Monitor fills
                await self._monitor_fills(result, timeout=self.config.order_timeout_seconds)

                if result.is_complete():
                    result.success = True
                    logger.info(f"Arbitrage executed successfully: {opportunity.ticker}")
                else:
                    logger.warning(f"Partial execution: {result}")
                    # TODO: Handle partial fills (cancel unfilled, track risk)

        except Exception as e:
            logger.error(f"Execution error: {e}", exc_info=True)
            result.error_message = str(e)
            result.success = False

        finally:
            result.execution_time_ms = (time.time() - start_time) * 1000

        return result

    async def _place_order_with_retry(
        self,
        ticker: str,
        side: str,
        price: float,
        size: int
    ) -> dict:
        """
        Place order with retry logic.

        Args:
            ticker: Market ticker
            side: "yes" or "no"
            price: Limit price (0.0 to 1.0)
            size: Number of contracts

        Returns:
            API response

        Raises:
            Exception if all retries fail
        """
        # Convert price to cents for API
        price_cents = int(price * 100)

        # Ensure price is within valid range (1-99)
        price_cents = max(1, min(99, price_cents))

        for attempt in range(1, self.config.max_retries + 1):
            try:
                logger.debug(
                    f"Placing {side.upper()} order: {size} @ ${price:.3f} "
                    f"(attempt {attempt}/{self.config.max_retries})"
                )

                # Place limit order
                response = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self.api.create_order(
                        ticker=ticker,
                        side=side,
                        action="buy",
                        count=size,
                        order_type="limit",
                        yes_price=price_cents if side == "yes" else None,
                        no_price=price_cents if side == "no" else None
                    )
                )

                logger.debug(f"{side.upper()} order response: {response}")
                return response

            except Exception as e:
                logger.warning(
                    f"{side.upper()} order attempt {attempt} failed: {e}"
                )

                if attempt < self.config.max_retries:
                    delay = self.config.retry_delay_seconds * attempt
                    await asyncio.sleep(delay)
                else:
                    raise  # Last attempt failed

        raise RuntimeError(f"Failed to place {side} order after {self.config.max_retries} attempts")

    async def _monitor_fills(
        self,
        result: ExecutionResult,
        timeout: int = 10
    ) -> None:
        """
        Monitor order fills.

        Args:
            result: ExecutionResult to update
            timeout: Maximum time to wait (seconds)
        """
        start_time = time.time()

        while time.time() - start_time < timeout:
            try:
                # Fetch recent fills for this ticker
                fills_response = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: self.api.get_fills(ticker=result.ticker)
                )

                fills = fills_response.get("fills", [])

                # Check YES order
                if result.yes_order_id:
                    yes_filled = sum(
                        f.get("count", 0)
                        for f in fills
                        if f.get("order_id") == result.yes_order_id
                    )
                    result.yes_filled = yes_filled

                    if yes_filled > 0:
                        result.yes_status = OrderStatus.FILLED
                        logger.debug(f"YES order filled: {yes_filled} contracts")

                # Check NO order
                if result.no_order_id:
                    no_filled = sum(
                        f.get("count", 0)
                        for f in fills
                        if f.get("order_id") == result.no_order_id
                    )
                    result.no_filled = no_filled

                    if no_filled > 0:
                        result.no_status = OrderStatus.FILLED
                        logger.debug(f"NO order filled: {no_filled} contracts")

                # If both filled, done
                if result.is_complete():
                    logger.info("Both orders filled")
                    return

                # Wait before checking again
                await asyncio.sleep(0.5)

            except Exception as e:
                logger.warning(f"Error monitoring fills: {e}")
                await asyncio.sleep(1)

        # Timeout reached
        logger.warning(f"Fill monitoring timeout for {result.ticker}")

    def _create_dry_run_result(self, opportunity: ArbitrageOpportunity) -> ExecutionResult:
        """Create a simulated result for dry-run mode."""
        return ExecutionResult(
            success=True,
            ticker=opportunity.ticker,
            yes_order_id=f"dry_run_yes_{int(time.time())}",
            no_order_id=f"dry_run_no_{int(time.time())}",
            yes_filled=opportunity.optimal_size,
            no_filled=opportunity.optimal_size,
            yes_status=OrderStatus.FILLED,
            no_status=OrderStatus.FILLED,
            execution_time_ms=0
        )

    async def cancel_order(self, order_id: str) -> bool:
        """
        Cancel an order.

        Args:
            order_id: Order ID to cancel

        Returns:
            True if cancelled successfully
        """
        try:
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.api.cancel_order(order_id)
            )
            logger.info(f"Cancelled order: {order_id}")
            return True

        except Exception as e:
            logger.error(f"Failed to cancel order {order_id}: {e}")
            return False
