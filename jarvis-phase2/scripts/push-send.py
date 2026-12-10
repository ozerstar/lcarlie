"""Send a fixed test push or notify the operator about new pending approvals."""

from __future__ import annotations

import json
import hashlib
import os
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

from pywebpush import WebPushException, webpush

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "webconsole"))
import push_store  # noqa: E402
import mobile_features  # noqa: E402
import google_workspace  # noqa: E402
import personal_planner  # noqa: E402
from datetime import datetime  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402


# 09.12.2026: yeni abone olan telefona 385 eski tarayıcı hatası + 89 eski
# WhatsApp hatası her dakika yeniden gitti (yüzlerce bildirim). Sebep: bu iki
# bildirimde yeni abone için "taban" yoktu (onaylarda vardı) ve "görüldü"
# kaydı ancak döngü bitince yazılıyordu; servis 60 sn'de öldürülünce hiç
# yazılmıyordu. Artık: yeni abone mevcut olayları görmüş sayılır, her
# gönderimden sonra kayıt yazılır, bir turda kategori başına en çok
# TUR_TAVANI bildirim gider.
TUR_TAVANI = 5


def send(subscription: dict, title: str, body: str, tag: str) -> bool:
    if push_store.test_icinde_gercek_gonderim(webpush):
        print("test ortami: gercek push gonderilmez", file=sys.stderr)
        return False
    try:
        webpush(
            subscription_info={"endpoint": subscription["endpoint"], "keys": subscription["keys"]},
            data=json.dumps({"title": title, "body": body[:150], "tag": tag}, ensure_ascii=False),
            vapid_private_key=str(push_store.PRIVATE_KEY_FILE),
            vapid_claims={"sub": "https://jarvis.lcarlie.shop"},
            ttl=3600,
            timeout=10,
        )
        push_store.record(title, body, tag)
        return True
    except WebPushException as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status in (404, 410):
            push_store.remove(subscription["endpoint"])
        print(f"push rejected: HTTP {status or 'unknown'}", file=sys.stderr)
        return False
    except Exception:  # noqa: BLE001 - bildirim hatasi gonderici dongusunu durduramaz
        print("push delivery request failed", file=sys.stderr)
        return False


def pending_approvals() -> list[dict]:
    sql = ("BEGIN; SET SESSION AUTHORIZATION human_approver; "
           "SELECT row_to_json(x) FROM (SELECT action_id,action_type,payload FROM core.ai_get_pending_actions()) x; "
           "ROLLBACK;")
    result = subprocess.run(
        ["docker", "exec", "lcarlie-postgres", "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1",
         "-U", "n8n", "-d", "n8n", "-Atc", sql],
        capture_output=True, text=True, timeout=20, check=True,
    )
    return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]


