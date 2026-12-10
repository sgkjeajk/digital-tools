import json
import os
import urllib.request
from notification_state import prepare, mark_sent
from recipient_registry import validate_recipients, route_all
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
    # The alert workflow must serialize writers and persist reservations before delivery.
    state = load(path)
    registry = validate_recipients(state["recipients"])
    quotes = {q.get("ticker"): q for q in snapshot.get("instruments", [])}
    ids = [r["rule_id"] for r in state["rules"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate rule identifiers")
    delivered = 0
    for rule in state["rules"]:
        quote = quotes.get(rule.get("ticker"))
        if quote is None:
            continue
        recipients = route_all(rule, registry)
        for chat in recipients:
            recipient_ids = rule.get("recipient_ids") or [rule.get("recipient_id")]
            recipient_id = next((rid for rid in recipient_ids
                                 if registry.get(rid, {}).get("chat_id") == chat), None)
            if recipient_id is None:
                continue
            notification_id = rule["rule_id"] + ":" + recipient_id
            before = json.dumps(state, sort_keys=True, separators=(",", ":"))
            decision = prepare(state, rule, quote, notification_id)
            after = json.dumps(state, sort_keys=True, separators=(",", ":"))
            if before != after:
                save(path, state)
            if decision is None:
                continue
            if decision["direction"] == "drawdown":
                message = ("{ticker}: drawdown {observed_pct:.2f}% "
                           "(threshold {threshold_pct:.2f}%)\n"
                           "Current price: {current_price:.4f}\n"
                           "Alert threshold price: {threshold_price:.4f}").format(
                               ticker=rule["ticker"], **decision)
            else:
                message = ("{ticker}: current change {observed_pct:+.2f}% "
                           "(threshold {threshold_pct:+.2f}%)\n"
                           "Current price: {current_price:.4f}").format(
                               ticker=rule["ticker"], **decision)
            try:
                message_id = sender(chat, message)
            except Exception:
                print("Alert delivery unconfirmed; reservation retained.")
                continue
            mark_sent(state, rule["rule_id"], message_id, notification_id)
            save(path, state)
            delivered += 1
    return delivered
