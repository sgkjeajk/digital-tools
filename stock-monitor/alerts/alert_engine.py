"""Pure alert evaluation; no network or repository writes."""
import math

def evaluate(rule, quote, previously_triggered=False):
    """Return decision and threshold; rearm one percentage point above threshold."""
    if rule.get("enabled") != "Y" or rule.get("ticker") != quote.get("ticker"):
        return {"send": False, "triggered": previously_triggered}
    if quote.get("refresh_error"):
        return {"send": False, "triggered": previously_triggered}
    try:
        threshold = float(rule["threshold_pct"])
        peak = float(quote["ath"])
        price = float(quote["current_price"])
    except (KeyError, ValueError, TypeError, OverflowError):
        return {"send": False, "triggered": previously_triggered}
    if not all(map(math.isfinite, (threshold, peak, price))) or not -100 < threshold < 0 or peak <= 0 or price <= 0:
        return {"send": False, "triggered": previously_triggered}
    drawdown = (price / peak - 1) * 100
    target = peak * (1 + threshold / 100)
    breached = price <= target or math.isclose(price, target, rel_tol=1e-12)
    rearmed = drawdown >= threshold + 1
    return {"send": breached and not previously_triggered,
            "triggered": breached or (previously_triggered and not rearmed),
            "threshold_price": target, "drawdown_pct": drawdown,
            "current_price": price, "ath": peak}
