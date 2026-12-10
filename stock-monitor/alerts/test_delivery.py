import os
import tempfile
import unittest
from cryptography.fernet import Fernet
from delivery import process
from private_store import save, load

class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "private-state.enc")
        self.previous_key = os.environ.get("STOCK_MONITOR_STATE_KEY")
        os.environ["STOCK_MONITOR_STATE_KEY"] = Fernet.generate_key().decode("ascii")
        save(self.path, {
            "recipients": [
                {"recipient_id": "one", "chat_id": 101, "enabled": "Y"},
                {"recipient_id": "two", "chat_id": 202, "enabled": "Y"},
            ],
            "rules": [{
                "rule_id": "dbs-alert", "ticker": "D05.SI",
                "threshold_pct": -8, "recipient_ids": ["one", "two"],
                "enabled": "Y",
            }],
            "notifications": {},
        })

    def tearDown(self):
        if self.previous_key is None:
            os.environ.pop("STOCK_MONITOR_STATE_KEY", None)
        else:
            os.environ["STOCK_MONITOR_STATE_KEY"] = self.previous_key
        self.tmp.cleanup()

    def test_multiple_recipients_and_rerun_suppression(self):
        calls = []
        def sender(chat, message):
            calls.append((chat, message))
            return len(calls)
        snapshot = {"instruments": [{
            "ticker": "D05.SI", "ath": 100, "current_price": 92,
        }]}
        self.assertEqual(process(snapshot, self.path, sender), 2)
        self.assertEqual([x[0] for x in calls], [101, 202])
        self.assertIn("drawdown -8.00%", calls[0][1])
        self.assertEqual(process(snapshot, self.path, sender), 0)
        self.assertEqual(len(calls), 2)
        state = load(self.path)
        self.assertEqual(state["notifications"]["dbs-alert:one"]["status"], "sent")
        self.assertEqual(state["notifications"]["dbs-alert:two"]["status"], "sent")

    def test_positive_threshold_sends_gain_wording(self):
        state = load(self.path)
        state["rules"][0]["threshold_pct"] = 5
        save(self.path, state)
        calls = []
        snapshot = {"instruments": [{
            "ticker": "D05.SI", "ath": 100, "current_price": 105,
            "current_pct_change": 5,
        }]}
        self.assertEqual(process(snapshot, self.path, lambda chat, message: calls.append(message) or 31), 2)
        self.assertIn("current change +5.00% (threshold +5.00%)", calls[0])
        self.assertNotIn("drawdown", calls[0])

    def test_ambiguous_delivery_is_not_retried(self):
        calls = []
        def sender(chat, message):
            calls.append(chat)
            if chat == 101:
                raise TimeoutError("test timeout")
            return 22
        snapshot = {"instruments": [{
            "ticker": "D05.SI", "ath": 100, "current_price": 90,
        }]}
        self.assertEqual(process(snapshot, self.path, sender), 1)
        self.assertEqual(process(snapshot, self.path, sender), 0)
        self.assertEqual(calls, [101, 202])
        state = load(self.path)
        self.assertEqual(state["notifications"]["dbs-alert:one"]["status"], "pending")
        self.assertEqual(state["notifications"]["dbs-alert:two"]["status"], "sent")

if __name__ == "__main__":
    unittest.main()
