"""Caller must serialize writers and persist reservations before delivery."""
from alert_engine import evaluate

def prepare(state, rule, quote, notification_id=None):
    key = notification_id or rule["rule_id"]
    records = state.setdefault("notifications", {})
    record = records.get(key, {})
    if record.get("status") == "pending":
        return None  # Ambiguous delivery requires reconciliation, not automatic resend.
    decision = evaluate(rule, quote, previously_triggered=record.get("status") == "sent")
    if not decision:
        return None
    if decision.get("send"):
        records[key] = {"status": "pending"}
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
