import datetime as dt
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from stock_monitor_recovery import checker_settings, run_health, snapshot_age_minutes


class RecoveryPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 11, 1, 0, tzinfo=dt.timezone.utc)
        self.config = {
            "priceChecker": {
                "enabled": True,
                "intervalMinutes": 6,
                "maxActiveCheckers": 3,
                "categories": {"ETF": True, "Stock": False, "Fund": False},
            },
            "instruments": [
                {"ticker": "ETF1", "type": "ETF", "enabled": True},
                {"ticker": "FUND1", "type": "Fund", "enabled": True},
            ],
        }

    def test_checker_uses_admin_interval_categories_and_capacity(self):
        self.assertEqual(checker_settings(self.config), {
            "enabled": True, "interval_minutes": 6, "max_active": 3,
        })
        disabled = dict(self.config)
        disabled["priceChecker"] = dict(
            self.config["priceChecker"], enabled=False)
        self.assertFalse(checker_settings(disabled)["enabled"])
        no_category = dict(self.config)
        no_category["priceChecker"] = dict(
            self.config["priceChecker"],
            categories={"ETF": False, "Stock": False, "Fund": False},
        )
        self.assertFalse(checker_settings(no_category)["enabled"])

    def test_staleness_uses_last_successful_refresh_not_last_attempt(self):
        snapshot = {
            "last_check_status": "skipped_recent_prices_fresh",
            "last_check_completed_at": "2026-12-11T00:59:00Z",
            "last_successful_price_refresh_at": "2026-12-11T00:45:00Z",
        }
        self.assertEqual(snapshot_age_minutes(snapshot, self.now), 15)
        self.assertIsNone(snapshot_age_minutes(
            {"last_check_status": "failed",
             "last_check_completed_at": "2026-12-11T00:59:00Z"}, self.now))

    def test_recently_queued_checker_is_healthy(self):
        run = {
            "id": 77, "status": "queued",
            "created_at": (self.now - dt.timedelta(minutes=4)).isoformat(),
        }
        self.assertTrue(run_health("repo", run, self.now)[0])
        old = dict(run, created_at=(self.now - dt.timedelta(minutes=13)).isoformat())
        self.assertFalse(run_health("repo", old, self.now)[0])

    def test_runner_step_activity_distinguishes_stalled_jobs(self):
        old_repo = os.environ.get("REPO")
        os.environ["REPO"] = "owner/repo"
        try:
            for age, expected in ((4, True), (14, False)):
                started = (self.now - dt.timedelta(minutes=age)).isoformat()
                run = {
                    "id": 77, "status": "in_progress",
                    "updated_at": started, "run_started_at": started,
                }
                jobs = {"jobs": [{
                    "status": "in_progress",
                    "started_at": started,
                    "steps": [{"status": "in_progress", "started_at": started}],
                }]}
                with mock.patch("stock_monitor_recovery.api_request", return_value=jobs):
                    self.assertEqual(run_health("owner/repo", run, self.now)[0], expected)
        finally:
            if old_repo is None:
                os.environ.pop("REPO", None)
            else:
                os.environ["REPO"] = old_repo


if __name__ == "__main__":
    unittest.main()
