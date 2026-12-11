"""Decrypt an admin action, validate it, and persist only Fernet-encrypted state."""
import base64
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stock-monitor" / "alerts"))
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric import padding
from recipient_registry import validate_recipients
from private_store import load, save
from delivery import send
from message_cleanup import track_message

STATE_PATH = "stock-monitor/alerts/private-state.enc"

def b64(value):
    return base64.b64encode(value).decode("ascii")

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
    replace_alias = data.get("replace_recipient_id")
    if enabled not in ("Y", "N") or type(chat) is not int:
        raise ValueError("Invalid recipient fields")
    if replace_alias is not None and (not isinstance(replace_alias, str) or not replace_alias):
        raise ValueError("Invalid recipient edit identifier")
    if replace_alias and replace_alias != alias and any(
        row["recipient_id"] == alias for row in state["recipients"]
    ):
        raise ValueError("Recipient label already exists")
    old_aliases = {replace_alias} if replace_alias else {alias}
    rows = [r for r in state["recipients"] if r["recipient_id"] not in old_aliases]
    rows.append({"recipient_id": alias, "chat_id": chat, "enabled": enabled})
    validate_recipients(rows)
    if replace_alias and replace_alias != alias:
        for rule in state["rules"]:
            ids = rule.get("recipient_ids", [])
            rule["recipient_ids"] = [alias if value == replace_alias else value for value in ids]
    state["recipients"] = rows

def find_chat_id(username, requested_at):
    username = username.lstrip("@").casefold()
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    from urllib.request import Request, urlopen

    def telegram_get(method):
        url = "https://api.telegram.org/bot" + token + "/" + method
        with urlopen(Request(url), timeout=15) as response:
            return json.load(response)

    webhook = telegram_get("getWebhookInfo")
    webhook_url = webhook.get("result", {}).get("url", "") if webhook.get("ok") else ""
    if webhook_url:
        raise ValueError("Automatic lookup is unavailable while this bot uses a webhook. Use the existing private chat ID setup, or remove the webhook before using Find and add.")

    payload = telegram_get('getUpdates?limit=100&allowed_updates=%5B%22message%22%5D')
    if not payload.get("ok"):
        raise ValueError("Telegram could not check recent messages. Try again shortly.")
    # Accept a private message sent shortly before the admin clicked the button.
    cutoff = max(int(requested_at) - 900, int(time.time()) - 900)
    now = int(time.time())
    matches = []
    for update in payload.get("result", []):
        message = update.get("message", {})
        sender = message.get("from", {})
        chat = message.get("chat", {})
        message_time = int(message.get("date", 0))
        if (sender.get("username", "").casefold() == username
                and chat.get("type") == "private"
                and type(chat.get("id")) is int
                and cutoff <= message_time <= now):
            matches.append((message_time, chat["id"]))
    if not matches:
        raise ValueError("No recent private message found. Ask the recipient to send /start to @StkrefBot within the last 15 minutes, then click Find and add.")
    return max(matches)[1]

def upsert_recipient_by_username(state, data):
    alias = data.get("recipient_id")
    username = data.get("telegram_username")
    requested_at = data.get("requested_at")
    if not isinstance(username, str) or not re.fullmatch(r"@?[A-Za-z0-9_]{5,32}", username):
        raise ValueError("Enter a valid Telegram username.")
    if type(requested_at) is not int:
        raise ValueError("Invalid lookup time; reload Alert Admin and try again.")
    chat_id = find_chat_id(username, requested_at)
    upsert_recipient(state, {
        "recipient_id": alias, "chat_id": chat_id, "enabled": "Y",
        "replace_recipient_id": data.get("replace_recipient_id")
    })

