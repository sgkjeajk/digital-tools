"""Caller must serialize writers and persist reservations before delivery."""
import datetime as dt
from alert_engine import evaluate

PENDING_RETRY_AFTER = dt.timedelta(minutes=15)


def prepare(state, rule, quote, notification_id=None, now=None):
    key = notification_id or rule["rule_id"]
    records = state.setdefault("notifications", {})
    record = records.get(key, {})
    current_time = now or dt.datetime.now(dt.timezone.utc)
    if current_time.tzinfo is None:
        raise ValueError("Notification timestamps must include a timezone")

    if record.get("status") == "pending":
        reserved_at = record.get("reserved_at")
        try:
            reserved_time = dt.datetime.fromisoformat(reserved_at.replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError):
            reserved_time = current_time - PENDING_RETRY_AFTER
        if current_time - reserved_time < PENDING_RETRY_AFTER:
            return None
        records.pop(key, None)
        record = {}

    decision = evaluate(rule, quote, previously_triggered=record.get("status") == "sent")
    if not decision:
        return None
    if decision.get("send"):
        records[key] = {"status": "pending", "reserved_at": current_time.isoformat()}
        return decision
    if record.get("status") == "sent" and decision.get("triggered") is False:
        records.pop(key, None)
    return None


def mark_sent(state, rule_id, message_id, notification_id=None):
    key = notification_id or rule_id
    record = state["notifications"][key]
    if record.get("status") != "pending":
        raise ValueError("No pending reservation")
    record.update(status="sent", message_id=message_id)
