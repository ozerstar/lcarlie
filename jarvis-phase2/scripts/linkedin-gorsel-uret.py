#!/usr/bin/env python3
"""LinkedIn postlarına ChatGPT (Chrome) ile L'CARLIÉ logolu görsel üretir.

10.12.2026 sahip: "GPT'den kurumsal logo içeren görsel ürettirip neden paylaşmadın".
LinkedIn hattı postları yalnız metin olarak üretiyordu. Artık onay bekleyen ya da
onaylanmış her post için 1:1 görsel üretilir; yayıncı (linkedin-yayinla.py) postu
bu görselle gönderir ve görsel hazır olana kadar postu bekletir.

- Girdi: resmî logo her zaman; ürün postunda ürünün GERÇEK fotoğrafı da
  (gorsel-kompozit.urun_kaynagi). Ürünsüz postta kozmetik ürün çizilmez
  (tarayici.URUN_KURALI istemin sonuna kendiliğinden eklenir).
- Koşu başına en çok 2 görsel (Chrome tek sekme; ekip incelemesiyle yarışmasın).
- 3 başarısız denemeden sonra görselden vazgeçilir; yayıncı postu metinle gönderir.
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import subprocess
import sys

KOK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
CIKTI = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "linkedin-gorsel"
KAP = "lcarlie-postgres"
KOSU_BASINA = int(os.environ.get("LINKEDIN_GORSEL_KOSU", "2"))
EN_FAZLA_DENEME = 3


def _yukle(ad: str, dosya: str):
    spec = importlib.util.spec_from_file_location(ad, str(KOK / "scripts" / dosya))
    modul = importlib.util.module_from_spec(spec)
    argv, sys.argv = sys.argv, [sys.argv[0]]
    try:
        spec.loader.exec_module(modul)
    finally:
        sys.argv = argv
    return modul


def psql(sql: str, degiskenler: dict | None = None) -> list:
    komut = ["docker", "exec", "-i", KAP, "psql", "-X", "-At", "-v", "ON_ERROR_STOP=1", "-U", "n8n", "-d", "n8n"]
    for k, v in (degiskenler or {}).items():
        komut += ["-v", "%s=%s" % (k, v)]
    c = subprocess.run(komut, input=sql, capture_output=True, text=True, timeout=60)
    if c.returncode:
        raise RuntimeError("psql: %s" % c.stderr.strip()[:300])
    return [json.loads(s) for s in c.stdout.splitlines() if s.startswith("{")]


def istem(p: dict, urunlu: bool) -> str:
    hesap = "the L'CARLIÉ company page" if p["hesap"] == "SIRKET" else "the founder's LinkedIn profile"
    baslik = (p["konu"] or "").split(":")[0].strip()[:60]
    gorseller = ("IMAGE 1 is the official L'CARLIÉ logo; IMAGE 2 is the real product photo. "
                 "Show the real product exactly as in IMAGE 2." if urunlu else
                 "IMAGE 1 is the official L'CARLIÉ logo.")
    return (
        "Create a finished premium 1:1 LinkedIn post image for L'CARLIÉ, a Turkish dermocosmetic "
        "brand, to be shared on %s. %s Place the L'CARLIÉ logo exactly as given, clean and legible, "
        "small in one corner; never redraw, restyle or misspell it. Corporate, calm, editorial "
        "look: soft natural light, warm neutral palette, generous negative space, considered depth. "
        "Theme of the post: %s. Render this exact Turkish headline once, legibly, fully inside the "
        "frame, with correct Turkish characters: \"%s\". No other text, no claims, no prices, no "
        "badges, no percentages, no people's faces. Avoid stock templates and cliché gradients. "
        "Aspect ratio 1:1." % (hesap, gorseller, p["konu"], baslik))


def main() -> int:
    psql("""ALTER TABLE core.linkedin_gonderi ADD COLUMN IF NOT EXISTS gorsel_dosya text;
            ALTER TABLE core.linkedin_gonderi ADD COLUMN IF NOT EXISTS gorsel_rapor jsonb;""")
    adaylar = psql("""SELECT row_to_json(t) FROM (
        SELECT gonderi_id, gun::text, slot, hesap, eksen, konu, urun_slug,
               coalesce((gorsel_rapor->>'deneme')::int, 0) AS deneme
          FROM core.linkedin_gonderi
         WHERE durum IN ('ONAY_BEKLIYOR', 'ONAYLANDI') AND linkedin_urn IS NULL
           AND gorsel_dosya IS NULL AND coalesce(gorsel_rapor->>'vazgec', '') = ''
           AND gun >= current_date - 2
         ORDER BY (durum = 'ONAYLANDI') DESC, gun, slot
         LIMIT %d) t;""" % KOSU_BASINA)
    if not adaylar:
        print("görseli eksik LinkedIn postu yok")
        return 0
    gpt = _yukle("gorsel_uret", "gorsel-uret.py")
    gk = _yukle("gorsel_kompozit", "gorsel-kompozit.py")
    logo = gpt.VARLIK / "logo" / "lcarlie-logo.png"
    CIKTI.mkdir(parents=True, exist_ok=True)
    for p in adaylar:
        girdi = [logo]
        if p.get("urun_slug"):
            try:
                girdi.append(pathlib.Path(gk.urun_kaynagi(p["urun_slug"])[0]))
            except Exception as hata:  # noqa: BLE001 - ürün fotoğrafı yoksa ürünsüz görsel
                print("  #%s ürün fotoğrafı yok (%s); ürünsüz üretilecek" % (p["gonderi_id"], hata))
        deneme = int(p["deneme"]) + 1
        try:
            kare = gpt.chatgpt_web_gorsel(
                istem(p, len(girdi) > 1), "1:1", girdi,
                amac="LinkedIn postu #%s · %s · %s: %s" % (
                    p["gonderi_id"], "şirket sayfası" if p["hesap"] == "SIRKET" else "şahsi profil",
                    p["gun"], (p["konu"] or "")[:80]))
            ad = "linkedin-%s.jpg" % p["gonderi_id"]
            kare.save(CIKTI / ad, "JPEG", quality=93)
            psql("""UPDATE core.linkedin_gonderi SET gorsel_dosya = :'d', gorsel_rapor = :'r'::jsonb,
                      guncelleme_at = now() WHERE gonderi_id = %d;""" % int(p["gonderi_id"]),
                 {"d": ad, "r": json.dumps({"deneme": deneme, "saglayici": kare.info.get("saglayici", "chatgpt_web"),
                                            "urunlu": len(girdi) > 1}, ensure_ascii=False)})
            print("  + #%s %s" % (p["gonderi_id"], ad))
        except Exception as hata:  # noqa: BLE001 - bir post düşerse diğeri denenir
            vazgec = "1" if deneme >= EN_FAZLA_DENEME else ""
            psql("""UPDATE core.linkedin_gonderi SET gorsel_rapor = :'r'::jsonb, guncelleme_at = now()
                     WHERE gonderi_id = %d;""" % int(p["gonderi_id"]),
                 {"r": json.dumps({"deneme": deneme, "hata": str(hata)[:200], "vazgec": vazgec},
                                  ensure_ascii=False)})
            print("  HATA #%s (deneme %d%s): %s" % (p["gonderi_id"], deneme,
                                                    ", vazgeçildi" if vazgec else "", str(hata)[:160]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
