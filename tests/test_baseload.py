"""Household power must contain the EV demand before subtraction is valid."""
import importlib.util
from pathlib import Path
import unittest
spec = importlib.util.spec_from_file_location("baseload_test", Path(__file__).parents[1] / "custom_components/unplugged_forecast/baseload.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class BaseloadTests(unittest.TestCase):
    def test_valid_zero_is_preserved_and_impossible_zero_is_rejected(self):
        self.assertEqual(module.non_ev_power(7, 7), 0)
        self.assertEqual(module.non_ev_power(8, 7), 1)
        self.assertIsNone(module.non_ev_power(1, 7))
        self.assertIsNone(module.non_ev_power(-1, 0))
        self.assertIsNone(module.non_ev_power(float("nan"), 0))
        self.assertEqual(module.non_ev_power(1, -2), 1)
