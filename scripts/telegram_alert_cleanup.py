"""Delete bot-sent Telegram messages after 24 hours."""
import os
from pathlib import Path
from message_cleanup import cleanup_expired_messages, migrate_sent_notifications
from private_store import load, save
from delivery import delete_message

path = Path(os.environ.get("STOCK_MONITOR_PRIVATE_STATE_PATH", "stock-monitor/alerts/private-state.enc"))
state = load(path)
changed = migrate_sent_notifications(state)
before = list(state.get("outgoing_messages", []))
deleted, failures = cleanup_expired_messages(state, delete_message)
changed = changed or before != state.get("outgoing_messages", [])
if changed:
    save(path, state)
print("Telegram cleanup: %d deleted; %d pending retry." % (deleted, failures))
if failures:
    raise SystemExit(1)
