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

    def test_admin_lists_saved_items_and_supports_editing(self):
        page = (ROOT / "stock-monitor" / "alert-admin.html").read_text(encoding="utf-8")
        script = (ROOT / "stock-monitor" / "alert-admin.js").read_text(encoding="utf-8")
        admin = (ROOT / "scripts" / "telegram_alert_admin.py").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "stock-monitor-telegram-alerts.yml").read_text(encoding="utf-8")
        self.assertIn("Configured recipients", page)
        self.assertIn("Configured drawdown alerts", page)
        self.assertIn("falls to or below", page)
        self.assertNotIn("positive thresholds", page)
        self.assertIn('max="-0.01"', page)
        self.assertIn('makeButton("Edit"', script)
        self.assertIn('encryptRequest("list"', script)
        self.assertIn("replace_recipient_id", script)
        self.assertIn("replace_rule_id", script)
        self.assertIn("write_encrypted_response", admin)
        self.assertIn("Publish one-time encrypted admin response", workflow)
        self.assertIn("Remove one-time encrypted admin response", workflow)
        self.assertIn("Remove expired one-time encrypted admin response branches", workflow)
        self.assertIn("if: github.event_name == 'schedule'", workflow)
        self.assertNotIn("cleanupResponse", script)
        self.assertNotIn("Temporary encrypted response cleanup", script)
        self.assertIn("RSA-OAEP", script)

    def test_admin_can_send_chat_id_only_to_the_verified_telegram_account(self):
        page = (ROOT / "stock-monitor" / "alert-admin.html").read_text(encoding="utf-8")
        script = (ROOT / "stock-monitor" / "alert-admin.js").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "stock-monitor-telegram-recipient.yml").read_text(encoding="utf-8")
        verifier = (ROOT / "scripts" / "telegram_alert_recipient_check.py").read_text(encoding="utf-8")
        self.assertIn('id="sendMyChatId"', page)
        self.assertIn("revealChatId", script)
        self.assertIn("sender.get(\"username\", \"\").lower() == \"jokwanwc\"", verifier)
        self.assertIn("Your private Telegram chat ID is:", verifier)
        self.assertIn("identifier is not printed in logs", verifier)
        self.assertIn("Persist encrypted cleanup queue", workflow)

    def test_watchdog_recovers_missed_price_checks_without_duplicates(self):
        watchdog = (ROOT / ".github" / "workflows" / "stock-monitor-watchdog.yml").read_text(encoding="utf-8")
        monitor = (ROOT / ".github" / "workflows" / "stock-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("- cron: '2-57/5 * * * *'", watchdog)
        self.assertIn("- cron: '3-59/8 * * * *'", monitor)
        self.assertIn("dt.timedelta(minutes=12)", watchdog)
        self.assertIn("A stock checker is already queued or running", watchdog)
        self.assertIn('"checkerCycles": "1"', watchdog)

    def test_successful_price_checks_dispatch_alerts_without_blocking_checker(self):
        alert_workflow = (ROOT / ".github" / "workflows" / "stock-monitor-telegram-alerts.yml").read_text(encoding="utf-8")
        stock_workflow = (ROOT / ".github" / "workflows" / "stock-monitor.yml").read_text(encoding="utf-8")
        self.assertIn("inputs.operation == 'deliver'", alert_workflow)
        self.assertIn("inputs.runStartedAt", alert_workflow)
        self.assertIn('"operation": "deliver"', stock_workflow)
        self.assertIn("if: always() && (github.event_name == 'schedule' || inputs.operation == 'admin' || inputs.operation == 'deliver')", alert_workflow)
        self.assertIn("python scripts/telegram_alert_cleanup.py", alert_workflow)
        self.assertIn("- cron: '17,47 * * * *'", alert_workflow)
        self.assertIn("git add stock-monitor/alerts/private-state.enc", alert_workflow)
        self.assertIn('"runStartedAt": snapshot["last_check_completed_at"]', stock_workflow)
        self.assertIn("Stock monitor checker cycle", stock_workflow)
        self.assertIn("Telegram alerts queued for successful cycle", stock_workflow)
        self.assertIn("for attempt in range(1, 4)", stock_workflow)
        self.assertIn("time.sleep(delay)", stock_workflow)
        self.assertIn("Telegram alert dispatch failed; price refresh remains successful", stock_workflow)
        self.assertIn('if [ "$TRIGGER_EVENT" = "push" ] || [ "$TRIGGER_EVENT" = "schedule" ]; then', stock_workflow)

if __name__ == "__main__":
    unittest.main()
