"""Self-restarting Stock Monitor checks and stale-run recovery using the built-in GitHub token."""
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from market_service import read_config, validate

STALE_MINUTES = 12
API = "https://api.github.com"


def parse_time(value):
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else None
    except (TypeError, ValueError):
        return None


def checker_settings(config):
    checker = config.get("priceChecker", {})
    categories = checker.get("categories", {})
    enabled_tickers = [
        row for row in config.get("instruments", [])
        if row.get("enabled")
        and categories.get(row.get("type"), True)
    ]
    enabled = checker.get("enabled", True) and bool(enabled_tickers)
    try:
        interval = int(checker.get("intervalMinutes", 8))
    except (TypeError, ValueError):
        interval = 8
    try:
        maximum = int(checker.get("maxActiveCheckers", 3))
    except (TypeError, ValueError):
        maximum = 3
    return {
        "enabled": bool(enabled),
        "interval_minutes": max(1, min(interval, 60)),
        "max_active": max(1, min(maximum, 10)),
    }


def last_successful_refresh(snapshot):
    stamp = snapshot.get("last_successful_price_refresh_at")
    if stamp:
        return parse_time(stamp)
    if snapshot.get("last_check_status") == "prices_refreshed":
        return parse_time(snapshot.get("last_check_completed_at"))
    return None


def snapshot_age_minutes(snapshot, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    stamp = last_successful_refresh(snapshot)
    if stamp is None:
        return None
    age = (now - stamp).total_seconds() / 60
    return max(0.0, age) if age >= 0 else None


def _headers():
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
    }


