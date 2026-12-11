"""Validate private recipient records. Storage and bot registration are separate."""
import re

DEFAULT_ALERT_RECIPIENT_ID = "asycas"

def validate_recipients(records):
    result = {}
    chats = set()
    for row in records:
        alias = row["recipient_id"]
        chat = row["chat_id"]
        if not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", alias):
            raise ValueError("Invalid recipient identifier")
        if type(chat) is not int or chat <= 0:
            raise ValueError("Expected a private Telegram chat identifier")
        if alias in result or chat in chats:
            raise ValueError("Duplicate recipient registration")
        result[alias] = {"chat_id": chat, "enabled": row.get("enabled") == "Y"}
        chats.add(chat)
    return result

def route_all(rule, registry):
    """Return enabled private chat IDs in stable order."""
    if rule.get("enabled") != "Y":
        return []
    ids = rule.get("recipient_ids")
    if ids is None:
        ids = [rule.get("recipient_id")]
    if ids is None:
        ids = []
    if not isinstance(ids, list):
        return []
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate recipient in alert rule")

    # Include asycas for every enabled rule when that recipient is registered
    # and enabled, including rules created before asycas was added.
    if registry.get(DEFAULT_ALERT_RECIPIENT_ID, {}).get("enabled"):
        if DEFAULT_ALERT_RECIPIENT_ID not in ids:
            ids = ids + [DEFAULT_ALERT_RECIPIENT_ID]

    chats = []
    for recipient_id in ids:
        recipient = registry.get(recipient_id, {})
        if recipient.get("enabled"):
            chats.append(recipient["chat_id"])
    return chats

def route(rule, registry):
    """Backward-compatible single-recipient route."""
    chats = route_all(rule, registry)
    return chats[0] if chats else None
