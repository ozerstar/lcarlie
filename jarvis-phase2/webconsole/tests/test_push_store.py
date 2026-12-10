import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import push_store  # noqa: E402


class PushStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        state = Path(self.temporary.name)
        for name, value in (
            ("STATE_DIR", state), ("SUBSCRIPTIONS_FILE", state / "push-subscriptions.json"),
            ("LOCK_FILE", state / "push-subscriptions.lock"),
        ):
            patcher = patch.object(push_store, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def subscription(self, endpoint="https://web.push.apple.com/example"):
        return {"endpoint": endpoint, "keys": {"p256dh": "a" * 87, "auth": "b" * 22}}

    def test_save_and_remove_subscription(self):
        subscription = self.subscription()
        identifier = push_store.save(subscription)
        self.assertEqual(push_store.get(identifier)["endpoint"], subscription["endpoint"])
        self.assertEqual(os.stat(push_store.SUBSCRIPTIONS_FILE).st_mode & 0o777, 0o600)
        push_store.remove(subscription["endpoint"])
        self.assertIsNone(push_store.get(identifier))

    def test_history_records_full_text_once_newest_first(self):
        push_store.record("Farmazon", "uzun metin " * 40, "eposta-analiz")
        push_store.record("Farmazon", "uzun metin " * 40, "eposta-analiz")  # ikinci abone
        push_store.record("Sipariş", "Wix 10107", "siparis-1", delivered=False)
        kayitlar = push_store.history()
        self.assertEqual([k["title"] for k in kayitlar], ["Sipariş", "Farmazon"])
        self.assertEqual(kayitlar[1]["body"], "uzun metin " * 40)
        self.assertFalse(kayitlar[0]["delivered"])

    def test_history_empty_and_record_never_raises(self):
        self.assertEqual(push_store.history(), [])
        with patch.object(push_store, "STATE_DIR", Path("/proc/yok")):
            push_store.record("x", "y", "z")

    def test_real_webpush_blocked_inside_tests(self):
        import pywebpush
        self.assertTrue(push_store.test_icinde_gercek_gonderim(pywebpush.webpush))
        from unittest.mock import MagicMock
        self.assertFalse(push_store.test_icinde_gercek_gonderim(MagicMock()))

    def test_rejects_non_push_endpoint(self):
        for endpoint in ("http://web.push.apple.com/example", "https://127.0.0.1/example",
                         "https://web.push.apple.com.evil.example/test"):
            with self.assertRaises(ValueError):
                push_store.save(self.subscription(endpoint))

    def test_rejects_invalid_keys(self):
        subscription = self.subscription()
        subscription["keys"]["auth"] = "not valid"
        with self.assertRaises(ValueError):
            push_store.save(subscription)

    def test_subscription_owner_limits_removal(self):
        subscription = self.subscription()
        identifier = push_store.save(subscription, owner="alice")
        with self.assertRaises(ValueError):
            push_store.save(subscription, owner="bob")
        push_store.remove(subscription["endpoint"], owner="bob")
        self.assertEqual(push_store.get(identifier)["owner"], "alice")
        push_store.remove(subscription["endpoint"], owner="alice")
        self.assertIsNone(push_store.get(identifier))


if __name__ == "__main__":
    unittest.main()
