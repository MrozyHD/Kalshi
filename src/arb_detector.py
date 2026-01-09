"""
Arbitrage detection engine.
Analyzes orderbook data to identify risk-free arbitrage opportunities.
"""
import logging
from dataclasses import dataclass
from typing import Optional

from .config import KalshiConfig
from .fee_calculator import KalshiFeeCalculator
from .websocket_manager import OrderbookSnapshot

logger = logging.getLogger(__name__)


@dataclass
class ArbitrageOpportunity:
    """Represents a detected arbitrage opportunity."""

    ticker: str
    yes_bid_price: float  # Price to buy YES (0.0 to 1.0)
    no_bid_price: float  # Price to buy NO (0.0 to 1.0)
    yes_bid_volume: int  # Available contracts on YES side
    no_bid_volume: int  # Available contracts on NO side
    optimal_size: int  # Optimal number of contracts to trade
    gross_profit: float  # Profit before fees (dollars)
    total_fees: float  # Total fees for both sides (dollars)
    net_profit: float  # Net profit after fees (dollars)
    profit_margin: float  # Net profit / total cost (fraction)

    def __str__(self) -> str:
        return (
            f"ARB {self.ticker}: "
            f"YES@{self.yes_bid_price:.3f} + NO@{self.no_bid_price:.3f} = "
            f"{self.yes_bid_price + self.no_bid_price:.3f} | "
            f"Size={self.optimal_size} | "
            f"Net=${self.net_profit:.2f} ({self.profit_margin*100:.2f}%)"
        )


class ArbitrageDetector:
    """Detects arbitrage opportunities from orderbook data."""

    def __init__(self, config: KalshiConfig):
        self.config = config
        self.min_profit_threshold = config.min_profit_threshold
        self.max_contracts = config.max_contracts_per_trade

    def detect_opportunity(
        self,
        ticker: str,
        orderbook: OrderbookSnapshot
    ) -> Optional[ArbitrageOpportunity]:
        """
        Analyze orderbook for arbitrage opportunity.

        Args:
            ticker: Market ticker
            orderbook: Current orderbook snapshot

        Returns:
            ArbitrageOpportunity if found, else None
        """
        # Get best bids
        best_yes = orderbook.get_best_yes_bid()
        best_no = orderbook.get_best_no_bid()

        if not best_yes or not best_no:
            logger.debug(f"{ticker}: Missing bid data")
            return None

        # Extract price and volume
        yes_price = best_yes.get("price", 0)
        yes_volume = best_yes.get("volume", 0)
        no_price = best_no.get("price", 0)
        no_volume = best_no.get("volume", 0)

        # Validate data
        if yes_price <= 0 or no_price <= 0 or yes_volume <= 0 or no_volume <= 0:
            logger.debug(f"{ticker}: Invalid orderbook data")
            return None

        # Convert prices from cents to dollars if needed
        # (Kalshi API may return prices in cents, e.g., 42 for $0.42)
        if yes_price > 1.0:
            yes_price = yes_price / 100.0
        if no_price > 1.0:
            no_price = no_price / 100.0

        # Quick check: is there potential arbitrage?
        total_price = yes_price + no_price
        if total_price >= 1.0:
            logger.debug(f"{ticker}: No arbitrage (total={total_price:.3f})")
            return None

        # Find optimal trade size considering fees
        optimal_size = KalshiFeeCalculator.find_optimal_size(
            yes_bid=yes_price,
            no_bid=no_price,
            yes_volume=yes_volume,
            no_volume=no_volume,
            min_profit_threshold=self.min_profit_threshold,
            max_contracts=self.max_contracts
        )

        if optimal_size <= 0:
            logger.debug(
                f"{ticker}: No profitable size "
                f"(YES@{yes_price:.3f}, NO@{no_price:.3f})"
            )
            return None

        # Calculate profit metrics
        gross_profit, total_fees, net_profit = KalshiFeeCalculator.calculate_arb_profit(
            contracts=optimal_size,
            yes_bid=yes_price,
            no_bid=no_price,
            include_fees=True
        )

        # Calculate profit margin
        total_cost = optimal_size * (yes_price + no_price)
        profit_margin = net_profit / total_cost if total_cost > 0 else 0

        # Verify profit margin meets threshold
        if profit_margin < self.min_profit_threshold:
            logger.debug(
                f"{ticker}: Profit margin too low "
                f"({profit_margin*100:.2f}% < {self.min_profit_threshold*100:.2f}%)"
            )
            return None

        # Create opportunity
        opportunity = ArbitrageOpportunity(
            ticker=ticker,
            yes_bid_price=yes_price,
            no_bid_price=no_price,
            yes_bid_volume=yes_volume,
            no_bid_volume=no_volume,
            optimal_size=optimal_size,
            gross_profit=gross_profit,
            total_fees=total_fees,
            net_profit=net_profit,
            profit_margin=profit_margin
        )

        logger.info(f"OPPORTUNITY DETECTED: {opportunity}")
        return opportunity

    def validate_opportunity(self, opp: ArbitrageOpportunity) -> bool:
        """
        Validate an opportunity before execution.
        Double-check calculations and constraints.

        Args:
            opp: ArbitrageOpportunity to validate

        Returns:
            True if valid and should be executed
        """
        # Recalculate to verify
        gross, fees, net = KalshiFeeCalculator.calculate_arb_profit(
            contracts=opp.optimal_size,
            yes_bid=opp.yes_bid_price,
            no_bid=opp.no_bid_price,
            include_fees=True
        )

        # Check if numbers match
        if abs(net - opp.net_profit) > 0.01:  # Allow 1 cent tolerance
            logger.warning(f"Opportunity validation failed: profit mismatch")
            return False

        # Check profit threshold
        total_cost = opp.optimal_size * (opp.yes_bid_price + opp.no_bid_price)
        if total_cost <= 0:
            logger.warning(f"Opportunity validation failed: zero cost")
            return False

        margin = net / total_cost
        if margin < self.min_profit_threshold:
            logger.warning(f"Opportunity validation failed: margin too low")
            return False

        # Check size constraints
        if opp.optimal_size > self.max_contracts:
            logger.warning(f"Opportunity validation failed: size too large")
            return False

        if opp.optimal_size > min(opp.yes_bid_volume, opp.no_bid_volume):
            logger.warning(f"Opportunity validation failed: insufficient volume")
            return False

        logger.debug(f"Opportunity validated: {opp.ticker}")
        return True
