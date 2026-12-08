#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ekipten geçmiş Instagram gönderilerini resmî Graph API ile yayınlar.

09.12.2026 sahip kararı: "Ekip onaylayınca otomatik" (panelde açıkça seçildi).
Daha önce yayın kodu HİÇ yoktu; plan tablosunda tek bir YAYINLANDI satırı yok.

Yayına girebilecek gönderi (hepsi birden):
  - metin: denetim = TEMIZ, kırmızı takım itirazı yanıtlanmış (itiraza_yanit),
    ve ONAYLANDI ya da ONERI + uzman_karari = GECER
  - görsel: core.gorsel_onay'da Jarvis kreatif ekibinin BEGENDI kararı
  - daha önce yayınlanmamış ve yayın denenmemiş

🔴 Günde en çok 2 gönderi, yalnız 11:00 ve 19:00 saatlerinde, iki yayın arası
   en az 4 saat. Koşu başına en çok 1 gönderi.
🔴 TEKRAR YAYIN YOK. Instagram'a gitmeden ÖNCE gorsel_rapor.yayin_deneme_at
   yazılır; çökme olursa o gönderi bir daha otomatik denenmez (iki kez
   paylaşılmasından iyidir — linkedin-yayinla.py ile aynı ilke). Sahibe bildirilir.
🔴 Caption yayın anında mevzuat kapısından (jarvis.compliance) yeniden geçer.
🔴 ACİL DURDUR: state/ig-yayin-durdur dosyası varsa hiçbir şey yayınlanmaz.
🔴 Görsel, Graph API'nin çekebilmesi için yalnız yayın süresince herkese açık
   /urun-gorsel/ig-yayin/<rastgele>.jpg adresine konur, yayından sonra silinir.
🔴 Jeton hiçbir koşulda yazdırılmaz.

Elle: --kuru  (hangi gönderinin yayına gireceğini gösterir, dışarı çağrı yok)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

KOK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "webconsole"))

IG_DIR = pathlib.Path("/opt/lcarlie/gonderi-gorsel")
ACIK_DIZIN = pathlib.Path("/opt/lcarlie/urun-gorsel/ig-yayin")
ACIK_URL = "https://n8n.lcarlie.shop/urun-gorsel/ig-yayin/"
DURDUR = KOK / "state" / "ig-yayin-durdur"
ENV_DOSYA = pathlib.Path("/opt/lcarlie/n8n/.env")
GRAPH = "https://graph.facebook.com/v21.0/"
SAATLER = (11, 19)
GUNLUK_TAVAN = 2
ARA_SAAT = 4
TZ = dt.timezone(dt.timedelta(hours=3))

UYGUN = """
  denetim = 'TEMIZ' AND gorsel_dosya IS NOT NULL
  AND coalesce(btrim(itiraza_yanit), '') <> ''
  AND (durum = 'ONAYLANDI' OR (durum = 'ONERI' AND uzman_karari = 'GECER'))
  AND coalesce(gorsel_rapor ->> 'ig_media_id', '') = ''
  AND coalesce(gorsel_rapor ->> 'yayin_deneme_at', '') = ''
  AND EXISTS (SELECT 1 FROM core.gorsel_onay o
               WHERE o.anahtar = 'gonderi-gorsel/' || gorsel_dosya AND o.karar = 'BEGENDI'
                 AND o.karar_veren LIKE 'Jarvis kreatif ekibi%')"""


def psql(sql: str, degisken: dict[str, str] | None = None) -> list[str]:
    arg = ["docker", "exec", "-i", "lcarlie-postgres", "psql", "-X", "-q", "-At",
           "-U", "n8n", "-d", "n8n", "-v", "ON_ERROR_STOP=1"]
    for k, v in (degisken or {}).items():
        arg += ["-v", "%s=%s" % (k, v)]
    p = subprocess.run(arg + ["-f", "-"], input=sql, capture_output=True, text=True,
                       timeout=60, check=False)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[:300])
    return [s for s in p.stdout.splitlines() if s.strip()]


