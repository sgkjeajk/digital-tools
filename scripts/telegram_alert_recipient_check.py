"""Verify the registered Telegram destination and send one tracked test message."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "stock-monitor" / "alerts"))
from delivery import send
from message_cleanup import track_message
from private_store import load, save
from recipient_registry import validate_recipients

token = os.environ["TELEGRAM_BOT_TOKEN"]


def call(method, **params):
    attempts = 1 if method == "sendMessage" else 3
    for attempt in range(attempts):
        try:
            url = "https://api.telegram.org/bot" + token + "/" + method
            if method == "sendMessage":
                request = urllib.request.Request(
                    url, data=urllib.parse.urlencode(params).encode())
            else:
                request = urllib.request.Request(
                    url + ("?" + urllib.parse.urlencode(params) if params else ""))
            with urllib.request.urlopen(request, timeout=15) as response:
                data = json.load(response)
            if data.get("ok"):
                return data["result"]
            raise RuntimeError("Telegram rejected request.")
        except urllib.error.HTTPError as error:
            print(method, "HTTP status", error.code)
            if error.code not in (429, 500, 502, 503, 504):
                break
        except Exception as error:
            print(method, "error type", type(error).__name__)
        if attempt + 1 < attempts:
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("Telegram request failed: " + method)


if call("getMe").get("username", "").lower() != "stkrefbot":
    raise SystemExit("Unexpected bot")

state_path = Path(os.environ.get(
    "STOCK_MONITOR_PRIVATE_STATE_PATH",
    ROOT / "stock-monitor" / "alerts" / "private-state.enc"))
state = load(state_path)
recipients = validate_recipients(state.get("recipients", []))
matches = []
for recipient_id, recipient in recipients.items():
    if not recipient["enabled"]:
        continue
    try:
        chat = call("getChat", chat_id=recipient["chat_id"])
    except RuntimeError:
        continue
    if (chat.get("type") == "private"
            and chat.get("username", "").lower() == "jokwanwc"
            and chat.get("id") == recipient["chat_id"]):
        matches.append((recipient_id, chat["id"]))

if len(matches) != 1:
    raise SystemExit("No unique registered chat matched jokwanwc; no message sent")

recipient_id, chat_id = matches[0]
if os.environ.get("DIAGNOSTICS_ONLY", "").lower() == "true":
    enabled_rules = [rule for rule in state.get("rules", [])
                     if rule.get("enabled") == "Y"]
    routed_rules = []
    for rule in enabled_rules:
        route_ids = rule.get("recipient_ids")
        if route_ids is None:
            route_ids = [rule.get("recipient_id")]
        if recipient_id in route_ids:
            routed_rules.append(rule)
    print("Verified chat routing: %d of %d enabled drawdown rules include this account."
          % (len(routed_rules), len(enabled_rules)))
    raise SystemExit(0)
reveal = os.environ.get("REVEAL_CHAT_ID", "").lower() == "true"
message_text = (
    "Your private Telegram chat ID is: " + str(chat_id)
    if reveal else
    "Stock Monitor test: Telegram recipient verified successfully. This is a test, not a stock alert."
)
message_id = send(chat_id, message_text)
track_message(state, chat_id, message_id)
save(state_path, state)
if reveal:
    print("Verified registered destination; chat ID sent only to that Telegram chat. It is not printed in logs.")
else:
    print("Registered destination matched jokwanwc; test message delivered and tracked. No chat identifier printed.")
