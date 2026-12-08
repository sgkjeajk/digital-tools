import os
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.telegram_alert_admin import upsert_recipient, upsert_rule

class AdminStateTests(unittest.TestCase):
    def test_recipient_and_multi_recipient_rule_validation(self):
        state = {"recipients": [], "rules": [], "notifications": {}}
        upsert_recipient(state, {"recipient_id": "one", "chat_id": 101, "enabled": "Y"})
        upsert_recipient(state, {"recipient_id": "two", "chat_id": 202, "enabled": "Y"})
        upsert_rule(state, {
            "rule_id": "dbs", "ticker": "d05.si", "threshold_pct": -8,
            "recipient_ids": ["one", "two"], "enabled": "Y",
        })
        self.assertEqual(state["rules"][0]["ticker"], "D05.SI")
        self.assertEqual(state["rules"][0]["recipient_ids"], ["one", "two"])
        with self.assertRaises(ValueError):
            upsert_recipient(state, {"recipient_id": "three", "chat_id": 101, "enabled": "Y"})
        with self.assertRaises(ValueError):
            upsert_rule(state, {
                "rule_id": "bad", "ticker": "D05.SI", "threshold_pct": 0,
                "recipient_ids": ["one"], "enabled": "Y",
            })

if __name__ == "__main__":
    unittest.main()
