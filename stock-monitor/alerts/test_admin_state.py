import os
import sys
import base64
import json
import tempfile
from unittest import mock
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import telegram_alert_admin as admin
from scripts.telegram_alert_admin import upsert_recipient, upsert_rule
from private_store import load

class AdminStateTests(unittest.TestCase):
    def test_recipient_and_multi_recipient_rule_validation(self):
        state = {"recipients": [], "rules": [], "notifications": {}}
        upsert_recipient(state, {"recipient_id": "one", "chat_id": 101, "enabled": "Y"})
        upsert_recipient(state, {"recipient_id": "two", "chat_id": 202, "enabled": "Y"})
        upsert_rule(state, {
            "rule_id": "dbs", "ticker": "d05.si", "threshold_pct": -8,
            "recipient_ids": ["one", "two"], "enabled": "Y",
        })
        self.assertEqual(state["rules"][0]["ticker"], "D05.SI")
        self.assertEqual(state["rules"][0]["recipient_ids"], ["one", "two"])
        with self.assertRaises(ValueError):
            upsert_recipient(state, {"recipient_id": "three", "chat_id": 101, "enabled": "Y"})
        with self.assertRaises(ValueError):
            upsert_rule(state, {
                "rule_id": "bad", "ticker": "D05.SI", "threshold_pct": 0,
                "recipient_ids": ["one"], "enabled": "Y",
            })

    def test_encrypted_admin_request_is_persisted_only_as_ciphertext(self):
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_der = private.private_bytes(encoding=serialization.Encoding.DER, format=serialization.PrivateFormat.PKCS8, encryption_algorithm=serialization.NoEncryption())
        request = {"operation": "recipient", "data": {"recipient_id": "test-user", "chat_id": 987654321, "enabled": "Y"}}
        aes_key = os.urandom(32)
        iv = os.urandom(12)
        ciphertext = AESGCM(aes_key).encrypt(iv, json.dumps(request).encode("utf-8"), None)
        wrapped_key = private.public_key().encrypt(aes_key, padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
        envelope = {"key": base64.b64encode(wrapped_key).decode("ascii"),
                    "iv": base64.b64encode(iv).decode("ascii"),
                    "data": base64.b64encode(ciphertext).decode("ascii")}
        payload = base64.b64encode(json.dumps(envelope).encode("utf-8")).decode("ascii")
        names = ("ALERT_ADMIN_PAYLOAD", "STOCK_MONITOR_ADMIN_RSA_PRIVATE_KEY", "STOCK_MONITOR_STATE_KEY")
        prior = {name: os.environ.get(name) for name in names}
        os.environ["ALERT_ADMIN_PAYLOAD"] = payload
        os.environ["STOCK_MONITOR_ADMIN_RSA_PRIVATE_KEY"] = base64.b64encode(private_der).decode("ascii")
        os.environ["STOCK_MONITOR_STATE_KEY"] = Fernet.generate_key().decode("ascii")
        try:
            with tempfile.TemporaryDirectory() as directory:
                path = os.path.join(directory, "private-state.enc")
                with mock.patch.object(admin, "STATE_PATH", path):
                    admin.apply()
                with open(path, "rb") as source:
                    encrypted_file = source.read()
                self.assertNotIn(b"test-user", encrypted_file)
                self.assertNotIn(b"987654321", encrypted_file)
                self.assertEqual(load(path)["recipients"][0]["chat_id"], 987654321)
        finally:
            for name, value in prior.items():
                if value is None: os.environ.pop(name, None)
                else: os.environ[name] = value


    def test_username_lookup_accepts_recent_start_message(self):
        from io import BytesIO
        now = 1800000000
        responses = [
            BytesIO(json.dumps({"ok": True, "result": {"url": ""}}).encode()),
            BytesIO(json.dumps({"ok": True, "result": [{
                "message": {"date": now - 60, "from": {"username": "Asycas"},
                            "chat": {"type": "private", "id": 456}}
            }]}).encode()),
        ]
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token"}):
            with mock.patch("urllib.request.urlopen", side_effect=responses):
                with mock.patch.object(admin.time, "time", return_value=now):
                    self.assertEqual(admin.find_chat_id("@asycas", now), 456)

    def test_username_lookup_explains_webhook_conflict(self):
        from io import BytesIO
        response = BytesIO(json.dumps({"ok": True, "result": {"url": "https://example.test/hook"}}).encode())
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token"}):
            with mock.patch("urllib.request.urlopen", return_value=response):
                with self.assertRaisesRegex(ValueError, "uses a webhook"):
                    admin.find_chat_id("asycas", 1800000000)

if __name__ == "__main__":
    unittest.main()
