"""Run the isolated alert pipeline without touching price-checker operations."""
import datetime as dt
import json
import os
import sys
from pathlib import Path
from stock_monitor_alerts import process_alerts


def has_fresh_successful_snapshot(snapshot, run_started_at):
    if snapshot.get("last_check_status") != "prices_refreshed":
        return False
    completed = snapshot.get("last_check_completed_at")
    if not completed or not run_started_at:
        return False
    try:
        completed_at = dt.datetime.fromisoformat(completed.replace("Z", "+00:00"))
        started_at = dt.datetime.fromisoformat(run_started_at.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    return completed_at.tzinfo is not None and started_at.tzinfo is not None and completed_at >= started_at


def main():
    snapshot_path = Path(sys.argv[1] if len(sys.argv) > 1 else "market-data.json")
    with snapshot_path.open(encoding="utf-8") as source:
        snapshot = json.load(source)
    if not has_fresh_successful_snapshot(snapshot, os.environ.get("STOCK_MONITOR_RUN_STARTED_AT")):
        print("Alert run skipped: no successful market refresh from this stock-monitor run.")
        return
    delivered = process_alerts(snapshot, "stock-monitor/alerts/private-state.enc")
    from telegram_system_health import process_snapshot
    health_notices = process_snapshot(snapshot)
    if delivered:
        print("Telegram accepted %d drawdown alert message(s)." % delivered)
    else:
        print("No drawdown threshold is met on this successful price-check cycle.")
    if health_notices:
        print("Telegram confirmed %d system-health/recovery notice(s)." % health_notices)


if __name__ == "__main__":
    main()
