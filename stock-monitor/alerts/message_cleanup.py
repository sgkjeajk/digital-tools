"""Track and expire Telegram messages sent by this bot."""
import datetime as dt

RETENTION = dt.timedelta(hours=24)


def _iso(value):
    if value.tzinfo is None:
        raise ValueError("Message timestamps must include a timezone")
    return value.astimezone(dt.timezone.utc).isoformat()


def track_message(state, chat_id, message_id, sent_at=None):
    if type(chat_id) is not int or type(message_id) is not int or message_id < 1:
        raise ValueError("Invalid Telegram message reference")
    sent_at = sent_at or dt.datetime.now(dt.timezone.utc)
    stamp = _iso(sent_at)
    queue = state.setdefault("outgoing_messages", [])
    if not any(item.get("chat_id") == chat_id and item.get("message_id") == message_id for item in queue):
        queue.append({"chat_id": chat_id, "message_id": message_id, "sent_at": stamp})


def migrate_sent_notifications(state):
    """Queue older alert messages that predate the outgoing-message tracker."""
    recipients = {row.get("recipient_id"): row.get("chat_id") for row in state.get("recipients", [])}
    changed = False
    for key, record in state.get("notifications", {}).items():
        if record.get("status") != "sent" or record.get("message_id") is None:
            continue
        if record.get("outgoing_message_tracked"):
            continue
        chat_id = record.get("chat_id")
        if chat_id is None:
            recipient_id = key.split(":", 1)[1] if ":" in key else None
            chat_id = recipients.get(recipient_id)
        sent_at = record.get("sent_at") or record.get("reserved_at")
        if type(chat_id) is int and isinstance(sent_at, str):
            try:
                timestamp = dt.datetime.fromisoformat(sent_at.replace("Z", "+00:00"))
                track_message(state, chat_id, record["message_id"], timestamp)
                record["outgoing_message_tracked"] = True
                changed = True
            except (ValueError, TypeError):
                continue
    return changed


def cleanup_expired_messages(state, delete_message, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Cleanup time must include a timezone")
    queue = state.setdefault("outgoing_messages", [])
    remaining = []
    deleted = 0
    failures = 0
    for item in queue:
        try:
            sent_at = dt.datetime.fromisoformat(item["sent_at"].replace("Z", "+00:00"))
            if sent_at.tzinfo is None:
                raise ValueError("Naive timestamp")
            if now.astimezone(dt.timezone.utc) - sent_at.astimezone(dt.timezone.utc) < RETENTION:
                remaining.append(item)
                continue
            delete_message(item["chat_id"], item["message_id"])
            deleted += 1
        except Exception:
            # Keep it for a later run; the caller must report deletion failures.
            remaining.append(item)
            failures += 1
    state["outgoing_messages"] = remaining
    return deleted, failures