def jeton() -> tuple[str, str]:
    env = {}
    for satir in ENV_DOSYA.read_text(encoding="utf-8").splitlines():
        if "=" in satir and not satir.lstrip().startswith("#"):
            k, v = satir.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env["FB_PAGE_TOKEN"], env["IG_USER_ID"]


def graph(yol: str, veri: dict | None = None, token: str = "", oku: bool = False) -> dict:
    """oku=True: GET (alanlar sorgu dizesinde); değilse POST."""
    params = dict(veri or {}, access_token=token)
    if oku:
        istek = urllib.request.Request(GRAPH + yol + "?" + urllib.parse.urlencode(params))
    else:
        istek = urllib.request.Request(GRAPH + yol, data=urllib.parse.urlencode(params).encode(),
                                       method="POST")
    try:
        with urllib.request.urlopen(istek, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        govde = e.read().decode()[:400]
        raise RuntimeError("Graph HTTP %s: %s" % (e.code, govde.replace(token, "***"))) from None


def bildir(baslik: str, metin: str, etiket: str) -> None:
    try:
        from jarvis import haberci
        haberci.push_gonder(baslik, metin, etiket)
    except Exception:  # noqa: BLE001 - bildirim yayını düşürmez
        pass


def zaman_uygun(simdi: dt.datetime) -> str | None:
    """Yayın zamanı değilse sebebini döner."""
    if simdi.hour not in SAATLER:
        return "yayın saati değil (%s)" % ", ".join("%02d:00" % s for s in SAATLER)
    son = psql("""SELECT coalesce(max((gorsel_rapor ->> 'yayinlandi_at')::timestamptz)::text, '')
                    FROM core.ig_gonderi_plani WHERE durum = 'YAYINLANDI';""")
    bugun = psql("""SELECT count(*) FROM core.ig_gonderi_plani WHERE durum = 'YAYINLANDI'
                     AND (gorsel_rapor ->> 'yayinlandi_at')::timestamptz >= date_trunc('day', now() AT TIME ZONE 'Europe/Istanbul') AT TIME ZONE 'Europe/Istanbul';""")
    if int(bugun[0]) >= GUNLUK_TAVAN:
        return "bugün %s gönderi yayınlandı (tavan %d)" % (bugun[0], GUNLUK_TAVAN)
    if son and son[0]:
        once = dt.datetime.fromisoformat(son[0])
        if simdi - once < dt.timedelta(hours=ARA_SAAT):
            return "son yayından bu yana %d saat geçmedi" % ARA_SAAT
    return None


def aday_al() -> dict | None:
    satir = psql("""SELECT row_to_json(t) FROM (
        SELECT plan_id, urun_slug, bicim, caption, hashtagler, gorsel_dosya, durum
          FROM core.ig_gonderi_plani WHERE %s
         ORDER BY (durum = 'ONAYLANDI') DESC, plan_id LIMIT 1) t;""" % UYGUN)
    return json.loads(satir[0]) if satir else None


def metin_olustur(p: dict) -> str:
    etiketler = " ".join("#" + str(h).lstrip("#") for h in (p.get("hashtagler") or []) if str(h).strip())
    return (p["caption"].strip() + ("\n\n" + etiketler if etiketler else ""))[:2200]


def rapor_yaz(plan_id: int, ek: dict, durum: str | None = None) -> None:
    psql("""UPDATE core.ig_gonderi_plani
               SET gorsel_rapor = coalesce(gorsel_rapor, '{}'::jsonb) || :'ek'::jsonb
                   %s
             WHERE plan_id = :'id'::bigint;""" % (", durum = :'durum'" if durum else ""),
         dict({"ek": json.dumps(ek, ensure_ascii=False), "id": str(plan_id)},
              **({"durum": durum} if durum else {})))


def yayinla(p: dict) -> str:
    from PIL import Image
    from jarvis import compliance
    metin = metin_olustur(p)
    inceleme = compliance.review(metin)
    if inceleme.blocked:
        rapor_yaz(p["plan_id"], {"yayin_engeli": "mevzuat: %s" % str(inceleme.blocked)[:300]})
        return "mevzuat kapısı caption'ı engelledi; yayınlanmadı"
    token, ig = jeton()
    ACIK_DIZIN.mkdir(parents=True, exist_ok=True)
    ad = secrets.token_hex(16) + ".jpg"
    acik = ACIK_DIZIN / ad
    Image.open(IG_DIR / p["gorsel_dosya"]).convert("RGB").save(acik, "JPEG", quality=92)
    acik.chmod(0o644)
    simdi = dt.datetime.now(TZ).isoformat(timespec="seconds")
    rapor_yaz(p["plan_id"], {"yayin_deneme_at": simdi})        # tekrar yayın kilidi
    try:
        kap = graph("%s/media" % ig, {"image_url": ACIK_URL + ad, "caption": metin}, token)
        kap_id = kap["id"]
        for _ in range(30):
            durum = graph(kap_id, {"fields": "status_code"}, token, oku=True)
            if durum.get("status_code") == "FINISHED":
                break
            if durum.get("status_code") == "ERROR":
                raise RuntimeError("Instagram görseli işleyemedi (status_code=ERROR)")
            time.sleep(4)
        yay = graph("%s/media_publish" % ig, {"creation_id": kap_id}, token)
        media_id = yay["id"]
        try:
            link = graph(media_id, {"fields": "permalink"}, token, oku=True).get("permalink", "")
        except Exception:  # noqa: BLE001
            link = ""
        rapor_yaz(p["plan_id"], {"ig_media_id": media_id, "permalink": link,
                                 "yayinlandi_at": dt.datetime.now(TZ).isoformat(timespec="seconds"),
                                 "yayin_bicimi": "TEK_GORSEL",
                                 **({"bicim_notu": "plan %s; video yok, tek görsel paylaşıldı" % p["bicim"]}
                                    if p["bicim"] != "TEK_GORSEL" else {})},
                  durum="YAYINLANDI")
        bildir("Instagram'da yayınlandı", "%s · plan #%s %s" % (p["urun_slug"], p["plan_id"], link),
               "ig-yayin-%s" % p["plan_id"])
        return "YAYINLANDI %s %s" % (media_id, link)
    except Exception as hata:  # noqa: BLE001
        rapor_yaz(p["plan_id"], {"yayin_hatasi": str(hata)[:400]})
        bildir("Instagram yayını başarısız",
               "plan #%s (%s): %s. Otomatik yeniden denenmez; profilden kontrol edin."
               % (p["plan_id"], p["urun_slug"], str(hata)[:120]), "ig-yayin-hata-%s" % p["plan_id"])
        return "HATA: %s" % str(hata)[:200]
    finally:
        acik.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kuru", action="store_true", help="dışarı çağrı yok; sıradakini göster")
    a = ap.parse_args()
    p = aday_al()
    sayi = psql("SELECT count(*) FROM core.ig_gonderi_plani WHERE %s;" % UYGUN)[0]
    if a.kuru:
        print("yayına hazır %s gönderi; sıradaki: %s" % (
            sayi, json.dumps({k: p[k] for k in ("plan_id", "urun_slug", "bicim", "gorsel_dosya")}
                             if p else None, ensure_ascii=False)))
        sebep = zaman_uygun(dt.datetime.now(TZ))
        print("şimdi yayın:", sebep or "UYGUN")
        return 0
    if DURDUR.exists():
        print("acil durdur dosyası var (%s); yayın yok" % DURDUR)
        return 0
    if not p:
        print("yayına hazır gönderi yok")
        return 0
    sebep = zaman_uygun(dt.datetime.now(TZ))
    if sebep:
        print("bekliyor: %s · hazır %s gönderi" % (sebep, sayi))
        return 0
    print(yayinla(p))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
