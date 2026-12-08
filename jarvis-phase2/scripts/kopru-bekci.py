#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Chrome köprüsü bekçisi: köprü bozulunca sahibe Web Push gönderir.

07.12.2026 22:08 - 08.12.2026 22:55 arası PC-1 işçisi hiçbir işi alamadı
(SSH ayar dosyasının izinleri bozulmuştu, sonra IP değişti). 24 saat boyunca
panel sohbeti cevapsız kaldı, işler sessizce ücretli API'ye düştü ve kimse
haber almadı: alarm.sh olayı log'a yazıyor ama e-posta hiç kurulmamış
(MSMTPRC_YOK), yani alarm sahibe ULAŞMIYOR.

Bu betik her 5 dakikada bir dört şeyi ölçer ve yalnız DURUM DEĞİŞİNCE
bildirir (yeni sorun -> push, sorun geçti -> "düzeldi" push):
  nabiz   bir Chrome işçisi (pc1-chrome / sunucu-chrome) 15 dk'dır sessiz
  giris   son 2 saatte bir iş "giriş/doğrulama" yüzünden insan bekliyor
  kota    son 2 saatte "usage limit" görüldü
  kuyruk  20 dk'dan eski, hâlâ BEKLIYOR olan iş var
Her olay alarm.sh'a da yazılır (birincil kayıt disk).
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

KOK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "webconsole"))
DURUM = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "kopru-bekci.json"
ALARM = "/opt/lcarlie/alarm.sh"
ISCI = os.environ.get("KOPRU_ISCI", "pc1-chrome")
NABIZ_TAVAN_DK = int(os.environ.get("KOPRU_NABIZ_TAVAN_DK", "15"))
KUYRUK_TAVAN_DK = int(os.environ.get("KOPRU_KUYRUK_TAVAN_DK", "20"))

SORGU = """SELECT json_build_object(
  'nabiz_dk', (SELECT json_object_agg(worker,
                   round(extract(epoch FROM now() - son_gorulme) / 60))
                 FROM core.tarayici_nabiz),
  'giris', (SELECT string_agg(DISTINCT coalesce(kiralayan, '?'), ', ') FROM core.tarayici_isi
             WHERE guncellendi > now() - interval '2 hours' AND durum = 'INSAN_GEREKLI'
               AND coalesce(hata, '') NOT ILIKE '%usage limit%'),
  'kota', (SELECT string_agg(DISTINCT coalesce(kiralayan, '?'), ', ') FROM core.tarayici_isi
            WHERE guncellendi > now() - interval '2 hours' AND hata ILIKE '%usage limit%'),
  'kuyruk', (SELECT count(*) FROM core.tarayici_isi
              WHERE durum = 'BEKLIYOR'
                AND olusturuldu < now() - make_interval(mins => :'kdk'::int)));"""


def olc() -> dict:
    p = subprocess.run(
        ["docker", "exec", "-i", "lcarlie-postgres", "psql", "-X", "-q", "-At", "-U", "n8n",
         "-d", "n8n", "-v", "isci=" + ISCI, "-v", "kdk=%d" % KUYRUK_TAVAN_DK, "-f", "-"],
        input="\\set ON_ERROR_STOP on\n" + SORGU + "\n",
        capture_output=True, text=True, timeout=60, check=False)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[:300])
    return json.loads(p.stdout.strip().splitlines()[-1])


def sorunlar(o: dict) -> dict[str, str]:
    s: dict[str, str] = {}
    yaslar = o.get("nabiz_dk") or {}
    sessiz = {ad: dk for ad, dk in yaslar.items() if dk >= NABIZ_TAVAN_DK}
    if not yaslar or len(sessiz) == len(yaslar):
        s["nabiz"] = ("Köprü TAMAMEN kapalı: hiçbir Chrome işçisinden haber yok (%s). Panel "
                      "sohbeti cevap vermez, işler API'ye düşer."
                      % (", ".join("%s %d dk" % kv for kv in sessiz.items()) or "nabız yok"))
    elif sessiz:
        ad, dk = sorted(sessiz.items())[0]
        yer = ("PC-1 açık mı, E:\\jarvis-worker\\worker.log" if ad == ISCI
               else "sunucu: lcarlie-sunucu-isci servisi")
        s["nabiz"] = ("%s işçisi %d dakikadır sessiz; köprü yarım kapasite. %s"
                      % (ad, dk, yer))
    if o.get("giris"):
        s["giris"] = ("Giriş/doğrulama bekleyen iş var (%s): o Chrome'da ChatGPT/Claude "
                      "oturumu düşmüş olabilir." % o["giris"])
    if o.get("kota"):
        s["kota"] = ("ChatGPT 'usage limit' uyarısı (%s). O hesabın kotası dolunca işler "
                     "diğer işçiye ya da API'ye düşer." % o["kota"])
    if o.get("kuyruk"):
        s["kuyruk"] = "%d iş %d dakikadan uzun süredir kuyrukta bekliyor." % (o["kuyruk"], KUYRUK_TAVAN_DK)
    return s


def bildir(baslik: str, metin: str, etiket: str) -> str:
    try:
        from jarvis import haberci
        return haberci.push_gonder(baslik, metin, etiket)
    except Exception as hata:  # noqa: BLE001 - bildirim bekçiyi düşürmez
        return "push gitmedi: %s" % str(hata)[:120]


def alarm(seviye: str, anahtar: str, baslik: str, detay: str) -> None:
    if os.access(ALARM, os.X_OK):
        subprocess.run([ALARM, seviye, "kopru." + anahtar, baslik, detay],
                       capture_output=True, timeout=60, check=False)


def main() -> int:
    try:
        o = olc()
    except Exception as hata:  # noqa: BLE001
        print("olculemedi: %s" % hata)
        return 1
    simdi = sorunlar(o)
    try:
        onceki = json.loads(DURUM.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        onceki = {}

    # Kayıt = "sahibe ULAŞTI". Push gitmezse (abone yok, ağ) sorun kaydedilmez
    # ve sonraki turda yeniden denenir; alarm.sh kendi dedup'ıyla log'u korur.
    kayit = dict(onceki)
    for anahtar, metin in simdi.items():
        if anahtar not in onceki:
            sonuc = bildir("Jarvis köprüsü: sorun", metin, "kopru-" + anahtar)
            alarm("DEGRADED", anahtar, "Chrome koprusu: " + anahtar, metin)
            print("YENI %s: %s (%s)" % (anahtar, metin, sonuc))
            if "abone" in sonuc and "gitmedi" not in sonuc:
                kayit[anahtar] = metin
    for anahtar in onceki:
        if anahtar not in simdi:
            sonuc = bildir("Jarvis köprüsü düzeldi", "Sorun geçti: %s" % anahtar,
                           "kopru-" + anahtar)
            alarm("COZULDU", anahtar, "Chrome koprusu duzeldi: " + anahtar, "")
            print("DUZELDI %s (%s)" % (anahtar, sonuc))
            kayit.pop(anahtar, None)

    DURUM.write_text(json.dumps(kayit, ensure_ascii=False), encoding="utf-8")
    print("olcum %s · sorun %s" % (json.dumps(o), sorted(simdi) or "yok"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
