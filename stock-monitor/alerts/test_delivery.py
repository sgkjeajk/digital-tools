import datetime as dt
import json
import os
import tempfile
import unittest
from io import BytesIO
from urllib.error import URLError
from unittest import mock
from cryptography.fernet import Fernet
from delivery import process, send, delete_message
from private_store import save, load


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "private-state.enc")
        self.previous_key = os.environ.get("STOCK_MONITOR_STATE_KEY")
        self.previous_token = os.environ.get("TELEGRAM_BOT_TOKEN")
        os.environ["STOCK_MONITOR_STATE_KEY"] = Fernet.generate_key().decode("ascii")
        os.environ["TELEGRAM_BOT_TOKEN"] = "test-token"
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
        for name, value in (("STOCK_MONITOR_STATE_KEY", self.previous_key),
                            ("TELEGRAM_BOT_TOKEN", self.previous_token)):
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.tmp.cleanup()

    def test_sends_to_each_recipient_on_every_check_at_threshold(self):
        calls = []

        def sender(chat, message):
            calls.append((chat, message))
            return len(calls)

        snapshot = {"instruments": [{"ticker": "D05.SI", "ath": 100, "current_price": 92}]}
        self.assertEqual(process(snapshot, self.path, sender), 2)
        self.assertEqual([x[0] for x in calls], [101, 202, 101, 202])
        self.assertIn("drawdown -8.00%", calls[0][1])
        self.assertIn("drawdown -8.00%", calls[1][1])
        self.assertEqual(calls[2][1], "━━━━━━━━━━━━━━━━━━━━")
        self.assertEqual(calls[3][1], "━━━━━━━━━━━━━━━━━━━━")
        self.assertEqual(process(snapshot, self.path, sender), 2)
        self.assertEqual([x[0] for x in calls], [101, 202, 101, 202, 101, 202, 101, 202])
        self.assertEqual(calls[6][1], "━━━━━━━━━━━━━━━━━━━━")
        self.assertEqual(calls[7][1], "━━━━━━━━━━━━━━━━━━━━")
        state = load(self.path)
        self.assertEqual(state["notifications"]["dbs-alert:one"]["status"], "sent")
        self.assertEqual(state["notifications"]["dbs-alert:two"]["status"], "sent")
        self.assertEqual(len(state["outgoing_messages"]), 8)

    def test_delivery_is_once_per_cycle_and_repeats_next_cycle(self):
        state = load(self.path)
        state["recipients"] = [{"recipient_id": "one", "chat_id": 101, "enabled": "Y"}]
        state["rules"] = [{
            "rule_id": "dbs-alert", "ticker": "D05.SI",
            "threshold_pct": -8, "recipient_ids": ["one"], "enabled": "Y",
        }]
        save(self.path, state)
        calls = []

        def sender(chat, message):
            calls.append(message)
            return len(calls)

        first = {
            "last_check_completed_at": "2026-12-11T01:00:00Z",
            "instruments": [{"ticker": "D05.SI", "ath": 100, "current_price": 92}],
        }
        self.assertEqual(process(first, self.path, sender), 1)
        self.assertEqual(process(first, self.path, sender), 0)
        self.assertEqual(len(calls), 2)  # Alert and one divider.

        second = dict(first, last_check_completed_at="2026-12-11T01:06:00Z")
        self.assertEqual(process(second, self.path, sender), 1)
        self.assertEqual(len(calls), 4)
        self.assertIn("drawdown -8.00%", calls[2])

    def test_price_format_tracks_previous_alert_price_direction(self):
        state = load(self.path)
        state["recipients"] = [{"recipient_id": "one", "chat_id": 101, "enabled": "Y"}]
        state["rules"] = [{
            "rule_id": "dbs-alert", "ticker": "D05.SI",
            "threshold_pct": -8, "recipient_ids": ["one"], "enabled": "Y",
        }]
        save(self.path, state)
        calls = []

        def sender(chat, message):
            calls.append(message)
            return len(calls)

        for price in (90, 89, 91, 91):
            snapshot = {"instruments": [{
                "ticker": "D05.SI", "ath": 100, "current_price": price,
            }]}
            self.assertEqual(process(snapshot, self.path, sender), 1)

        self.assertIn("Current price: 90.0000", calls[0])
        self.assertIn("Current price: ↓ <u>89.0000</u>", calls[2])
        self.assertIn("Current price: ↑ <b><u>91.0000</u></b>", calls[4])
        self.assertIn("Current price: 91.0000", calls[6])
        self.assertNotIn("Current price: <u>91.0000</u>", calls[6])
        self.assertNotIn("Current price: <b>", calls[6])
        self.assertIn("drawdown <b>-9.00%</b>", calls[4])
        self.assertNotIn("drawdown <b>-9.00%</b>", calls[6])

    def test_four_ticker_batch_ends_with_one_divider(self):
        state = load(self.path)
        state["recipients"] = [{"recipient_id": "one", "chat_id": 101, "enabled": "Y"}]
        state["rules"] = [
            {"rule_id": "rule-%d" % index, "ticker": "T%d" % index,
             "threshold_pct": -8, "recipient_ids": ["one"], "enabled": "Y"}
            for index in range(1, 5)
        ]
        save(self.path, state)
        calls = []
        def sender(chat, message):
            calls.append(message)
            return len(calls)
        snapshot = {"instruments": [
            {"ticker": "T%d" % index, "ath": 100, "current_price": 90}
            for index in range(1, 5)
        ]}
        self.assertEqual(process(snapshot, self.path, sender), 4)
        self.assertEqual(len(calls), 5)
        self.assertIn("drawdown -10.00%", calls[3])
        self.assertEqual(calls[4], "━━━━━━━━━━━━━━━━━━━━")

    def test_no_divider_is_sent_when_no_alert_is_active(self):
        calls = []
        snapshot = {"instruments": [{"ticker": "D05.SI", "ath": 100, "current_price": 95}]}
        self.assertEqual(process(snapshot, self.path,
                                 lambda chat, message: calls.append(message) or 1), 0)
        self.assertEqual(calls, [])

    def test_failed_delivery_is_reported_and_retried_after_expiry(self):
        calls = []

        def fail_first_recipient(chat, message):
            calls.append(chat)
            if chat == 101 and calls.count(chat) == 1:
                raise TimeoutError("test timeout")
            return len(calls)

        snapshot = {"instruments": [{"ticker": "D05.SI", "ath": 100, "current_price": 90}]}
        start = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
        with self.assertRaisesRegex(RuntimeError, "did not confirm 1 alert delivery"):
            process(snapshot, self.path, fail_first_recipient, now=start)
        self.assertEqual(calls, [101, 202, 202])
        self.assertEqual(process(snapshot, self.path, fail_first_recipient,
                                 now=start + dt.timedelta(minutes=16)), 2)
        self.assertEqual(process(snapshot, self.path, fail_first_recipient,
                                 now=start + dt.timedelta(minutes=17)), 2)
        self.assertEqual(calls, [101, 202, 202, 101, 202, 101, 202, 101, 202, 101, 202])

    def test_delete_message_confirms_telegram_success(self):
        reply = BytesIO(json.dumps({"ok": True, "result": True}).encode())
        with mock.patch("delivery.urllib.request.urlopen", return_value=reply) as urlopen:
            self.assertTrue(delete_message(101, 55))
        request = urlopen.call_args.args[0]
        self.assertIn("/deleteMessage", request.full_url)
        self.assertEqual(json.loads(request.data), {"chat_id": 101, "message_id": 55})

    def test_sender_retries_transient_network_error_and_requires_telegram_ok(self):
        replies = [URLError("temporary network failure"),
                   BytesIO(json.dumps({"ok": True, "result": {"message_id": 55}}).encode())]
        with mock.patch("delivery.urllib.request.urlopen", side_effect=replies) as urlopen:
            with mock.patch("delivery.time.sleep"):
                self.assertEqual(send(101, "test alert"), 55)
        request = urlopen.call_args.args[0]
        self.assertEqual(json.loads(request.data)["parse_mode"], "HTML")


if __name__ == "__main__":
    unittest.main()