def save_seen(seen: dict, path: Path | None = None) -> None:
    path = path or push_store.SEEN_FILE
    descriptor, temporary_path = tempfile.mkstemp(prefix=".push-seen-", dir=push_store.STATE_DIR)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(seen, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def notify_new_approvals() -> None:
    subscriptions = push_store.all_subscriptions()
    if not subscriptions:
        return
    pending = pending_approvals()
    current = {str(item["action_id"]): item for item in pending}
    seen = json.loads(push_store.SEEN_FILE.read_text(encoding="utf-8")) if push_store.SEEN_FILE.exists() else {}
    for identifier, subscription in subscriptions.items():
        if identifier not in seen:
            seen[identifier] = list(current)
            continue
        delivered = set(seen[identifier])
        gonderilen = 0
        for action_id, proposal in current.items():
            if action_id in delivered or gonderilen >= TUR_TAVANI:
                continue
            reason = str((proposal.get("payload") or {}).get("reason") or "Yeni bir öneri var.")
            external = proposal.get("action_type") in {
                "WHATSAPP_SEND_TEMPLATE", "META_CAMPAIGN_CHANGE", "PRICE_CHANGE", "WIX_PUBLISH"
            }
            title = "🔴 Jarvis · Dış işlem onayı" if external else "Jarvis · Onay bekliyor"
            if send(subscription, title, f"#{action_id} · {reason}", f"approval-{action_id}"):
                delivered.add(action_id)
                gonderilen += 1
                seen[identifier] = list(delivered & set(current))
                save_seen(seen)
        seen[identifier] = list(delivered & set(current))
    save_seen(seen)


def notify_whatsapp_failures(log: Path | None = None) -> None:
    subscriptions = push_store.all_subscriptions()
    log = log or push_store.STATE_DIR.parent / "meta_webhook" / "teslimat.jsonl"
    if not subscriptions or not log.exists():
        return
    latest: dict[str, dict] = {}
    with log.open(encoding="utf-8") as handle:
        for line in deque(handle, maxlen=5000):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if str(event.get("wamid") or "").startswith("wamid."):
                latest[event["wamid"]] = event
    seen_path = push_store.STATE_DIR / "whatsapp-delivery-seen.json"
    seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.exists() else {}
    failed = {hashlib.sha256(wamid.encode()).hexdigest()[:16]: event
              for wamid, event in latest.items() if event.get("durum") == "failed"}
    for identifier, subscription in subscriptions.items():
        if identifier not in seen:
            seen[identifier] = list(failed)
            save_seen(seen, seen_path)
            continue
        delivered = set(seen.get(identifier) or [])
        gonderilen = 0
        for marker, event in failed.items():
            if marker in delivered or gonderilen >= TUR_TAVANI:
                continue
            code = str(event.get("hata_kodu") or "bilinmiyor")[:20]
            if send(subscription, "🔴 Jarvis · WhatsApp teslimatı başarısız",
                    f"Mesaj teslim edilemedi. Meta hata kodu: {code}. Jarvis kayıtlarını inceleyin.",
                    f"whatsapp-failed-{marker}"):
                delivered.add(marker)
                gonderilen += 1
                seen[identifier] = list(delivered)
                save_seen(seen, seen_path)
        seen[identifier] = list(delivered)
    save_seen(seen, seen_path)


def notify_browser_failures(folder: Path | None = None) -> None:
    """Başarısız tarayıcı işleri onay kuyruğuna girmez; sahibe buradan haber verilir."""
    subscriptions = push_store.all_subscriptions()
    folder = folder or ROOT / "state" / "tarayici"
    if not subscriptions or not folder.exists():
        return
    events = {}
    for path in sorted(folder.glob("tarayici-*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record.get("bildirim"), dict):
            events[record["slug"]] = record["bildirim"]
    seen_path = push_store.STATE_DIR / "tarayici-bildirim-seen.json"
    seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.exists() else {}
    for identifier, subscription in subscriptions.items():
        if identifier not in seen:
            seen[identifier] = list(events)
            save_seen(seen, seen_path)
            continue
        delivered = set(seen.get(identifier) or [])
        gonderilen = 0
        for slug, event in events.items():
            if slug in delivered or gonderilen >= TUR_TAVANI:
                continue
            if send(subscription, event["baslik"], event["govde"], f"browser-{slug}"):
                delivered.add(slug)
                gonderilen += 1
                seen[identifier] = list(delivered & set(events))
                save_seen(seen, seen_path)
        seen[identifier] = list(delivered & set(events))
    save_seen(seen, seen_path)


def notify_due_reminders() -> None:
    subscriptions = push_store.all_subscriptions()
    for reminder in mobile_features.due_reminders():
        targets = {identifier: subscription for identifier, subscription in subscriptions.items()
                   if subscription.get("owner") == reminder.get("user")}
        sent = set(reminder.get("sent_to") or [])
        for identifier, subscription in targets.items():
            if identifier in sent:
                continue
            if send(subscription, "Jarvis · Hatırlatıcı", reminder["text"],
                    f"reminder-{reminder['id']}-{reminder['due_at']}"):
                mobile_features.mark_sent(reminder["id"], identifier)
                sent.add(identifier)
        if targets and set(targets).issubset(sent):
            mobile_features.advance_reminder(reminder["id"], set(targets))


def notify_birthdays() -> None:
    subscriptions = push_store.all_subscriptions()
    owners = {subscription.get("owner") for subscription in subscriptions.values()}
    today = datetime.now(ZoneInfo("Europe/Istanbul")).date().isoformat()
    seen_path = push_store.STATE_DIR / "birthday-seen.json"
    seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.exists() else {}
    seen = {key: value for key, value in seen.items() if key.startswith(today + ":")}
    for owner in owners - {None, ""}:
        events = []
        try:
            events = google_workspace.birthday_events_today(owner)
        except Exception:  # noqa: BLE001 - Google hatasi diger bildirimleri engellemez
            print("birthday calendar unavailable", file=sys.stderr)
        for event in events:
            identifier = event.get("id") or event.get("summary") or "birthday"
            title = event.get("summary") or "Bugün doğum günü var"
            for subscription_id, subscription in subscriptions.items():
                if subscription.get("owner") != owner:
                    continue
                key = f"{today}:{owner}:{identifier}:{subscription_id}"
                if key not in seen and send(subscription, "Jarvis · Doğum günü", title,
                                            f"birthday-{today}-{identifier}"):
                    seen[key] = True
                    save_seen(seen, seen_path)
        for contact in mobile_features.special_days(owner, datetime.now(ZoneInfo("Europe/Istanbul")).date()):
            if any(contact["name"].casefold() in (event.get("summary") or "").casefold() for event in events):
                continue
            for subscription_id, subscription in subscriptions.items():
                if subscription.get("owner") != owner:
                    continue
                key = f"{today}:{owner}:contact-{contact['id']}:{subscription_id}"
                body = f"{contact['name']} · {contact.get('occasion') or 'Doğum günü'}"
                if key not in seen and send(subscription, "Jarvis · Özel gün", body,
                                            f"special-{today}-{contact['id']}"):
                    seen[key] = True
                    save_seen(seen, seen_path)


def notify_daily_digest(now: datetime | None = None) -> None:
    now = (now or datetime.now(ZoneInfo("Europe/Istanbul"))).astimezone(ZoneInfo("Europe/Istanbul"))
    kind = "morning" if now.hour == 8 and now.minute < 15 else "evening" if now.hour == 20 and now.minute < 15 else None
    if not kind:
        return
    today = now.date().isoformat()
    subscriptions = push_store.all_subscriptions()
    seen_path = push_store.STATE_DIR / "daily-digest-seen.json"
    seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.exists() else {}
    seen = {key: value for key, value in seen.items() if key.startswith(today + ":")}
    for owner in {row.get("owner") for row in subscriptions.values()} - {None, ""}:
        if not mobile_features.notification_settings(owner)[kind]:
            continue
        targets = [(identifier, subscription) for identifier, subscription in subscriptions.items()
                   if subscription.get("owner") == owner and f"{today}:{kind}:{identifier}" not in seen]
        if not targets:
            continue
        try:
            data = personal_planner.overview(owner, now)
        except Exception:  # noqa: BLE001 - bir kaynagin hatasi diger bildirimleri engellemez
            print("daily digest unavailable", file=sys.stderr)
            continue
        if kind == "morning":
            title = "Jarvis · Sabah planı"
            body = (f"{len(data['today_events'])} takvim, {len(data['today_reminders'])} hatırlatıcı, "
                    f"{len(data['special_days'])} özel gün, {len(data['pending'])} onay.")
        else:
            title = "Jarvis · Gün sonu"
            tomorrow = len(data["tomorrow_events"]) + len(data["tomorrow_reminders"])
            body = f"{len(data['activities'])} kişisel işlem, yarın {tomorrow} plan, {len(data['pending'])} onay."
        for identifier, subscription in targets:
            if send(subscription, title, body, f"digest-{today}-{kind}"):
                seen[f"{today}:{kind}:{identifier}"] = True
                save_seen(seen, seen_path)


def notify_ig_gunluk() -> None:
    """Gunluk Instagram paketi hazir oldugunda gunde BIR kez haber ver."""
    subscriptions = push_store.all_subscriptions()
    if not subscriptions:
        return
    sql = ("SELECT row_to_json(x) FROM (SELECT gun::text, min(urun_slug) urun, count(*) n, "
           "count(*) FILTER (WHERE denetim <> 'TEMIZ') bulgulu "
           "FROM core.ig_gonderi_plani WHERE kaynak='GUNLUK' AND gun=current_date "
           "GROUP BY gun) x;")
    result = subprocess.run(
        ["docker", "exec", "lcarlie-postgres", "psql", "-X", "-q", "-v", "ON_ERROR_STOP=1",
         "-U", "n8n", "-d", "n8n", "-Atc", sql],
        capture_output=True, text=True, timeout=20, check=False)
    satir = [json.loads(s) for s in result.stdout.splitlines() if s.strip()]
    if result.returncode or not satir:
        return
    paket = satir[0]
    seen_path = push_store.STATE_DIR / "ig-gunluk-seen.json"
    seen = json.loads(seen_path.read_text(encoding="utf-8")) if seen_path.exists() else {}
    govde = (f"{paket['urun']} için {paket['n']} içerik hazır"
             + (f", {paket['bulgulu']} tanesinde mevzuat bulgusu" if paket["bulgulu"] else "")
             + ". Katalog > Instagram Planı.")
    for identifier, subscription in subscriptions.items():
        anahtar = f"{paket['gun']}:{identifier}"
        if seen.get(anahtar):
            continue
        if send(subscription, "Jarvis · Günün Instagram paketi", govde, f"ig-gunluk-{paket['gun']}"):
            seen[anahtar] = True
    save_seen({k: v for k, v in seen.items() if k[:10] >= paket["gun"]}, seen_path)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--test":
        subscription = push_store.get(sys.argv[2])
        if not subscription or not send(subscription, "Jarvis test bildirimi",
                                        "Telefon bildirim bağlantısı hazır.", "jarvis-test"):
            raise SystemExit(1)
    elif len(sys.argv) == 1:
        notify_due_reminders()
        notify_new_approvals()
        notify_whatsapp_failures()
        notify_browser_failures()
        notify_birthdays()
        notify_daily_digest()
        notify_ig_gunluk()
    else:
        raise SystemExit(2)
