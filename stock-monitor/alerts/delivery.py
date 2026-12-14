import html
import json
import os
import time
import urllib.error
import urllib.request
from notification_state import prepare, mark_sent
from recipient_registry import validate_recipients, route_all
from private_store import load, save
from message_cleanup import track_message

RETRYABLE_HTTP_CODES = {429, 500, 502, 503, 504}


def send(chat, message, attempts=3):
    """Send through Telegram and return its message ID only after API confirmation."""
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = "https://api.telegram.org/bot" + token + "/sendMessage"
    last_error = None
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps({"chat_id": chat, "text": message, "parse_mode": "HTML"}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=15) as response:
                result = json.load(response)
            if result.get("ok"):
                return result["result"]["message_id"]
            error_code = result.get("error_code")
            if error_code not in RETRYABLE_HTTP_CODES or attempt + 1 >= attempts:
                raise RuntimeError("Telegram rejected the message (HTTP %s)." % error_code)
            last_error = RuntimeError("Telegram temporary error (HTTP %s)." % error_code)
            wait_seconds = result.get("parameters", {}).get("retry_after", 2 ** attempt)
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in RETRYABLE_HTTP_CODES or attempt + 1 >= attempts:
                raise RuntimeError("Telegram rejected the message (HTTP %s)." % error.code) from None
            wait_seconds = 2 ** attempt
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            last_error = error
            if attempt + 1 >= attempts:
                break
            wait_seconds = 2 ** attempt
        except Exception as error:
            last_error = error
            if attempt + 1 >= attempts:
                break
            wait_seconds = 2 ** attempt
        time.sleep(min(max(float(wait_seconds), 1), 10))
    raise RuntimeError("Telegram did not confirm the message after %d attempt(s)." % attempts) from last_error



def delete_message(chat, message_id):
    """Delete one message previously sent by this bot."""
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = "https://api.telegram.org/bot" + token + "/deleteMessage"
    req = urllib.request.Request(
        url,
        data=json.dumps({"chat_id": chat, "message_id": message_id}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        try:
            result = json.loads(error.read().decode("utf-8"))
        except Exception:
            raise RuntimeError("Telegram message deletion failed (HTTP %s)." % error.code) from None
    if result.get("ok"):
        return True
    description = result.get("description", "").lower()
    if "message to delete not found" in description:
        return True
    raise RuntimeError("Telegram message deletion failed (HTTP %s)." % result.get("error_code", "unknown"))

def process(snapshot, path, sender=send, now=None, cycle_id=None):
    # Serialize writers and make retries idempotent within this price-refresh cycle.
    state = load(path)
    if cycle_id is None:
        cycle_id = snapshot.get("last_check_completed_at")
    registry = validate_recipients(state["recipients"])
    quotes = {q.get("ticker"): q for q in snapshot.get("instruments", [])}
    ids = [r["rule_id"] for r in state["rules"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate rule identifiers")
    delivered = 0
    failures = 0
    delivered_chats = set()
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
            decision = prepare(state, rule, quote, notification_id, now=now, cycle_id=cycle_id)
            after = json.dumps(state, sort_keys=True, separators=(",", ":"))
            if before != after:
                save(path, state)
            if decision is None:
                continue
            drawdown_text = "{observed_pct:.2f}%".format(**decision)
            if decision.get("drawdown_changed"):
                drawdown_text = "<b>" + drawdown_text + "</b>"
            current_price_text = "{current_price:.4f}".format(**decision)
            previous_alert_price = decision.get("previous_alert_price")
            if previous_alert_price is not None:
                current_price = round(float(decision["current_price"]), 4)
                previous_price = float(previous_alert_price)
                if current_price > previous_price:
                    current_price_text = "↑ <b><u>" + current_price_text + "</u></b>"
                elif current_price < previous_price:
                    current_price_text = "↓ <u>" + current_price_text + "</u>"
            message = (
                "{ticker}: drawdown {drawdown_text} "
                "(threshold {threshold_pct:.2f}%)\\n"
                "Current price: {current_price_text}\\n"
                "Alert threshold price: {threshold_price:.4f}"
            ).format(
                ticker=html.escape(str(rule["ticker"]), quote=False),
                drawdown_text=drawdown_text,
                current_price_text=current_price_text,
                **decision
            )
            try:
                message_id = sender(chat, message)
            except Exception as error:
                failures += 1
                print("Telegram delivery unconfirmed for one recipient route (%s)." %
                      type(error).__name__)
                continue
            sent_at = now
            track_message(state, chat, message_id, sent_at=sent_at)
            mark_sent(state, rule["rule_id"], message_id, notification_id,
                      chat_id=chat, sent_at=sent_at, cycle_id=cycle_id)
            save(path, state)
            delivered_chats.add(chat)
            delivered += 1
    for chat in sorted(delivered_chats):
        try:
            divider_id = sender(chat, "━━━━━━━━━━━━━━━━━━━━")
            track_message(state, chat, divider_id, sent_at=now)
            save(path, state)
        except Exception as error:
            failures += 1
            print("Telegram batch divider unconfirmed for one recipient route (%s)." %
                  type(error).__name__)
    if failures:
        raise RuntimeError(
            "Telegram did not confirm %d alert delivery route(s); %d message(s) were confirmed. "
            "Failed reservations will become retryable after 15 minutes."
            % (failures, delivered)
        )
    return delivered
