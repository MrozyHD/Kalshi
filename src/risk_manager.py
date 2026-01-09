"""
Risk management module for arbitrage bot.
Tracks positions, exposure, and implements circuit breakers.
"""
import logging
from dataclasses import dataclass, field
from typing import Dict, List
from datetime import datetime

from .config import KalshiConfig
from .arb_detector import ArbitrageOpportunity
from .executor import ExecutionResult

logger = logging.getLogger(__name__)


@dataclass
class Position:
    """Represents a position in a market."""

    ticker: str
    yes_contracts: int = 0
    no_contracts: int = 0
    total_cost: float = 0.0
    total_fees: float = 0.0
    created_at: datetime = field(default_factory=datetime.utcnow)

    def net_contracts(self) -> int:
        """Net position (yes - no)."""
        return self.yes_contracts - self.no_contracts

    def is_hedged(self) -> bool:
        """Check if position is perfectly hedged (equal yes and no)."""
        return self.yes_contracts == self.no_contracts and self.yes_contracts > 0


@dataclass
class RiskMetrics:
    """Current risk metrics."""

    total_positions: int = 0
    total_exposure: int = 0  # Total contracts across all markets
    hedged_positions: int = 0
    unhedged_positions: int = 0
    total_pnl: float = 0.0
    total_fees_paid: float = 0.0
    circuit_breaker_triggered: bool = False


class RiskManager:
    """Manages risk and enforces trading limits."""

    def __init__(self, config: KalshiConfig):
        self.config = config
        self.positions: Dict[str, Position] = {}
        self.execution_history: List[ExecutionResult] = []
        self.total_pnl: float = 0.0
        self.total_fees_paid: float = 0.0
        self.circuit_breaker_active: bool = False

    def check_pre_trade_limits(
        self,
        opportunity: ArbitrageOpportunity
    ) -> tuple[bool, str]:
        """
        Check if trade is allowed under current risk limits.

        Args:
            opportunity: Proposed arbitrage trade

        Returns:
            (allowed, reason) tuple
        """
        # Check circuit breaker
        if self.circuit_breaker_active:
            return False, "Circuit breaker active"

        # Check per-market exposure limit
        current_position = self.positions.get(opportunity.ticker)
        if current_position:
            current_exposure = current_position.yes_contracts + current_position.no_contracts
            new_exposure = current_exposure + (opportunity.optimal_size * 2)

            if new_exposure > self.config.max_exposure_per_market:
                return False, f"Per-market exposure limit ({self.config.max_exposure_per_market})"

        # Check total exposure limit
        total_exposure = self.get_total_exposure()
        new_total_exposure = total_exposure + (opportunity.optimal_size * 2)

        if new_total_exposure > self.config.max_total_exposure:
            return False, f"Total exposure limit ({self.config.max_total_exposure})"

        # Check minimum profit
        if opportunity.net_profit <= 0:
            return False, "Non-positive profit"

        return True, "OK"

    def record_execution(
        self,
        opportunity: ArbitrageOpportunity,
        result: ExecutionResult
    ) -> None:
        """
        Record execution result and update positions.

        Args:
            opportunity: The arbitrage opportunity
            result: Execution result
        """
        # Add to history
        self.execution_history.append(result)

        # Update position if successful
        if result.success and result.is_complete():
            ticker = opportunity.ticker

            if ticker not in self.positions:
                self.positions[ticker] = Position(ticker=ticker)

            position = self.positions[ticker]
            position.yes_contracts += result.yes_filled
            position.no_contracts += result.no_filled
            position.total_cost += opportunity.optimal_size * (
                opportunity.yes_bid_price + opportunity.no_bid_price
            )
            position.total_fees += opportunity.total_fees

            # Update totals
            self.total_fees_paid += opportunity.total_fees
            self.total_pnl += opportunity.net_profit

            logger.info(
                f"Position updated: {ticker} - "
                f"YES={position.yes_contracts}, NO={position.no_contracts}, "
                f"Cost=${position.total_cost:.2f}, Fees=${position.total_fees:.2f}"
            )

            # Check for circuit breaker condition
            self._check_circuit_breaker()

        elif result.is_partial():
            # Handle partial fills
            logger.warning(f"Partial fill recorded: {result}")
            # TODO: Track unhedged risk from partial fills

    def _check_circuit_breaker(self) -> None:
        """Check if circuit breaker should be triggered."""
        # Trigger if accumulated losses exceed threshold
        if self.total_pnl < -self.config.circuit_breaker_loss:
            logger.error(
                f"CIRCUIT BREAKER TRIGGERED: "
                f"Total PnL (${self.total_pnl:.2f}) below threshold "
                f"(-${self.config.circuit_breaker_loss:.2f})"
            )
            self.circuit_breaker_active = True

    def reset_circuit_breaker(self) -> None:
        """Manually reset circuit breaker."""
        logger.warning("Circuit breaker manually reset")
        self.circuit_breaker_active = False

    def get_total_exposure(self) -> int:
        """Get total contracts across all positions."""
        return sum(
            pos.yes_contracts + pos.no_contracts
            for pos in self.positions.values()
        )

    def get_risk_metrics(self) -> RiskMetrics:
        """Get current risk metrics."""
        hedged = sum(1 for pos in self.positions.values() if pos.is_hedged())
        unhedged = len(self.positions) - hedged

        return RiskMetrics(
            total_positions=len(self.positions),
            total_exposure=self.get_total_exposure(),
            hedged_positions=hedged,
            unhedged_positions=unhedged,
            total_pnl=self.total_pnl,
            total_fees_paid=self.total_fees_paid,
            circuit_breaker_triggered=self.circuit_breaker_active
        )

    def get_unhedged_positions(self) -> List[Position]:
        """Get positions that are not perfectly hedged."""
        return [
            pos for pos in self.positions.values()
            if not pos.is_hedged()
        ]

    def log_status(self) -> None:
        """Log current risk status."""
        metrics = self.get_risk_metrics()

        logger.info("=== RISK STATUS ===")
        logger.info(f"Total Positions: {metrics.total_positions}")
        logger.info(f"Total Exposure: {metrics.total_exposure} contracts")
        logger.info(f"Hedged Positions: {metrics.hedged_positions}")
        logger.info(f"Unhedged Positions: {metrics.unhedged_positions}")
        logger.info(f"Total PnL: ${metrics.total_pnl:.2f}")
        logger.info(f"Total Fees Paid: ${metrics.total_fees_paid:.2f}")
        logger.info(f"Circuit Breaker: {'ACTIVE' if metrics.circuit_breaker_triggered else 'OK'}")
        logger.info("==================")

        if metrics.unhedged_positions > 0:
            logger.warning("UNHEDGED POSITIONS DETECTED:")
            for pos in self.get_unhedged_positions():
                logger.warning(
                    f"  {pos.ticker}: YES={pos.yes_contracts}, NO={pos.no_contracts}, "
                    f"Net={pos.net_contracts()}"
                )
