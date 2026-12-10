import unittest
from alert_engine import evaluate

class AlertTests(unittest.TestCase):
    def test_positive_threshold_triggers_when_current_change_reaches_or_exceeds_it(self):
        rule = dict(enabled="Y", ticker="TEST", threshold_pct=5)
        quote = dict(ticker="TEST", ath=100, current_price=110, current_pct_change=5)
        self.assertTrue(evaluate(rule, quote)["send"])
        self.assertTrue(evaluate(rule, dict(quote, current_pct_change=8))["send"])
        self.assertFalse(evaluate(rule, dict(quote, current_pct_change=4.99))["send"])
        self.assertFalse(evaluate(rule, quote, True)["send"])
        self.assertFalse(evaluate(rule, dict(quote, current_pct_change=3.99), True)["triggered"])

    def test_zero_threshold_is_rejected(self):
        self.assertFalse(evaluate(dict(enabled="Y", ticker="TEST", threshold_pct=0),
                                  dict(ticker="TEST", ath=100, current_price=100,
                                       current_pct_change=0))["send"])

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
