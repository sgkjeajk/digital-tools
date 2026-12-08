"""Decrypt an admin action, validate it, and persist only Fernet-encrypted state."""
import base64
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stock-monitor" / "alerts"))
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric import padding
from recipient_registry import validate_recipients
from private_store import load, save
from delivery import send

STATE_PATH = "stock-monitor/alerts/private-state.enc"

def decrypt_payload():
    envelope = json.loads(base64.b64decode(os.environ["ALERT_ADMIN_PAYLOAD"], validate=True))
    private_bytes = base64.b64decode(os.environ["STOCK_MONITOR_ADMIN_RSA_PRIVATE_KEY"], validate=True)
    key = serialization.load_der_private_key(private_bytes, password=None)
    aes_key = key.decrypt(base64.b64decode(envelope["key"], validate=True), padding.OAEP(
        mgf=padding.MGF1(algorithm=hashes.SHA256()),
        algorithm=hashes.SHA256(), label=None))
    clear = AESGCM(aes_key).decrypt(
        base64.b64decode(envelope["iv"], validate=True),
        base64.b64decode(envelope["data"], validate=True), None)
    value = json.loads(clear.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Invalid admin request")
    return value

def upsert_recipient(state, data):
    alias = data.get("recipient_id")
    chat = data.get("chat_id")
    enabled = data.get("enabled")
    if enabled not in ("Y", "N") or type(chat) is not int:
        raise ValueError("Invalid recipient fields")
    rows = [r for r in state["recipients"] if r["recipient_id"] != alias]
    rows.append({"recipient_id": alias, "chat_id": chat, "enabled": enabled})
    validate_recipients(rows)
    state["recipients"] = rows

def upsert_rule(state, data):
    rule_id = data.get("rule_id")
    ticker = data.get("ticker")
    threshold = data.get("threshold_pct")
    recipient_ids = data.get("recipient_ids")
    enabled = data.get("enabled")
    if not isinstance(rule_id, str) or not rule_id or len(rule_id) > 64:
        raise ValueError("Invalid rule identifier")
    if not isinstance(ticker, str) or not ticker or len(ticker) > 32:
        raise ValueError("Invalid ticker")
    ticker = ticker.strip().upper()
    if type(threshold) not in (int, float) or not -100 < float(threshold) < 0:
        raise ValueError("Threshold must be a percentage between -100 and 0")
    if not isinstance(recipient_ids, list) or not recipient_ids or not all(isinstance(x, str) for x in recipient_ids):
        raise ValueError("Select at least one recipient")
    registry = validate_recipients(state["recipients"])
    if any(rid not in registry for rid in recipient_ids) or len(set(recipient_ids)) != len(recipient_ids):
        raise ValueError("Unknown or duplicate recipient")
    if enabled not in ("Y", "N"):
        raise ValueError("Invalid alert status")
    row = {"rule_id": rule_id, "ticker": ticker, "threshold_pct": float(threshold),
           "recipient_ids": recipient_ids, "enabled": enabled}
    state["rules"] = [r for r in state["rules"] if r["rule_id"] != rule_id] + [row]

def apply():
    state = load(STATE_PATH)
    state.setdefault("recipients", [])
    state.setdefault("rules", [])
    state.setdefault("notifications", {})
    request = decrypt_payload()
    operation = request.get("operation")
    data = request.get("data", {})
    if operation == "recipient":
        upsert_recipient(state, data)
    elif operation == "rule":
        upsert_rule(state, data)
    elif operation == "test_all":
        registry = validate_recipients(state["recipients"])
        chats = [r["chat_id"] for r in registry.values() if r["enabled"]]
        if not chats:
            raise ValueError("No enabled Telegram recipients are configured")
        sent = 0
        for chat in chats:
            send(chat, "Stock Monitor test: recipient connection verified. This is a test, not a stock alert.")
            sent += 1
        print(f"Test delivery completed for {sent} enabled recipient(s).")
        return
    else:
        raise ValueError("Unsupported admin operation")
    save(STATE_PATH, state)
    print("Encrypted alert settings saved.")

if __name__ == "__main__":
    apply()
