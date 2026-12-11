"""Encrypted, idempotent Telegram system-health notices for price-check recovery."""
import datetime as dt
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "stock-monitor" / "alerts"))
from delivery import send
from message_cleanup import track_message
from private_store import load, save
from recipient_registry import validate_recipients

STATE_PATH = Path(os.environ.get(
    "STOCK_MONITOR_PRIVATE_STATE_PATH",
    ROOT / "stock-monitor" / "alerts" / "private-state.enc",
))


def _parse(value):
    if not value:
        return None
    try:
        result = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result if result.tzinfo else None
    except (TypeError, ValueError):
        return None


def successful_refresh_time(snapshot):
    value = snapshot.get("last_successful_price_refresh_at")
    if not value and snapshot.get("last_check_status") == "prices_refreshed":
        value = snapshot.get("last_check_completed_at")
    return _parse(value)


def evaluate_health(snapshot, state, send_message, now=None):
    """Return delivery count; update state so each incident/stage sends once per recipient."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Health-check time must include a timezone")

    success_at = successful_refresh_time(snapshot)
    age = ((now - success_at).total_seconds() / 60
           if success_at else float("inf"))
    age = max(0.0, age)
    incident = state.get("system_health")
    incident_id = success_at.isoformat() if success_at else "no-successful-refresh"
    recipients = validate_recipients(state.get("recipients", []))
    enabled = [(name, row["chat_id"]) for name, row in recipients.items()
               if row.get("enabled")]

    if age >= 12:
        if not isinstance(incident, dict) or incident.get("incident_id") != incident_id:
            incident = {
                "incident_id": incident_id,
                "started_at": now.isoformat(),
                "recipients": {},
            }
            state["system_health"] = incident
        per_recipient = incident.setdefault("recipients", {})
        changed = False
        messages = []
        if age >= 20:
            messages.append(("warning_sent",
                "Stock Monitor warning: no successful price refresh for 20 minutes. "
                "Automatic recovery has been requested."))
        if age >= 30:
            messages.append(("escalation_sent",
                "Stock Monitor escalation: no successful price refresh for 30 minutes. "
                "Recovery is still unconfirmed."))

        delivered = 0
        failures = 0
        for recipient_id, chat_id in enabled:
            record = per_recipient.setdefault(recipient_id, {})
            for flag, text in messages:
                if record.get(flag):
                    continue
                try:
                    message_id = send_message(chat_id, text)
                    track_message(state, chat_id, message_id, sent_at=now)
                    record[flag] = True
                    save_state = True
                    delivered += 1
                    changed = True
                    save_state = False
                except Exception as error:
                    print("Telegram system-health route not confirmed (%s)." %
                          type(error).__name__)
                    failures += 1
            # Persist each confirmed send before moving to another recipient.
            if changed:
                save(STATE_PATH, state)
                changed = False
        if not enabled:
            print("No enabled Telegram recipient is configured for system-health notices.")
        if failures:
            raise RuntimeError("Telegram did not confirm %d system-health notice(s)." % failures)
        return delivered

    if incident:
        # A newer successful snapshot means the recovery is confirmed.
        prior_success = _parse(incident.get("incident_id"))
        recovered = (success_at is not None and
                     (prior_success is None or success_at > prior_success))
        if recovered:
            delivered = 0
            failures = 0
            for recipient_id, recipient in enabled:
                record = incident.setdefault("recipients", {}).setdefault(recipient_id, {})
                if record.get("recovery_sent"):
                    continue
                try:
                    message_id = send_message(
                        recipient["chat_id"],
                        "Stock Monitor recovery confirmed: price refresh resumed at %s."
                        % success_at.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                    )
                    track_message(state, recipient["chat_id"], message_id, sent_at=now)
                    record["recovery_sent"] = True
                    save(STATE_PATH, state)
                    delivered += 1
                except Exception as error:
                    print("Telegram recovery notice not confirmed (%s)." %
                          type(error).__name__)
                    failures += 1
            if failures:
                raise RuntimeError("Telegram did not confirm %d recovery notice(s)." % failures)
            # Keep no active incident once all enabled routes are acknowledged.
            state.pop("system_health", None)
            save(STATE_PATH, state)
            return delivered
    return 0


def main():
    snapshot_path = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "market-data.json")
    with snapshot_path.open(encoding="utf-8") as source:
        snapshot = __import__("json").load(source)
    state = load(STATE_PATH)
    sent = evaluate_health(snapshot, state, send)
    print("System-health notices confirmed: %d." % sent)


if __name__ == "__main__":
    main()
