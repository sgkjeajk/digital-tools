"""Validate private recipient records. Storage and bot registration are separate."""
import re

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

def route(rule, registry):
    if rule.get("enabled") != "Y":
        return None
    recipient = registry.get(rule.get("recipient_id"), {})
    return recipient.get("chat_id") if recipient.get("enabled") else None