def api_request(method, url, body=None, attempts=3):
    payload = None if body is None else json.dumps(body).encode("utf-8")
    last_error = None
    for attempt in range(attempts):
        request = urllib.request.Request(
            url, data=payload, headers=_headers(), method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")
            if error.code not in (429, 500, 502, 503, 504) or attempt + 1 == attempts:
                raise RuntimeError("GitHub API %s failed (%s): %s" %
                                   (method, error.code, detail)) from None
            last_error = error
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if attempt + 1 == attempts:
                raise RuntimeError("GitHub API %s failed (%s)." %
                                   (method, type(error).__name__)) from None
            last_error = error
        time.sleep(2 ** attempt)
    raise RuntimeError("GitHub API request failed.") from last_error


def workflow_url(repo, workflow_file):
    return "%s/repos/%s/actions/workflows/%s" % (API, repo, workflow_file)


def list_active_runs(repo, workflow_file):
    base = workflow_url(repo, workflow_file) + "/runs"
    unique = {}
    for status in ("queued", "in_progress"):
        result = api_request("GET", base + "?status=%s&per_page=100" % status)
        for run in result.get("workflow_runs", []):
            if not str(run.get("display_title", "")).lower().startswith("stock monitor lookup"):
                unique[run["id"]] = run
    return list(unique.values())


def run_health(repo, run, now=None, successful_age_minutes=None):
    """Return health using runner activity and recent successful price data."""
    now = now or dt.datetime.now(dt.timezone.utc)
    status = run.get("status")
    created = parse_time(run.get("created_at"))
    if status == "queued":
        age = (now - created).total_seconds() / 60 if created else STALE_MINUTES + 1
        return age <= STALE_MINUTES, "queued %.1f minutes" % age

    if status != "in_progress":
        return False, "not active"

    jobs_url = "%s/repos/%s/actions/runs/%s/jobs?per_page=100" % (
        API, os.environ["REPO"], run["id"]
    )
    jobs = api_request("GET", jobs_url).get("jobs", [])
    activity = [parse_time(run.get("updated_at"))]
    for job in jobs:
        if job.get("status") == "in_progress":
            activity.append(parse_time(job.get("started_at")))
            for step in job.get("steps", []):
                if step.get("status") == "in_progress":
                    activity.append(parse_time(step.get("started_at")))
        elif job.get("status") == "queued":
            activity.append(parse_time(job.get("started_at")))
    activity = [stamp for stamp in activity if stamp is not None]
    if not activity:
        activity = [parse_time(run.get("updated_at")) or parse_time(run.get("run_started_at"))]
    activity = [stamp for stamp in activity if stamp is not None]
    if not activity:
        return False, "no runner activity timestamp"
    latest = max(activity)
    age = (now - latest).total_seconds() / 60
    if age <= STALE_MINUTES:
        return True, "runner/step activity %.1f minutes ago" % age
    if successful_age_minutes is not None and successful_age_minutes < STALE_MINUTES:
        return True, "successful price refresh %.1f minutes ago" % successful_age_minutes
    return False, "runner/step activity %.1f minutes ago" % age


def cancel_and_confirm(repo, run_id, timeout=20):
    url = "%s/repos/%s/actions/runs/%s/cancel" % (API, repo, run_id)
    api_request("POST", url, {})
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = api_request("GET", "%s/repos/%s/actions/runs/%s" % (API, repo, run_id))
        if run.get("status") not in ("queued", "in_progress"):
            return True
        time.sleep(2)
    return False


def dispatch_checker(repo, ref, request_id, not_before=None):
    url = workflow_url(repo, "stock-monitor.yml") + "/dispatches"
    inputs = {
        "lookupTicker": "",
        "requestId": request_id,
        "checkerCycles": "1",
        "continuous": "true",
        "refreshATH": "false",
    }
    if not_before:
        inputs["notBefore"] = not_before.astimezone(dt.timezone.utc).isoformat()
    api_request("POST", url, {"ref": ref, "inputs": inputs})


def wait_until_not_before():
    not_before = parse_time(os.environ.get("NOT_BEFORE"))
    if not_before is None:
        print("No cycle delay was requested.")
        return
    seconds = max(0, (not_before - dt.datetime.now(dt.timezone.utc)).total_seconds())
    if seconds:
        print("Waiting %.0f seconds to honor the configured checker interval." % seconds)
        time.sleep(seconds)
    else:
        print("The scheduled cycle time has already arrived.")


def recent_request(repo, workflow_file, request_id, within_minutes=12):
    """Avoid re-queuing an identical recovery or health operation."""
    result = api_request("GET", workflow_url(repo, workflow_file) +
                         "/runs?per_page=100")
    now = dt.datetime.now(dt.timezone.utc)
    for run in result.get("workflow_runs", []):
        if request_id not in str(run.get("display_title", "")):
            continue
        created = parse_time(run.get("created_at"))
        if created and (now - created).total_seconds() < within_minutes * 60:
            if run.get("status") in ("queued", "in_progress"):
                return True
            if run.get("conclusion") == "success":
                return True
            updated = parse_time(run.get("updated_at"))
            if updated and (now - updated).total_seconds() < within_minutes * 60:
                return True
    return False


def dispatch_health(repo, ref, request_id):
    workflow = "stock-monitor-telegram-alerts.yml"
    if recent_request(repo, workflow, request_id):
        print("The matching Telegram health check is already queued or completed.")
        return
    api_request("POST", workflow_url(repo, workflow) + "/dispatches", {
        "ref": ref,
        "inputs": {"operation": "health", "requestId": request_id},
    })
    print("Telegram system-health check queued: " + request_id)


def _request_id(prefix):
    return prefix + "-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d%H%M%S")


