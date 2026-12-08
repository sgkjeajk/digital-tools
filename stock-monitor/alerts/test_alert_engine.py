import unittest
from alert_engine import evaluate

class AlertTests(unittest.TestCase):
    def test_crossing_and_rearm(self):
        rule = dict(enabled="Y", ticker="TEST", threshold_pct=-8)
        quote = dict(ticker="TEST", ath=100, current_price=92)
        first = evaluate(rule, quote)
        self.assertTrue(first["send"])
        self.assertAlmostEqual(first["threshold_price"], 92)
        self.assertFalse(evaluate(rule, quote, True)["send"])
        self.assertFalse(evaluate(rule, dict(quote, current_price=94), True)["triggered"])
        self.assertFalse(evaluate(dict(rule, enabled="N"), quote)["send"])
        self.assertFalse(evaluate(rule, dict(quote, refresh_error="unavailable"))["send"])

if __name__ == "__main__":
    unittest.main()
