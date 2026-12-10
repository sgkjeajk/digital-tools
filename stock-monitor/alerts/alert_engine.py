"""Pure alert evaluation; no network or repository writes."""
import math


def evaluate(rule, quote, previously_triggered=False):
    """Evaluate signed alert thresholds with one percentage point rearm hysteresis."""
    if rule.get("enabled") != "Y" or rule.get("ticker") != quote.get("ticker"):
        return {"send": False, "triggered": previously_triggered}
    if quote.get("refresh_error"):
        return {"send": False, "triggered": previously_triggered}
    try:
        threshold = float(rule["threshold_pct"])
        price = float(quote["current_price"])
    except (KeyError, ValueError, TypeError, OverflowError):
        return {"send": False, "triggered": previously_triggered}
    if not math.isfinite(threshold) or not math.isfinite(price) or not -100 < threshold < 100 or threshold == 0 or price <= 0:
        return {"send": False, "triggered": previously_triggered}

    if threshold < 0:
        try:
            peak = float(quote["ath"])
        except (KeyError, ValueError, TypeError, OverflowError):
            return {"send": False, "triggered": previously_triggered}
        if not math.isfinite(peak) or peak <= 0:
            return {"send": False, "triggered": previously_triggered}
        observed = (price / peak - 1) * 100
        breached = observed <= threshold or math.isclose(observed, threshold, rel_tol=0, abs_tol=1e-12)
        rearmed = observed >= threshold + 1
        extra = {"threshold_price": peak * (1 + threshold / 100), "ath": peak,
                 "drawdown_pct": observed}
        direction = "drawdown"
    else:
        try:
            observed = float(quote["current_pct_change"])
        except (KeyError, ValueError, TypeError, OverflowError):
            return {"send": False, "triggered": previously_triggered}
        if not math.isfinite(observed):
            return {"send": False, "triggered": previously_triggered}
        breached = observed >= threshold or math.isclose(observed, threshold, rel_tol=0, abs_tol=1e-12)
        rearmed = observed <= threshold - 1
        extra = {"current_pct_change": observed}
        direction = "gain"

    return {"send": breached and not previously_triggered,
            "triggered": breached or (previously_triggered and not rearmed),
            "direction": direction, "threshold_pct": threshold, "observed_pct": observed,
            "current_price": price, **extra}
