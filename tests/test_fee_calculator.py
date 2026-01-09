"""
Unit tests for fee calculator.
"""
import unittest
import math

from src.fee_calculator import KalshiFeeCalculator


class TestKalshiFeeCalculator(unittest.TestCase):
    """Test cases for Kalshi fee calculations."""

    def test_single_side_fee_basic(self):
        """Test basic fee calculation for single side."""
        # 100 contracts at 0.50 price
        fee = KalshiFeeCalculator.calculate_single_side_fee(100, 0.50)

        # Expected: 0.07 * 100 * 0.50 * 0.50 = 1.75, rounded up = 1.76
        expected = 1.76
        self.assertEqual(fee, expected)

    def test_single_side_fee_rounding(self):
        """Test fee rounding up to nearest cent."""
        # Small amount that requires rounding
        fee = KalshiFeeCalculator.calculate_single_side_fee(10, 0.42)

        # Expected: 0.07 * 10 * 0.42 * 0.58 = 0.17052
        # Rounded up: 0.18
        expected = 0.18
        self.assertEqual(fee, expected)

    def test_single_side_fee_edge_cases(self):
        """Test edge cases for fee calculation."""
        # Zero contracts
        self.assertEqual(
            KalshiFeeCalculator.calculate_single_side_fee(0, 0.50),
            0.0
        )

        # Price at 0.5 (maximum fee point)
        fee_max = KalshiFeeCalculator.calculate_single_side_fee(100, 0.50)
        fee_low = KalshiFeeCalculator.calculate_single_side_fee(100, 0.10)
        fee_high = KalshiFeeCalculator.calculate_single_side_fee(100, 0.90)

        # Fee should be highest at 0.5
        self.assertGreater(fee_max, fee_low)
        self.assertGreater(fee_max, fee_high)

    def test_single_side_fee_invalid_price(self):
        """Test that invalid prices raise ValueError."""
        with self.assertRaises(ValueError):
            KalshiFeeCalculator.calculate_single_side_fee(100, -0.1)

        with self.assertRaises(ValueError):
            KalshiFeeCalculator.calculate_single_side_fee(100, 1.5)

    def test_arb_fees(self):
        """Test fee calculation for arbitrage (both sides)."""
        yes_fee, no_fee, total_fee = KalshiFeeCalculator.calculate_arb_fees(
            contracts=100,
            yes_price=0.42,
            no_price=0.57
        )

        # Verify total is sum of individual fees
        self.assertAlmostEqual(total_fee, yes_fee + no_fee, places=2)

        # Verify individual fees match single-side calculation
        expected_yes = KalshiFeeCalculator.calculate_single_side_fee(100, 0.42)
        expected_no = KalshiFeeCalculator.calculate_single_side_fee(100, 0.57)

        self.assertEqual(yes_fee, expected_yes)
        self.assertEqual(no_fee, expected_no)

    def test_arb_profit_calculation(self):
        """Test arbitrage profit calculation."""
        # Example: YES at 0.42, NO at 0.57 (total 0.99)
        # 100 contracts costs 99, pays 100 → gross profit = 1.00
        gross, fees, net = KalshiFeeCalculator.calculate_arb_profit(
            contracts=100,
            yes_bid=0.42,
            no_bid=0.57,
            include_fees=True
        )

        # Gross profit should be 1.00 (payout 100 - cost 99)
        self.assertAlmostEqual(gross, 1.0, places=2)

        # Fees should be positive
        self.assertGreater(fees, 0)

        # Net should be gross minus fees
        self.assertAlmostEqual(net, gross - fees, places=2)

    def test_arb_profit_no_fees(self):
        """Test profit calculation without fees."""
        gross, fees, net = KalshiFeeCalculator.calculate_arb_profit(
            contracts=100,
            yes_bid=0.40,
            no_bid=0.55,
            include_fees=False
        )

        # Fees should be zero
        self.assertEqual(fees, 0.0)

        # Net should equal gross
        self.assertEqual(net, gross)

        # Gross: 100 contracts * (1.0 - 0.95) = 5.00
        self.assertAlmostEqual(gross, 5.0, places=2)

    def test_arb_profit_no_opportunity(self):
        """Test when prices sum to >= 1.0 (no arbitrage)."""
        # Prices sum to exactly 1.0
        gross, fees, net = KalshiFeeCalculator.calculate_arb_profit(
            contracts=100,
            yes_bid=0.50,
            no_bid=0.50,
            include_fees=True
        )

        # Gross profit should be 0
        self.assertAlmostEqual(gross, 0.0, places=2)

        # With fees, net profit is negative
        self.assertLess(net, 0)

    def test_find_optimal_size(self):
        """Test finding optimal trade size."""
        # Good arbitrage: 0.35 + 0.55 = 0.90 (10% gross margin)
        size = KalshiFeeCalculator.find_optimal_size(
            yes_bid=0.35,
            no_bid=0.55,
            yes_volume=200,
            no_volume=150,
            min_profit_threshold=0.01,  # 1% minimum
            max_contracts=100
        )

        # Should return some size (limited by max_contracts)
        self.assertGreater(size, 0)
        self.assertLessEqual(size, 100)

    def test_find_optimal_size_insufficient_volume(self):
        """Test with insufficient volume."""
        size = KalshiFeeCalculator.find_optimal_size(
            yes_bid=0.42,
            no_bid=0.56,
            yes_volume=5,  # Very low volume
            no_volume=0,  # No volume on NO side
            min_profit_threshold=0.01,
            max_contracts=100
        )

        # Should return 0 (no volume on NO side)
        self.assertEqual(size, 0)

    def test_find_optimal_size_insufficient_profit(self):
        """Test when profit margin too low."""
        # Prices sum to 0.999 (very thin margin)
        size = KalshiFeeCalculator.find_optimal_size(
            yes_bid=0.495,
            no_bid=0.504,
            yes_volume=100,
            no_volume=100,
            min_profit_threshold=0.05,  # 5% minimum (too high)
            max_contracts=100
        )

        # Should return 0 (profit too low)
        self.assertEqual(size, 0)

    def test_fee_formula_matches_spec(self):
        """Verify fee calculation matches specification."""
        # From spec: ceil(0.07 * contracts * p * (1-p)) rounded to cent

        contracts = 50
        price = 0.35

        # Manual calculation
        raw_fee = 0.07 * contracts * price * (1 - price)
        expected_fee = math.ceil(raw_fee * 100) / 100

        actual_fee = KalshiFeeCalculator.calculate_single_side_fee(contracts, price)

        self.assertEqual(actual_fee, expected_fee)


if __name__ == "__main__":
    unittest.main()
