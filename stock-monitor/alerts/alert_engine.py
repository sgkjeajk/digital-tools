"""Pure negative drawdown alert evaluation; no network or repository writes."""
import math


def evaluate(rule, quote, previously_triggered=False):
    """Trigger once at or below a negative drawdown threshold, then rearm by 1 point."""
    if rule.get("enabled") != "Y" or rule.get("ticker") != quote.get("ticker"):
        return {"send": False, "triggered": previously_triggered}
    if quote.get("refresh_error"):
        return {"send": False, "triggered": previously_triggered}
    try:
        threshold = float(rule["threshold_pct"])
        price = float(quote["current_price"])
        peak = float(quote["ath"])
    except (KeyError, ValueError, TypeError, OverflowError):
        return {"send": False, "triggered": previously_triggered}
    if (not math.isfinite(threshold) or not math.isfinite(price)
            or not math.isfinite(peak) or not -100 < threshold < 0
            or price <= 0 or peak <= 0):
        return {"send": False, "triggered": previously_triggered}

    observed = (price / peak - 1) * 100
    breached = observed <= threshold or math.isclose(
        observed, threshold, rel_tol=0, abs_tol=1e-12)
    rearmed = observed >= threshold + 1
    return {
        "send": breached and not previously_triggered,
        "triggered": breached or (previously_triggered and not rearmed),
        "direction": "drawdown",
        "threshold_pct": threshold,
        "observed_pct": observed,
        "current_price": price,
        "threshold_price": peak * (1 + threshold / 100),
        "ath": peak,
        "drawdown_pct": observed,
    }
