import unittest
from recipient_registry import validate_recipients, route

class RegistryTests(unittest.TestCase):
    def test_routing(self):
        registry = validate_recipients([
            dict(recipient_id="a", chat_id=123, enabled="Y"),
            dict(recipient_id="b", chat_id=456, enabled="Y"),
            dict(recipient_id="c", chat_id=789, enabled="N")])
        self.assertEqual(route(dict(recipient_id="a", enabled="Y"), registry), 123)
        self.assertEqual(route(dict(recipient_id="b", enabled="Y"), registry), 456)
        self.assertIsNone(route(dict(recipient_id="c", enabled="Y"), registry))
        self.assertIsNone(route(dict(recipient_id="a", enabled="N"), registry))
        self.assertIsNone(route(dict(recipient_id="unknown", enabled="Y"), registry))
    def test_duplicate_chat(self):
        with self.assertRaises(ValueError):
            validate_recipients([dict(recipient_id="a",chat_id=123),dict(recipient_id="b",chat_id=123)])

if __name__ == "__main__":
    unittest.main()
