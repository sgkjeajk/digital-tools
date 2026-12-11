import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from telegram_system_health import evaluate_health


class SystemHealthTests(unittest.TestCase):
    def setUp(self):
        self.start = dt.datetime(2026, 12, 11, 1, 0, tzinfo=dt.timezone.utc)
        self.state = {
            "recipients": [
                {"recipient_id": "one", "chat_id": 101, "enabled": "Y"},
                {"recipient_id": "two", "chat_id": 202, "enabled": "Y"},
            ],
            "rules": [],
            "notifications": {},
        }
        self.snapshot = {
            "last_check_status": "prices_refreshed",
            "last_check_completed_at": self.start.isoformat(),
            "last_successful_price_refresh_at": self.start.isoformat(),
            "instruments": [],
        }
        self.messages = []

    def sender(self, chat_id, message):
        self.messages.append((chat_id, message))
        return len(self.messages)

    def test_normal_operation_sends_no_system_notice(self):
        now = self.start + dt.timedelta(minutes=5)
        self.assertEqual(evaluate_health(self.snapshot, self.state, self.sender, now), 0)
        self.assertEqual(self.messages, [])
        self.assertNotIn("system_health", self.state)

    def test_warning_escalation_and_recovery_are_once_per_incident(self):
        warning_time = self.start + dt.timedelta(minutes=21)
        self.assertEqual(
            evaluate_health(self.snapshot, self.state, self.sender, warning_time), 2)
        self.assertEqual(len(self.messages), 2)
        self.assertTrue(all("warning" in message.lower() for _, message in self.messages))

        self.assertEqual(
            evaluate_health(self.snapshot, self.state, self.sender,
                            warning_time + dt.timedelta(minutes=1)), 0)
        self.assertEqual(len(self.messages), 2)

        escalation_time = self.start + dt.timedelta(minutes=31)
        self.assertEqual(
            evaluate_health(self.snapshot, self.state, self.sender, escalation_time), 2)
        self.assertEqual(len(self.messages), 4)
        self.assertTrue(all("escalation" in message.lower()
                            for _, message in self.messages[2:]))

        recovered_at = self.start + dt.timedelta(minutes=32)
        recovered = dict(
            self.snapshot,
            last_check_completed_at=recovered_at.isoformat(),
            last_successful_price_refresh_at=recovered_at.isoformat(),
        )
        self.assertEqual(
            evaluate_health(recovered, self.state, self.sender, recovered_at), 2)
        self.assertEqual(len(self.messages), 6)
        self.assertTrue(all("recovery confirmed" in message.lower()
                            for _, message in self.messages[4:]))
        self.assertNotIn("system_health", self.state)

    def test_unknown_success_timestamp_is_treated_as_stale(self):
        now = self.start + dt.timedelta(minutes=31)
        self.assertEqual(
            evaluate_health({"instruments": []}, self.state, self.sender, now), 4)
        self.assertEqual(len(self.messages), 4)


if __name__ == "__main__":
    unittest.main()
