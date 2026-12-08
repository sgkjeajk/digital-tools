"""Run the isolated alert pipeline without touching price-checker operations."""
import json
import os
import sys
from pathlib import Path
from stock_monitor_alerts import process_alerts

def main():
    snapshot_path = Path(sys.argv[1] if len(sys.argv) > 1 else "market-data.json")
    with snapshot_path.open(encoding="utf-8") as source:
        snapshot = json.load(source)
    if snapshot.get("last_check_status") not in (None, "prices_refreshed"):
        print("Alert run skipped: stock snapshot was not a successful price refresh.")
        return
    count = process_alerts(snapshot, "stock-monitor/alerts/private-state.enc")
    print("Telegram alert delivery completed; recipient details are not logged.")

if __name__ == "__main__":
    main()
