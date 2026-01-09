"""
Fee calculator for Kalshi trades.
Implements Kalshi's fee structure: ~7% of contracts * price * (1 - price), rounded up to cent.
"""
import math
from typing import Tuple


class KalshiFeeCalculator:
    """Calculate trading fees for Kalshi binary markets."""

    # Kalshi fee rate (approximately 7%)
    FEE_RATE = 0.07

    @staticmethod
    def calculate_single_side_fee(contracts: int, price: float) -> float:
        """
        Calculate fee for one side of a trade (YES or NO).

        Args:
            contracts: Number of contracts
            price: Price per contract (0.0 to 1.0)

        Returns:
            Fee in dollars, rounded up to nearest cent

        Formula: ceil(FEE_RATE * contracts * price * (1 - price) * 100) / 100
        """
        if contracts <= 0:
            return 0.0

        if not (0.0 <= price <= 1.0):
            raise ValueError(f"Price must be between 0 and 1, got {price}")

        # Calculate raw fee
        raw_fee = KalshiFeeCalculator.FEE_RATE * contracts * price * (1 - price)

        # Round up to nearest cent
        fee_cents = math.ceil(raw_fee * 100)
        fee_dollars = fee_cents / 100.0

        return fee_dollars

    @staticmethod
    def calculate_arb_fees(contracts: int, yes_price: float, no_price: float) -> Tuple[float, float, float]:
        """
        Calculate total fees for an arbitrage trade (buying both YES and NO).

        Args:
            contracts: Number of contracts to buy on each side
            yes_price: Price for YES side (0.0 to 1.0)
            no_price: Price for NO side (0.0 to 1.0)

        Returns:
            Tuple of (yes_fee, no_fee, total_fee) in dollars
        """
        yes_fee = KalshiFeeCalculator.calculate_single_side_fee(contracts, yes_price)
        no_fee = KalshiFeeCalculator.calculate_single_side_fee(contracts, no_price)
        total_fee = yes_fee + no_fee

        return yes_fee, no_fee, total_fee

    @staticmethod
    def calculate_arb_profit(
        contracts: int,
        yes_bid: float,
        no_bid: float,
        include_fees: bool = True
    ) -> Tuple[float, float, float]:
        """
        Calculate profit from an arbitrage opportunity.

        Args:
            contracts: Number of contracts to buy on each side
            yes_bid: Best bid price for YES (price to buy YES)
            no_bid: Best bid price for NO (price to buy NO)
            include_fees: Whether to subtract fees from profit

        Returns:
            Tuple of (gross_profit, fees, net_profit) in dollars

        Arbitrage mechanics:
        - Buy YES at yes_bid, buy NO at no_bid
        - Cost = contracts * (yes_bid + no_bid)
        - At resolution, one side wins → payout = contracts * 1.00
        - Gross profit = payout - cost
        - Net profit = gross_profit - fees
        """
        # Cost to enter both positions
        total_cost = contracts * (yes_bid + no_bid)

        # Payout at resolution (one side always wins, pays $1 per contract)
        payout = contracts * 1.0

        # Gross profit (before fees)
        gross_profit = payout - total_cost

        if include_fees:
            # Calculate fees for both sides
            _, _, total_fee = KalshiFeeCalculator.calculate_arb_fees(contracts, yes_bid, no_bid)
            net_profit = gross_profit - total_fee
            return gross_profit, total_fee, net_profit
        else:
            return gross_profit, 0.0, gross_profit

    @staticmethod
    def find_optimal_size(
        yes_bid: float,
        no_bid: float,
        yes_volume: int,
        no_volume: int,
        min_profit_threshold: float,
        max_contracts: int
    ) -> int:
        """
        Find optimal trade size given volume constraints and profit threshold.

        Args:
            yes_bid: Best bid price for YES
            no_bid: Best bid price for NO
            yes_volume: Available volume at yes_bid
            no_volume: Available volume at no_bid
            min_profit_threshold: Minimum required net profit (fraction, e.g., 0.02 for 2%)
            max_contracts: Maximum contracts allowed per trade

        Returns:
            Optimal number of contracts (0 if no profitable size exists)
        """
        # Volume constraint: can't trade more than available on either side
        max_size = min(yes_volume, no_volume, max_contracts)

        if max_size <= 0:
            return 0

        # Binary search for largest profitable size
        # (In practice, profit margin usually stays constant or improves with size
        # due to rounding of fees, but we check to be safe)
        for size in range(max_size, 0, -1):
            gross, fees, net = KalshiFeeCalculator.calculate_arb_profit(size, yes_bid, no_bid)

            # Check if net profit margin meets threshold
            cost = size * (yes_bid + no_bid)
            if cost > 0:
                profit_margin = net / cost
                if profit_margin >= min_profit_threshold:
                    return size

        return 0
