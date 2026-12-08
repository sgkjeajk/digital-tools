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

if __name__ == "__main__":
    unittest.main()
