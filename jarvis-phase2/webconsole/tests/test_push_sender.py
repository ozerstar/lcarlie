import importlib.util
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "webconsole"))
import push_store  # noqa: E402
import mobile_features  # noqa: E402
import personal_planner  # noqa: E402
import google_workspace  # noqa: E402

spec = importlib.util.spec_from_file_location("push_send", ROOT / "scripts" / "push-send.py")
push_send = importlib.util.module_from_spec(spec)
spec.loader.exec_module(push_send)


class PushSenderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        state = Path(self.temporary.name)
        for name, value in (
            ("STATE_DIR", state), ("SUBSCRIPTIONS_FILE", state / "push-subscriptions.json"),
            ("SEEN_FILE", state / "push-seen.json"), ("LOCK_FILE", state / "push-subscriptions.lock"),
        ):
            patcher = patch.object(push_store, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_whatsapp_failure_push_only_once(self):
        import json
        subscription = {"endpoint": "https://web.push.apple.com/example",
                        "keys": {"p256dh": "a" * 87, "auth": "b" * 22}}
        push_store.save(subscription, owner="alice")
        log = push_store.STATE_DIR / "meta_webhook" / "teslimat.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({"wamid": "wamid.eski", "durum": "failed",
                                   "hata_kodu": "999"}) + "\n", encoding="utf-8")
        with patch.object(push_send, "send", return_value=True) as sender:
            push_send.notify_whatsapp_failures(log)          # yeni abone: eskiler taban
            sender.assert_not_called()
            with log.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"wamid": "wamid.test", "durum": "failed",
                                         "hata_kodu": "131026"}) + "\n")
            push_send.notify_whatsapp_failures(log)
            push_send.notify_whatsapp_failures(log)
        sender.assert_called_once()
        self.assertIn("131026", sender.call_args.args[2])

    def test_browser_failures_baseline_and_per_run_cap(self):
        import json
        push_store.save({"endpoint": "https://web.push.apple.com/example",
                         "keys": {"p256dh": "a" * 87, "auth": "b" * 22}}, owner="alice")
        folder = push_store.STATE_DIR / "tarayici"
        folder.mkdir()

        def olay(slug):
            (folder / f"tarayici-{slug}.json").write_text(json.dumps(
                {"slug": slug, "bildirim": {"baslik": "b", "govde": slug}}), encoding="utf-8")
        for i in range(300):                                   # 09.12: 385 eski olay her dakika gitti
            olay(f"eski-{i}")
        with patch.object(push_send, "send", return_value=True) as sender:
            push_send.notify_browser_failures(folder)
            sender.assert_not_called()
            for i in range(8):
                olay(f"yeni-{i}")
            push_send.notify_browser_failures(folder)
            self.assertEqual(sender.call_count, push_send.TUR_TAVANI)
            push_send.notify_browser_failures(folder)
            push_send.notify_browser_failures(folder)
        self.assertEqual(sender.call_count, 8)

    def test_existing_approvals_are_baseline_and_new_ones_send_once(self):
        push_store.save({"endpoint": "https://web.push.apple.com/example",
                         "keys": {"p256dh": "a" * 87, "auth": "b" * 22}})
        first = {"action_id": 108, "payload": {"reason": "Existing approval"}}
        second = {"action_id": 109, "payload": {"reason": "New approval"}}
        with patch.object(push_send, "pending_approvals", side_effect=[[first], [first, second], [first, second]]), \
             patch.object(push_send, "send", return_value=True) as sender:
            push_send.notify_new_approvals()
            sender.assert_not_called()
            push_send.notify_new_approvals()
            sender.assert_called_once()
            self.assertIn("#109", sender.call_args.args[2])
            push_send.notify_new_approvals()
            sender.assert_called_once()

    def test_external_approval_uses_red_push_title(self):
        push_store.save({"endpoint": "https://web.push.apple.com/example",
                         "keys": {"p256dh": "a" * 87, "auth": "b" * 22}})
        proposal = {"action_id": 110, "action_type": "WHATSAPP_SEND_TEMPLATE",
                    "payload": {"reason": "Approval needed"}}
        with patch.object(push_send, "pending_approvals", side_effect=[[], [proposal]]), \
             patch.object(push_send, "send", return_value=True) as sender:
            push_send.notify_new_approvals()
            push_send.notify_new_approvals()
        self.assertTrue(sender.call_args.args[1].startswith("🔴"))

    def test_personal_reminder_only_reaches_owner_once(self):
        subscription = {"endpoint": "https://web.push.apple.com/example",
                        "keys": {"p256dh": "a" * 87, "auth": "b" * 22}}
        push_store.save(subscription, owner="alice")
        reminder = {"id": "one", "user": "alice", "text": "Su iç", "due_at": "2026-01-01T00:00:00+00:00", "sent_to": []}
        other = {**reminder, "id": "two", "user": "bob"}
        with patch.object(mobile_features, "due_reminders", return_value=[reminder, other]), \
             patch.object(mobile_features, "mark_sent", side_effect=lambda identifier, sub: reminder["sent_to"].append(sub)), \
             patch.object(push_send, "send", return_value=True) as sender:
            push_send.notify_due_reminders()
            push_send.notify_due_reminders()
        sender.assert_called_once()
        self.assertEqual(sender.call_args.args[2], "Su iç")

    def test_birthday_notification_only_reaches_owner_once(self):
        subscription = {"endpoint": "https://web.push.apple.com/example",
                        "keys": {"p256dh": "a" * 87, "auth": "b" * 22}}
        push_store.save(subscription, owner="alice")
        with patch.object(google_workspace, "birthday_events_today",
                          return_value=[{"id": "birthday-1", "summary": "Deneme doğum günü"}]), \
             patch.object(push_send, "send", return_value=True) as sender:
            push_send.notify_birthdays()
            push_send.notify_birthdays()
        sender.assert_called_once()
        self.assertEqual(sender.call_args.args[1], "Jarvis · Doğum günü")

    def test_special_day_notification_only_reaches_owner_once(self):
        subscription = {"endpoint": "https://web.push.apple.com/example",
                        "keys": {"p256dh": "a" * 87, "auth": "b" * 22}}
        push_store.save(subscription, owner="alice")
        today = datetime.now(ZoneInfo("Europe/Istanbul")).strftime("%d.%m")
        with patch.object(mobile_features, "STATE", push_store.STATE_DIR / "mobile"), \
             patch.object(google_workspace, "birthday_events_today", return_value=[]), \
             patch.object(push_send, "send", return_value=True) as sender:
            mobile_features.save_contact("alice", "Talha", "Yakın", special_day=today)
            push_send.notify_birthdays()
            push_send.notify_birthdays()
        sender.assert_called_once()
        self.assertEqual(sender.call_args.args[1], "Jarvis · Özel gün")

    def test_daily_digest_is_owner_scoped_and_deduplicated(self):
        subscription = {"endpoint": "https://web.push.apple.com/example",
                        "keys": {"p256dh": "a" * 87, "auth": "b" * 22}}
        push_store.save(subscription, owner="alice")
        now = datetime(2026, 10, 15, 8, 2, tzinfo=ZoneInfo("Europe/Istanbul"))
        summary = {"today_events": [], "today_reminders": [], "special_days": [],
                   "pending": [], "activities": [], "tomorrow_events": [], "tomorrow_reminders": []}
        with patch.object(mobile_features, "notification_settings", return_value={"morning": True, "evening": True}), \
             patch.object(personal_planner, "overview", return_value=summary), \
             patch.object(push_send, "send", return_value=True) as sender:
            push_send.notify_daily_digest(now)
            push_send.notify_daily_digest(now)
        sender.assert_called_once()
        self.assertEqual(sender.call_args.args[1], "Jarvis · Sabah planı")


if __name__ == "__main__":
    unittest.main()
