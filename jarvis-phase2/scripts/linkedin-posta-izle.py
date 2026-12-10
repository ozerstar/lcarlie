#!/usr/bin/env python3
"""info@ kutusuna LinkedIn / Microsoft'tan gelen postayı sahibe bildirir.

10.12.2026 sahip: "info@ gelmedi ... geldiyse hallet ben göremiyorum" / "et".
LinkedIn Community Management API başvurusunun doğrulama ve sonuç postaları
info@lcarlie.com.tr'ye (Yandex) gelir; sahip bu kutuyu telefonda görmüyor.
Her yeni posta telefona bildirim olarak gider; tam metin panelde 🔔 Bildirimler
listesinde okunur (push_store geçmişi 4000 karaktere kadar tutar).

🔴 Kutu YALNIZ okunur (readonly + BODY.PEEK): okunmadı işareti değişmez.
🔴 İlk koşu taban alır: o ana kadar gelenler bildirilmez (sahip zaten biliyor).
🔴 Yandex komut ortasında bağlantıyı kesebiliyor; koşu düşerse sonraki koşu dener.
"""
from __future__ import annotations

import datetime as dt
import email
import email.header
import hashlib
import importlib.util
import json
import os
import pathlib
import sys

KOK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "webconsole"))

DURUM = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "linkedin-posta-izle.json"
KIMDEN = ("linkedin.com", "microsoft.com")
KUTULAR = ("INBOX", "Spam")
GUN = 7


def _ea():
    spec = importlib.util.spec_from_file_location("eposta_analiz", str(KOK / "scripts" / "eposta-analiz.py"))
    modul = importlib.util.module_from_spec(spec)
    argv, sys.argv = sys.argv, [sys.argv[0]]
    try:
        spec.loader.exec_module(modul)
    finally:
        sys.argv = argv
    return modul


def _cozumle(deger: str) -> str:
    return str(email.header.make_header(email.header.decode_header(deger or "")))


def postalar(ea) -> list[dict]:
    m = ea.IMAP4v4("imap.yandex.com", 993, timeout=45)
    m.login(*ea.kimlik())
    gun = (dt.date.today() - dt.timedelta(days=GUN)).strftime("%d-%b-%Y")
    cikti = []
    try:
        for kutu in KUTULAR:
            if m.select(kutu, readonly=True)[0] != "OK":
                continue
            for kimden in KIMDEN:
                typ, d = m.search(None, '(SINCE %s FROM "%s")' % (gun, kimden))
                for num in (d[0].split() if d and d[0] else []):
                    typ, h = m.fetch(num, "(BODY.PEEK[])")
                    msj = email.message_from_bytes(h[0][1])
                    cikti.append({"kimlik": msj.get("Message-ID") or "%s:%s" % (kutu, num.decode()),
                                  "kutu": kutu, "kimden": _cozumle(msj.get("From")),
                                  "konu": _cozumle(msj.get("Subject")),
                                  "metin": " ".join(ea.govde_metni(msj).split())})
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001
            pass
    return cikti


def main() -> int:
    ea = _ea()
    try:
        gelen = postalar(ea)
    except Exception as hata:  # noqa: BLE001 - Yandex kopması; sonraki koşu dener
        print("IMAP okunamadı: %s" % str(hata)[:120])
        return 0
    ilk = not DURUM.exists()
    gorulen = set(json.loads(DURUM.read_text(encoding="utf-8"))) if not ilk else set()
    yeni = [p for p in gelen if p["kimlik"] not in gorulen]
    if ilk:
        print("taban alındı: %d posta" % len(yeni))
    else:
        from jarvis import haberci
        for p in yeni:
            kutu = " (SPAM klasöründe)" if p["kutu"] == "Spam" else ""
            govde = "%s%s · %s\n\n%s" % (p["kimden"], kutu, p["konu"], p["metin"][:3500])
            try:
                haberci.push_gonder("info@ · " + p["konu"][:80], govde,
                                    "li-posta-" + hashlib.sha1(p["kimlik"].encode()).hexdigest()[:10])
                print("bildirildi: %s" % p["konu"][:80])
            except Exception as hata:  # noqa: BLE001
                print("bildirilemedi: %s" % str(hata)[:80])
                continue
            gorulen.add(p["kimlik"])
    if ilk:
        gorulen |= {p["kimlik"] for p in gelen}
    DURUM.parent.mkdir(parents=True, exist_ok=True)
    DURUM.write_text(json.dumps(sorted(gorulen)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