def upsert_rule(state, data):
    rule_id = data.get("rule_id")
    ticker = data.get("ticker")
    threshold = data.get("threshold_pct")
    recipient_ids = data.get("recipient_ids")
    enabled = data.get("enabled")
    replace_rule_id = data.get("replace_rule_id")
    if not isinstance(rule_id, str) or not rule_id or len(rule_id) > 64:
        raise ValueError("Invalid rule identifier")
    if replace_rule_id is not None and (not isinstance(replace_rule_id, str) or not replace_rule_id):
        raise ValueError("Invalid alert edit identifier")
    if not isinstance(ticker, str) or not ticker or len(ticker) > 32:
        raise ValueError("Invalid ticker")
    ticker = ticker.strip().upper()
    if type(threshold) not in (int, float) or not -100 < float(threshold) < 0:
        raise ValueError("Drawdown threshold must be negative and greater than -100")
    if not isinstance(recipient_ids, list) or not recipient_ids or not all(isinstance(x, str) for x in recipient_ids):
        raise ValueError("Select at least one recipient")
    registry = validate_recipients(state["recipients"])
    canonical = {rid.casefold(): rid for rid in registry}
    try:
        recipient_ids = [canonical[rid.casefold()] for rid in recipient_ids]
    except KeyError as exc:
        raise ValueError("Unknown recipient label") from exc
    if len(set(recipient_ids)) != len(recipient_ids):
        raise ValueError("Duplicate recipient")
    if enabled not in ("Y", "N"):
        raise ValueError("Invalid alert status")
    row = {"rule_id": rule_id, "ticker": ticker, "threshold_pct": float(threshold),
           "recipient_ids": recipient_ids, "enabled": enabled}
    if replace_rule_id and replace_rule_id != rule_id and any(
        item["rule_id"] == rule_id for item in state["rules"]
    ):
        raise ValueError("Alert label already exists")
    old_ids = {replace_rule_id} if replace_rule_id else {rule_id}
    state["rules"] = [r for r in state["rules"] if r["rule_id"] not in old_ids] + [row]

def write_encrypted_response(state, data):
    request_id = os.environ.get("ALERT_ADMIN_REQUEST_ID", "")
    if not re.fullmatch(r"[a-f0-9]{32}", request_id):
        raise ValueError("Invalid admin response request identifier")
    public_key_bytes = base64.b64decode(data.get("response_public_key", ""), validate=True)
    public_key = serialization.load_der_public_key(public_key_bytes)
    visible_state = {
        "recipients": sorted(state.get("recipients", []), key=lambda row: row["recipient_id"]),
        "rules": sorted(state.get("rules", []), key=lambda row: row["rule_id"]),
    }
    clear = json.dumps(visible_state, allow_nan=False).encode("utf-8")
    aes_key = secrets.token_bytes(32)
    iv = secrets.token_bytes(12)
    ciphertext = AESGCM(aes_key).encrypt(iv, clear, None)
    encrypted_key = public_key.encrypt(aes_key, padding.OAEP(
        mgf=padding.MGF1(algorithm=hashes.SHA256()),
        algorithm=hashes.SHA256(), label=None))
    envelope = {"key": b64(encrypted_key), "iv": b64(iv), "data": b64(ciphertext)}
    response_path = Path(os.environ["ALERT_ADMIN_RESPONSE_PATH"])
    response_path.write_text(json.dumps(envelope, separators=(",", ":")), encoding="utf-8")
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        raise ValueError("GitHub Actions output is unavailable")
    with open(output_path, "a", encoding="utf-8") as output:
        output.write(f"response_branch=admin-response-{request_id}\n")
    print("Encrypted admin state response prepared.")

def apply():
    state = load(STATE_PATH)
    state.setdefault("recipients", [])
    state.setdefault("rules", [])
    state.setdefault("notifications", {})
    request = decrypt_payload()
    operation = request.get("operation")
    data = request.get("data", {})
    if operation == "list":
        write_encrypted_response(state, data)
        return
    if operation == "recipient":
        upsert_recipient(state, data)
    elif operation == "recipient_lookup":
        upsert_recipient_by_username(state, data)
    elif operation == "rule":
        upsert_rule(state, data)
    elif operation == "test_all":
        registry = validate_recipients(state["recipients"])
        chats = [r["chat_id"] for r in registry.values() if r["enabled"]]
        if not chats:
            raise ValueError("No enabled Telegram recipients are configured")
        sent = 0
        for chat in chats:
            message_id = send(chat, "Stock Monitor test: recipient connection verified. This is a test, not a stock alert.")
            track_message(state, chat, message_id)
            save(STATE_PATH, state)
            sent += 1
        print(f"Test delivery completed for {sent} enabled recipient(s).")
        return
    else:
        raise ValueError("Unsupported admin operation")
    save(STATE_PATH, state)
    if operation in ("recipient", "recipient_lookup", "rule") and data.get("response_public_key"):
        write_encrypted_response(state, data)
    print("Encrypted alert settings saved.")

if __name__ == "__main__":
    apply()
