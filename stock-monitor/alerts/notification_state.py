"""Caller must serialize writers and persist reservations before delivery."""
import datetime as dt
from alert_engine import evaluate

PENDING_RETRY_AFTER = dt.timedelta(minutes=15)


def prepare(state, rule, quote, notification_id=None, now=None, cycle_id=None):
    key = notification_id or rule["rule_id"]
    records = state.setdefault("notifications", {})
    record = records.get(key, {})
    current_time = now or dt.datetime.now(dt.timezone.utc)
    if current_time.tzinfo is None:
        raise ValueError("Notification timestamps must include a timezone")

    if cycle_id is not None and record.get("status") == "sent" and record.get("cycle_id") == str(cycle_id):
        return None

    if record.get("status") == "pending":
        previous_price = record.get("last_sent_price")
        previous_drawdown = record.get("last_sent_drawdown_pct")
        if cycle_id is not None and record.get("cycle_id") != str(cycle_id):
            records.pop(key, None)
            record = {}
        else:
            reserved_at = record.get("reserved_at")
            try:
                reserved_time = dt.datetime.fromisoformat(reserved_at.replace("Z", "+00:00"))
            except (AttributeError, TypeError, ValueError):
                reserved_time = current_time - PENDING_RETRY_AFTER
            if current_time - reserved_time < PENDING_RETRY_AFTER:
                return None
            records.pop(key, None)
    else:
        previous_price = record.get("current_price")
        previous_drawdown = record.get("drawdown_pct")

    decision = evaluate(rule, quote)
    if not decision:
        return None
    if decision.get("send"):
        current_price = round(float(decision["current_price"]), 4)
        try:
            normalized_previous = round(float(previous_price), 4)
        except (TypeError, ValueError, OverflowError):
            normalized_previous = None
        decision["previous_alert_price"] = normalized_previous
        current_drawdown = round(float(decision["observed_pct"]), 2)
        try:
            normalized_previous_drawdown = round(float(previous_drawdown), 2)
        except (TypeError, ValueError, OverflowError):
            normalized_previous_drawdown = None
        decision["previous_alert_drawdown_pct"] = normalized_previous_drawdown
        decision["drawdown_changed"] = (
            normalized_previous_drawdown is not None
            and current_drawdown != normalized_previous_drawdown
        )
        records[key] = {
            "status": "pending",
            "reserved_at": current_time.isoformat(),
            "current_price": current_price,
            "last_sent_price": normalized_previous,
            "drawdown_pct": current_drawdown,
            "last_sent_drawdown_pct": normalized_previous_drawdown,
            "cycle_id": str(cycle_id) if cycle_id is not None else None,
        }
        return decision
    if record.get("status") == "sent":
        records.pop(key, None)
    return None


def mark_sent(state, rule_id, message_id, notification_id=None, chat_id=None, sent_at=None, cycle_id=None):
    key = notification_id or rule_id
    record = state["notifications"][key]
    if record.get("status") != "pending":
        raise ValueError("No pending reservation")
    record.update(status="sent", message_id=message_id, outgoing_message_tracked=True)
    record["last_sent_drawdown_pct"] = record.get("drawdown_pct")
    if cycle_id is not None:
        record["cycle_id"] = str(cycle_id)
    if chat_id is not None:
        record["chat_id"] = chat_id
    if sent_at is not None:
        if sent_at.tzinfo is None:
            raise ValueError("Message timestamps must include a timezone")
        record["sent_at"] = sent_at.isoformat()
