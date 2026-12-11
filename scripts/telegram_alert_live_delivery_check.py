"""Send a clearly marked live test through the configured Telegram delivery path."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "stock-monitor" / "alerts"))

from delivery import send
from message_cleanup import track_message
from private_store import load, save
from recipient_registry import validate_recipients

state_path = Path(os.environ.get("STOCK_MONITOR_PRIVATE_STATE_PATH", ROOT / "stock-monitor" / "alerts" / "private-state.enc"))
state = load(state_path)
recipients = validate_recipients(state.get("recipients", []))
enabled = [(label, recipient["chat_id"]) for label, recipient in recipients.items()
           if recipient.get("enabled") is True]
if not enabled:
    raise SystemExit("No enabled Telegram recipients are configured.")

confirmed = []
failures = 0
for label, chat_id in enabled:
    try:
        message_id = send(
            chat_id,
            "Stock Monitor live test: Telegram delivery is working. This is a test, not a stock alert."
        )
        track_message(state, chat_id, message_id)
        save(state_path, state)
        confirmed.append(message_id)
    except Exception as error:
        failures += 1
        print("Telegram did not confirm one enabled recipient route (%s)." %
              type(error).__name__)

if failures:
    raise SystemExit(
        "Telegram delivery was not confirmed for %d of %d enabled recipient(s)." %
        (failures, len(enabled))
    )
print("Telegram API confirmed %d live test message(s); message IDs: %s" %
      (len(confirmed), ", ".join(str(value) for value in confirmed)))