def chain_next():
    repo = os.environ["REPO"]
    this_run = int(os.environ["RUN_ID"])
    ref = os.environ.get("GITHUB_REF_NAME", "main")
    config = validate(read_config())
    settings = checker_settings(config)
    if not settings["enabled"]:
        print("Continuous checker stopped because Admin has disabled all price categories.")
        return
    active = [run for run in list_active_runs(repo, "stock-monitor.yml")
              if int(run["id"]) != this_run]
    try:
        with open("market-data.json", encoding="utf-8") as source:
            snapshot = json.load(source)
    except (OSError, ValueError):
        snapshot = {}
    current_age = snapshot_age_minutes(snapshot)
    if current_age is None:
        current_age = float("inf")
    if current_age >= STALE_MINUTES:
        incident = last_successful_refresh(snapshot)
        incident_key = incident.strftime("%Y%m%d%H%M%S") if incident else "no-success"
        stage = "start" if current_age < 20 else ("warning" if current_age < 30 else "escalation")
        try:
            dispatch_health(repo, ref, "health-%s-%s" % (stage, incident_key))
        except Exception as error:
            print("System-health Telegram dispatch could not be queued (%s)." %
                  type(error).__name__)
    stale = []
    healthy = []
    for run in active:
        ok, reason = run_health(repo, run, successful_age_minutes=current_age)
        print("Other checker %s: %s (%s)." % (run["id"], "healthy" if ok else "stalled", reason))
        (healthy if ok else stale).append(run)
    if healthy:
        print("A healthy checker already owns the next cycle; no duplicate queued.")
        return
    for run in stale:
        if not cancel_and_confirm(repo, run["id"]):
            print("Stalled run %s did not stop; leaving recovery to the Watchdog." % run["id"])
            return
    if len(healthy) >= settings["max_active"]:
        print("Admin maxActiveCheckers limit reached; no next cycle queued.")
        return
    started = parse_time(os.environ.get("RUN_STARTED_AT"))
    if started is None:
        try:
            current_run = api_request(
                "GET", "%s/repos/%s/actions/runs/%s" % (API, repo, this_run)
            )
            started = parse_time(
                current_run.get("run_started_at") or current_run.get("created_at")
            )
        except Exception as error:
            print("Could not read the current run start time (%s)." %
                  type(error).__name__)
    if started is None:
        started = dt.datetime.now(dt.timezone.utc)
    not_before = started + dt.timedelta(minutes=settings["interval_minutes"])
    dispatch_checker(repo, ref, _request_id("chain"), not_before)
    print("One next checker cycle was queued for %s (%d-minute Admin interval)." %
          (not_before.isoformat(), settings["interval_minutes"]))


def watchdog():
    repo = os.environ["REPO"]
    ref = os.environ.get("GITHUB_REF_NAME", "main")
    config = validate(read_config())
    settings = checker_settings(config)
    if not settings["enabled"]:
        print("Watchdog idle because Admin has disabled all price categories.")
        return

    with open("market-data.json", encoding="utf-8") as source:
        snapshot = json.load(source)
    age = snapshot_age_minutes(snapshot)
    if age is None:
        age = float("inf")
    print("Last successful price refresh age: %s minutes." %
          ("unknown" if age == float("inf") else "%.1f" % age))

    if age >= STALE_MINUTES:
        incident = last_successful_refresh(snapshot)
        incident_key = incident.strftime("%Y%m%d%H%M%S") if incident else "no-success"
        stage = "start" if age < 20 else ("warning" if age < 30 else "escalation")
        health_id = "health-%s-%s" % (stage, incident_key)
        try:
            dispatch_health(repo, ref, health_id)
        except Exception as error:
            print("System-health Telegram dispatch could not be queued (%s)." %
                  type(error).__name__)

    if age < STALE_MINUTES:
        print("Snapshot is within the 12-minute recovery threshold.")
        return

    active = list_active_runs(repo, "stock-monitor.yml")
    healthy = []
    stalled = []
    for run in active:
        ok, reason = run_health(repo, run, successful_age_minutes=age)
        print("Checker %s: %s (%s)." %
              (run["id"], "healthy" if ok else "stalled", reason))
        (healthy if ok else stalled).append(run)
    if healthy:
        print("A healthy checker is running; no recovery cycle dispatched.")
        return

    for run in stalled:
        if not cancel_and_confirm(repo, run["id"]):
            print("Stalled run %s has not stopped; retrying on the next Watchdog tick." %
                  run["id"])
            return

    recovery_id = "watchdog-recovery-" + (
        last_successful_refresh(snapshot).strftime("%Y%m%d%H%M%S")
        if last_successful_refresh(snapshot) else "no-success"
    )
    if recent_request(repo, "stock-monitor.yml", recovery_id, within_minutes=5):
        print("A recovery checker was already dispatched for this stale snapshot.")
        return
    if len(healthy) >= settings["max_active"]:
        print("Admin maxActiveCheckers limit reached; no recovery cycle dispatched.")
        return
    dispatch_checker(repo, ref, recovery_id + "-" + _request_id("retry"))
    print("Dispatched a one-cycle recovery check because the snapshot is stale.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("chain", "watchdog", "wait"):
        raise SystemExit("Usage: stock_monitor_recovery.py chain|watchdog|wait")
    if sys.argv[1] == "chain":
        chain_next()
    elif sys.argv[1] == "watchdog":
        watchdog()
    else:
        wait_until_not_before()
