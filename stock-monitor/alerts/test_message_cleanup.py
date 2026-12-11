import datetime as dt
import unittest
from message_cleanup import cleanup_expired_messages, migrate_sent_notifications, track_message


class MessageCleanupTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.timezone.utc)

    def test_tracks_message_once_without_content(self):
        state = {}
        track_message(state, 123, 7, self.now)
        track_message(state, 123, 7, self.now)
        self.assertEqual(state["outgoing_messages"], [
            {"chat_id": 123, "message_id": 7, "sent_at": self.now.isoformat()}
        ])

    def test_deletes_at_24_hours_and_keeps_newer(self):
        old = self.now - dt.timedelta(hours=24)
        recent = self.now - dt.timedelta(hours=23, minutes=59)
        state = {"outgoing_messages": [
            {"chat_id": 1, "message_id": 11, "sent_at": old.isoformat()},
            {"chat_id": 1, "message_id": 12, "sent_at": recent.isoformat()},
        ]}
        called = []
        deleted, failures = cleanup_expired_messages(
            state, lambda chat, message: called.append((chat, message)), now=self.now)
        self.assertEqual((deleted, failures), (1, 0))
        self.assertEqual(called, [(1, 11)])
        self.assertEqual([row["message_id"] for row in state["outgoing_messages"]], [12])

    def test_failed_deletion_is_retained_for_retry(self):
        state = {"outgoing_messages": [
            {"chat_id": 1, "message_id": 11,
             "sent_at": (self.now - dt.timedelta(hours=25)).isoformat()}
        ]}
        deleted, failures = cleanup_expired_messages(
            state, lambda *_: (_ for _ in ()).throw(RuntimeError()), now=self.now)
        self.assertEqual((deleted, failures), (0, 1))
        self.assertEqual(len(state["outgoing_messages"]), 1)

    def test_migrates_old_alert_message_once(self):
        state = {
            "recipients": [{"recipient_id": "owner", "chat_id": 123}],
            "notifications": {"rule:owner": {
                "status": "sent", "message_id": 9,
                "reserved_at": (self.now - dt.timedelta(hours=25)).isoformat()
            }}
        }
        self.assertTrue(migrate_sent_notifications(state))
        self.assertFalse(migrate_sent_notifications(state))
        self.assertEqual(state["outgoing_messages"][0]["message_id"], 9)


if __name__ == "__main__":
    unittest.main()
