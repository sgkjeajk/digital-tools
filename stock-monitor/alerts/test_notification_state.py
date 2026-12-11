import datetime as dt
import unittest
from notification_state import prepare, mark_sent


class NotificationTests(unittest.TestCase):
    def test_sends_on_every_check_while_threshold_is_met(self):
        state = {}
        rule = dict(rule_id="one", ticker="TEST", enabled="Y", threshold_pct=-8)

        def check(price):
            return prepare(state, rule, dict(ticker="TEST", ath=100, current_price=price))

        self.assertIsNone(check(93))
        self.assertTrue(check(92)["send"])
        mark_sent(state, "one", 123)
        self.assertTrue(check(91)["send"])
        mark_sent(state, "one", 124)
        self.assertIsNone(check(93.1))
        self.assertTrue(check(92)["send"])

    def test_cycle_id_prevents_only_same_cycle_duplicates(self):
        state = {}
        rule = dict(rule_id="one", ticker="TEST", enabled="Y", threshold_pct=-8)
        quote = dict(ticker="TEST", ath=100, current_price=92)
        first = prepare(state, rule, quote, cycle_id="cycle-1")
        self.assertTrue(first["send"])
        mark_sent(state, "one", 10, cycle_id="cycle-1")

        self.assertIsNone(prepare(state, rule, quote, cycle_id="cycle-1"))
        next_cycle = prepare(state, rule, quote, cycle_id="cycle-2")
        self.assertTrue(next_cycle["send"])
        self.assertFalse(next_cycle["drawdown_changed"])
        mark_sent(state, "one", 11, cycle_id="cycle-2")

    def test_compares_current_drawdown_with_previous_sent_alert_drawdown(self):
        state = {}
        rule = dict(rule_id="one", ticker="TEST", enabled="Y", threshold_pct=-8)
        now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)

        first = prepare(state, rule, dict(ticker="TEST", ath=100, current_price=92), now=now)
        self.assertFalse(first["drawdown_changed"])
        self.assertIsNone(first["previous_alert_drawdown_pct"])
        mark_sent(state, "one", 1, sent_at=now)

        same = prepare(state, rule, dict(ticker="TEST", ath=100, current_price=92), now=now + dt.timedelta(minutes=1))
        self.assertFalse(same["drawdown_changed"])
        self.assertEqual(same["previous_alert_drawdown_pct"], -8.0)
        mark_sent(state, "one", 2, sent_at=now + dt.timedelta(minutes=1))

        changed = prepare(state, rule, dict(ticker="TEST", ath=100, current_price=91.23456), now=now + dt.timedelta(minutes=2))
        self.assertTrue(changed["drawdown_changed"])
        self.assertEqual(changed["previous_alert_drawdown_pct"], -8.0)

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
