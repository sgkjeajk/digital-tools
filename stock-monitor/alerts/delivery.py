import json
import os
import urllib.request
from notification_state import prepare, mark_sent
from recipient_registry import validate_recipients, route
from private_store import load, save

def send(chat, message):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    req = urllib.request.Request("https://api.telegram.org/bot"+token+"/sendMessage",
        data=json.dumps({"chat_id":chat,"text":message}).encode(),
        headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=15) as response:
        result = json.load(response)
    if not result.get("ok"):
        raise RuntimeError("Telegram delivery rejected")
    return result["result"]["message_id"]

def process(snapshot, path, sender=send):
    # Requires a single writer and durable storage across executions.
    state = load(path)
    registry = validate_recipients(state["recipients"])
    quotes = {q.get("ticker"):q for q in snapshot.get("instruments", [])}
    ids = [r["rule_id"] for r in state["rules"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate rule identifiers")
    for rule in state["rules"]:
        chat = route(rule, registry)
        quote = quotes.get(rule.get("ticker"))
        if chat is None or quote is None:
            continue
        decision = prepare(state, rule, quote)
        save(path, state)
        if decision is None:
            continue
        message = ("{ticker}: drawdown {drawdown_pct:.2f}%\n"
                   "Current price: {current_price:.4f}\n"
                   "Alert threshold price: {threshold_price:.4f}").format(
                       ticker=rule["ticker"], **decision)
        try:
            message_id = sender(chat, message)
        except Exception:
            print("Alert delivery unconfirmed; reservation retained.")
            continue
        mark_sent(state, rule["rule_id"], message_id)
        save(path, state)
