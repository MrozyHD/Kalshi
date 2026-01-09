"""
Unit tests for arbitrage detector.
"""
import unittest
from unittest.mock import Mock

from src.config import KalshiConfig
from src.arb_detector import ArbitrageDetector
from src.websocket_manager import OrderbookSnapshot


class TestArbitrageDetector(unittest.TestCase):
    """Test cases for arbitrage detection."""

    def setUp(self):
        """Set up test fixtures."""
        # Create minimal config
        self.config = KalshiConfig(
            email="test@example.com",
            password="test123",
            min_profit_threshold=0.02,  # 2% minimum
            max_contracts_per_trade=100
        )
        self.detector = ArbitrageDetector(self.config)

    def test_detect_opportunity_basic(self):
        """Test basic arbitrage detection."""
        # Create orderbook with arbitrage (10% gross margin)
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.35, "volume": 200}]
        orderbook.no_bids = [{"price": 0.55, "volume": 150}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)

        # Should detect opportunity
        self.assertIsNotNone(opp)
        self.assertEqual(opp.ticker, "TEST-MARKET")
        self.assertAlmostEqual(opp.yes_bid_price, 0.35, places=2)
        self.assertAlmostEqual(opp.no_bid_price, 0.55, places=2)
        self.assertGreater(opp.optimal_size, 0)
        self.assertGreater(opp.net_profit, 0)

    def test_detect_opportunity_no_arb(self):
        """Test when no arbitrage exists."""
        # Prices sum to >= 1.0
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.55, "volume": 100}]
        orderbook.no_bids = [{"price": 0.50, "volume": 100}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)

        # Should not detect opportunity
        self.assertIsNone(opp)

    def test_detect_opportunity_insufficient_profit(self):
        """Test when profit margin below threshold."""
        # Very thin margin after fees
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.495, "volume": 100}]
        orderbook.no_bids = [{"price": 0.504, "volume": 100}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)

        # Should not meet profit threshold (2%)
        self.assertIsNone(opp)

    def test_detect_opportunity_missing_bids(self):
        """Test when orderbook has missing data."""
        # Empty YES bids
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = []
        orderbook.no_bids = [{"price": 0.50, "volume": 100}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)
        self.assertIsNone(opp)

        # Empty NO bids
        orderbook.yes_bids = [{"price": 0.50, "volume": 100}]
        orderbook.no_bids = []

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)
        self.assertIsNone(opp)

    def test_detect_opportunity_zero_volume(self):
        """Test when volume is zero."""
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.40, "volume": 0}]
        orderbook.no_bids = [{"price": 0.55, "volume": 100}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)
        self.assertIsNone(opp)

    def test_detect_opportunity_price_in_cents(self):
        """Test handling of prices in cents (e.g., 35 instead of 0.35)."""
        # Some APIs return prices in cents
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 35, "volume": 200}]  # 35 cents
        orderbook.no_bids = [{"price": 55, "volume": 150}]  # 55 cents

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)

        # Should convert and detect
        self.assertIsNotNone(opp)
        self.assertAlmostEqual(opp.yes_bid_price, 0.35, places=2)
        self.assertAlmostEqual(opp.no_bid_price, 0.55, places=2)

    def test_validate_opportunity_success(self):
        """Test validation of valid opportunity."""
        # Create real opportunity
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.35, "volume": 200}]
        orderbook.no_bids = [{"price": 0.55, "volume": 200}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)
        self.assertIsNotNone(opp)

        # Should validate successfully
        valid = self.detector.validate_opportunity(opp)
        self.assertTrue(valid)

    def test_validate_opportunity_size_too_large(self):
        """Test validation fails when size exceeds limit."""
        # Create opportunity with manipulated size
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.35, "volume": 200}]
        orderbook.no_bids = [{"price": 0.55, "volume": 200}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)
        self.assertIsNotNone(opp)

        # Manually set size too high
        opp.optimal_size = self.config.max_contracts_per_trade + 100

        # Should fail validation
        valid = self.detector.validate_opportunity(opp)
        self.assertFalse(valid)

    def test_opportunity_profit_metrics(self):
        """Test that opportunity contains correct profit metrics."""
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.35, "volume": 100}]
        orderbook.no_bids = [{"price": 0.55, "volume": 100}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)
        self.assertIsNotNone(opp)

        # Check profit fields exist
        self.assertGreater(opp.gross_profit, 0)
        self.assertGreater(opp.total_fees, 0)
        self.assertGreater(opp.net_profit, 0)
        self.assertGreater(opp.profit_margin, 0)

        # Net should be gross minus fees
        self.assertAlmostEqual(
            opp.net_profit,
            opp.gross_profit - opp.total_fees,
            places=2
        )

        # Profit margin should be net / cost
        cost = opp.optimal_size * (opp.yes_bid_price + opp.no_bid_price)
        expected_margin = opp.net_profit / cost
        self.assertAlmostEqual(opp.profit_margin, expected_margin, places=4)

    def test_opportunity_string_representation(self):
        """Test opportunity string representation."""
        orderbook = OrderbookSnapshot("TEST-MARKET")
        orderbook.yes_bids = [{"price": 0.35, "volume": 100}]
        orderbook.no_bids = [{"price": 0.55, "volume": 100}]

        opp = self.detector.detect_opportunity("TEST-MARKET", orderbook)
        self.assertIsNotNone(opp)

        # Should have string representation
        opp_str = str(opp)
        self.assertIn("TEST-MARKET", opp_str)
        self.assertIn("ARB", opp_str)


if __name__ == "__main__":
    unittest.main()
