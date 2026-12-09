import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class AdminPageContractTests(unittest.TestCase):
    def test_page_is_linked_and_keeps_auth_token_in_memory(self):
        monitor = (ROOT / "stock-monitor" / "index.html").read_text(encoding="utf-8")
        page = (ROOT / "stock-monitor" / "alert-admin.html").read_text(encoding="utf-8")
        script = (ROOT / "stock-monitor" / "alert-admin.js").read_text(encoding="utf-8")
        self.assertIn('href="alert-admin.html"', monitor)
        self.assertIn("script-src", page)
        self.assertIn("crypto.subtle.encrypt", script)
        self.assertIn('Authorization:"Bearer "+token', script)
        self.assertNotIn("localStorage", script)
        self.assertNotIn("sessionStorage", script)
        self.assertIn("stock-monitor-telegram-alerts.yml", script)
        self.assertIn('operation:"admin"', script)

    def test_successful_price_checks_dispatch_alerts_without_blocking_checker(self):
        alert_workflow = (ROOT / ".github" / "workflows" / "stock-monitor-telegram-alerts.yml").read_text(encoding="utf-8")
        stock_workflow = (ROOT / ".github" / "workflows" / "stock-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("inputs.operation == 'deliver'", alert_workflow)
        self.assertIn("inputs.runStartedAt", alert_workflow)
        self.assertIn('"operation": "deliver"', stock_workflow)
        self.assertIn('"runStartedAt": os.environ["RUN_STARTED_AT"]', stock_workflow)
        checker = stock_workflow.index("name: Retrieve verified market data or metadata")
        dispatch = stock_workflow.index("name: Dispatch Telegram alerts after a successful price check")
        self.assertGreater(dispatch, checker)
        self.assertIn("continue-on-error: true", stock_workflow[dispatch:])
        self.assertIn("github.event_name == 'push'", stock_workflow[dispatch:])

if __name__ == "__main__":
    unittest.main()
