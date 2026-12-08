"""Read-only alert integration. No notification or persistence until configured."""
import json
import os
from alert_engine import evaluate

def inspect_snapshot(snapshot):
    raw = os.environ.get("STOCK_MONITOR_ALERT_RULES", "")
    if not raw:
        print("Alert evaluation inactive: no server-side rules configured.")
        return
    rules = json.loads(raw)
    if not isinstance(rules, list):
        raise ValueError("Alert rules must be a list")
    quotes = {row.get("ticker"): row for row in snapshot.get("instruments", [])}
    count = 0
    for rule in rules:
        quote = quotes.get(rule.get("ticker"))
        if quote and evaluate(rule, quote).get("send"):
            count += 1
    print("Alert evaluation dry run: %d matching rules; no messages sent." % count)
