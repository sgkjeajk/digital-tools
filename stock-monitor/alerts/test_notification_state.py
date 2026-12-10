import datetime as dt
import unittest
from notification_state import prepare, mark_sent


class NotificationTests(unittest.TestCase):
    def test_cycle_equality_rearm(self):
        state = {}
        rule = dict(rule_id="one", ticker="TEST", enabled="Y", threshold_pct=-8)
        def check(price):
            return prepare(state, rule, dict(ticker="TEST", ath=100, current_price=price))
        self.assertIsNone(check(93))
        self.assertTrue(check(92)["send"])
        self.assertIsNone(check(91))
        mark_sent(state, "one", 123)
        self.assertIsNone(check(90))
        self.assertIsNone(check(93.1))
        self.assertTrue(check(92)["send"])

    def test_stale_or_legacy_pending_reservation_can_retry(self):
        state = {"notifications": {"one": {"status": "pending"}}}
        rule = dict(rule_id="one", ticker="TEST", enabled="Y", threshold_pct=-8)
        quote = dict(ticker="TEST", ath=100, current_price=92)
        now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
        self.assertTrue(prepare(state, rule, quote, now=now)["send"])
        self.assertIsNone(prepare(state, rule, quote, now=now + dt.timedelta(minutes=14)))
        self.assertTrue(prepare(state, rule, quote, now=now + dt.timedelta(minutes=15))["send"])


if __name__ == "__main__":
    unittest.main()
