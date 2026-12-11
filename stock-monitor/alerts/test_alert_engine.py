import unittest
from alert_engine import evaluate


class AlertTests(unittest.TestCase):
    def test_negative_drawdown_threshold_is_inclusive_and_repeats(self):
        rule = dict(enabled="Y", ticker="TEST", threshold_pct=-8)
        equal = evaluate(rule, dict(ticker="TEST", ath=100, current_price=92))
        below = evaluate(rule, dict(ticker="TEST", ath=100, current_price=91.99))
        above = evaluate(rule, dict(ticker="TEST", ath=100, current_price=92.01))
        self.assertTrue(equal["send"])
        self.assertAlmostEqual(equal["threshold_price"], 92)
        self.assertTrue(below["send"])
        self.assertFalse(above["send"])
        self.assertTrue(evaluate(
            rule, dict(ticker="TEST", ath=100, current_price=92), True
        )["send"])

    def test_nonnegative_threshold_is_not_a_drawdown_alert(self):
        for threshold in (0, 5):
            result = evaluate(
                dict(enabled="Y", ticker="TEST", threshold_pct=threshold),
                dict(ticker="TEST", ath=100, current_price=110, current_pct_change=5),
            )
            self.assertFalse(result["send"])

    def test_threshold_state_and_safety_checks(self):
        rule = dict(enabled="Y", ticker="TEST", threshold_pct=-8)
        self.assertFalse(evaluate(rule, dict(ticker="TEST", ath=100, current_price=94), True)["triggered"])
        self.assertFalse(evaluate(dict(rule, enabled="N"),
                                  dict(ticker="TEST", ath=100, current_price=92))["send"])
        self.assertFalse(evaluate(rule, dict(ticker="TEST", ath=100, current_price=92,
                                             refresh_error="unavailable"))["send"])


if __name__ == "__main__":
    unittest.main()
