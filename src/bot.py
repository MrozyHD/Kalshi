"""
Main orchestrator for Kalshi Arbitrage Bot.
Coordinates market scanning, opportunity detection, and execution.
"""
import asyncio
import logging
import signal
from typing import Optional

from .config import KalshiConfig
from .api_client import KalshiAPIClient
from .market_scanner import MarketScanner
from .websocket_manager import KalshiWebSocketManager, OrderbookSnapshot
from .arb_detector import ArbitrageDetector, ArbitrageOpportunity
from .executor import ArbitrageExecutor
from .risk_manager import RiskManager
from .alerts import setup_logging, TelegramNotifier

logger = logging.getLogger(__name__)


class KalshiArbitrageBot:
    """Main arbitrage bot orchestrator."""

    def __init__(self, config: KalshiConfig):
        self.config = config
        self.running = False

        # Components (initialized in setup)
        self.api_client: Optional[KalshiAPIClient] = None
        self.market_scanner: Optional[MarketScanner] = None
        self.ws_manager: Optional[KalshiWebSocketManager] = None
        self.arb_detector: Optional[ArbitrageDetector] = None
        self.executor: Optional[ArbitrageExecutor] = None
        self.risk_manager: Optional[RiskManager] = None
        self.notifier: Optional[TelegramNotifier] = None

        # State
        self.monitored_tickers = set()

    async def setup(self) -> None:
        """Initialize all components."""
        logger.info("Setting up Kalshi Arbitrage Bot...")

        # Setup logging
        setup_logging(self.config)

        # Validate configuration
        self.config.validate()

        # Initialize API client
        self.api_client = KalshiAPIClient(self.config)
        logger.info("API client initialized")

        # Initialize components
        self.market_scanner = MarketScanner(self.config, self.api_client)
        self.arb_detector = ArbitrageDetector(self.config)
        self.executor = ArbitrageExecutor(self.config, self.api_client)
        self.risk_manager = RiskManager(self.config)
        self.notifier = TelegramNotifier(self.config)

        # Initialize WebSocket with token from API client
        self.api_client._ensure_authenticated()
        self.ws_manager = KalshiWebSocketManager(self.config, self.api_client.token)

        # Register orderbook update callback
        self.ws_manager.register_callback(self._on_orderbook_update)

        logger.info("Setup complete")

        # Log configuration
        logger.info(f"Dry Run Mode: {self.config.dry_run}")
        logger.info(f"Min Profit Threshold: {self.config.min_profit_threshold*100:.2f}%")
        logger.info(f"Max Contracts Per Trade: {self.config.max_contracts_per_trade}")
        logger.info(f"Max Lock Hours: {self.config.max_lock_hours}")

    async def start(self) -> None:
        """Start the arbitrage bot."""
        logger.info("=" * 60)
        logger.info("KALSHI ARBITRAGE BOT STARTING")
        logger.info("=" * 60)

        if self.config.dry_run:
            logger.warning("⚠️  DRY RUN MODE - No real trades will be executed")

        self.running = True

        # Setup signal handlers for graceful shutdown
        loop = asyncio.get_event_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(self.stop()))

        try:
            # Start WebSocket connection
            logger.info("Connecting to WebSocket...")
            ws_task = asyncio.create_task(
                self.ws_manager.run_with_reconnect(
                    max_reconnect_attempts=999999,  # Effectively unlimited
                    reconnect_delay=5.0
                )
            )

            # Wait for WebSocket to connect
            await asyncio.sleep(2)

            # Main loop
            while self.running:
                try:
                    # Scan for short-term markets
                    logger.info("Scanning for short-term markets...")
                    markets = self.market_scanner.scan_markets()

                    if not markets:
                        logger.info("No short-term markets found. Waiting 60s...")
                        await asyncio.sleep(60)
                        continue

                    # Get tickers
                    tickers = self.market_scanner.get_market_tickers(markets)
                    logger.info(f"Found {len(tickers)} short-term markets")

                    # Subscribe to new tickers
                    new_tickers = set(tickers) - self.monitored_tickers
                    if new_tickers:
                        logger.info(f"Subscribing to {len(new_tickers)} new markets...")
                        for ticker in new_tickers:
                            try:
                                await self.ws_manager.subscribe_orderbook(ticker)
                                self.monitored_tickers.add(ticker)
                            except Exception as e:
                                logger.error(f"Failed to subscribe to {ticker}: {e}")

                    # Unsubscribe from stale tickers
                    stale_tickers = self.monitored_tickers - set(tickers)
                    if stale_tickers:
                        logger.info(f"Unsubscribing from {len(stale_tickers)} stale markets...")
                        for ticker in stale_tickers:
                            try:
                                await self.ws_manager.unsubscribe_orderbook(ticker)
                                self.monitored_tickers.discard(ticker)
                            except Exception as e:
                                logger.warning(f"Failed to unsubscribe from {ticker}: {e}")

                    # Log risk status periodically
                    self.risk_manager.log_status()

                    # Wait before next scan
                    await asyncio.sleep(300)  # Rescan every 5 minutes

                except Exception as e:
                    logger.error(f"Error in main loop: {e}", exc_info=True)
                    await asyncio.sleep(10)

        except Exception as e:
            logger.error(f"Fatal error: {e}", exc_info=True)

        finally:
            # Cleanup
            await self.ws_manager.disconnect()
            if ws_task and not ws_task.done():
                ws_task.cancel()

            logger.info("Bot stopped")

    async def stop(self) -> None:
        """Stop the bot gracefully."""
        logger.info("Stopping bot...")
        self.running = False

    async def _on_orderbook_update(
        self,
        ticker: str,
        orderbook: OrderbookSnapshot
    ) -> None:
        """
        Callback for orderbook updates.
        Checks for arbitrage opportunities and executes if found.

        Args:
            ticker: Market ticker
            orderbook: Updated orderbook snapshot
        """
        try:
            # Detect arbitrage opportunity
            opportunity = self.arb_detector.detect_opportunity(ticker, orderbook)

            if not opportunity:
                return  # No opportunity

            # Validate opportunity
            if not self.arb_detector.validate_opportunity(opportunity):
                logger.warning(f"Opportunity validation failed: {ticker}")
                return

            # Check risk limits
            allowed, reason = self.risk_manager.check_pre_trade_limits(opportunity)
            if not allowed:
                logger.warning(f"Trade blocked by risk manager: {reason}")
                return

            # Send notification
            self.notifier.send_opportunity(
                ticker=opportunity.ticker,
                yes_bid=opportunity.yes_bid_price,
                no_bid=opportunity.no_bid_price,
                size=opportunity.optimal_size,
                net_profit=opportunity.net_profit,
                margin=opportunity.profit_margin
            )

            # Execute arbitrage
            logger.info(f"Executing arbitrage: {opportunity}")
            result = await self.executor.execute_arbitrage(opportunity)

            # Record execution
            self.risk_manager.record_execution(opportunity, result)

            # Send execution notification
            self.notifier.send_execution(
                ticker=result.ticker,
                success=result.success,
                yes_filled=result.yes_filled,
                no_filled=result.no_filled,
                error=result.error_message
            )

            # Log result
            if result.success:
                logger.info(
                    f"✅ Arbitrage executed: {ticker} | "
                    f"Net profit: ${opportunity.net_profit:.2f} | "
                    f"Time: {result.execution_time_ms:.0f}ms"
                )
            else:
                logger.error(
                    f"❌ Execution failed: {ticker} | "
                    f"Error: {result.error_message}"
                )

        except Exception as e:
            logger.error(f"Error processing orderbook update for {ticker}: {e}", exc_info=True)


async def main():
    """Main entry point."""
    # Load configuration
    config = KalshiConfig.from_env()

    # Create and start bot
    bot = KalshiArbitrageBot(config)
    await bot.setup()
    await bot.start()


if __name__ == "__main__":
    # Run bot
    asyncio.run(main())
