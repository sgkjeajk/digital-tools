import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from scripts.telegram_alert_runner import has_fresh_successful_snapshot

class RunnerFreshnessTests(unittest.TestCase):
    def test_only_current_successful_refresh_runs_alerts(self):
        snapshot = {
            "last_check_status": "prices_refreshed",
            "last_check_completed_at": "2026-12-09T01:02:00Z",
        }
        self.assertTrue(has_fresh_successful_snapshot(snapshot, "2026-12-09T01:00:00Z"))
        self.assertFalse(has_fresh_successful_snapshot(snapshot, "2026-12-09T01:03:00Z"))
        self.assertFalse(has_fresh_successful_snapshot(
            dict(snapshot, last_check_status="lookup_only"), "2026-12-09T01:00:00Z"))
        self.assertFalse(has_fresh_successful_snapshot(snapshot, None))

if __name__ == "__main__":
    unittest.main()
