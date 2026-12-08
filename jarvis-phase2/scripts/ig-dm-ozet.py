#!/usr/bin/env python3
"""Instagram DM günlük özeti -> sahibe (WhatsApp şablonu, olmazsa e-posta).

09.12.2026 sahip: "hepsini yap" (günlük özet). Kaynak state/ig-dm/defter.jsonl son 24 saat
(kuru koşular hariç), verilen %70 kodlarının Wix kullanımı ve varsa yorum sisteminin defteri.
Kullanım: ig-dm-ozet.py [--kuru]   (kuru: yalnız ekrana yazar, göndermez)
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("JARVIS_MEMORY_TRANSPORT", "local-docker")

import sahibe_bildir  # noqa: E402

DURUM = Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state")))
DM = DURUM / "ig-dm"
YORUM = DURUM / "ig-yorum" / "defter.jsonl"
TR = timezone(timedelta(hours=3))


def ayarlar() -> dict[str, str]:
    env = {}
    for satir in Path("/opt/lcarlie/n8n/.env").read_text().splitlines():
        if "=" in satir and not satir.lstrip().startswith("#"):
            k, v = satir.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def son_gun(yol: Path, sinir: str) -> list[dict]:
    if not yol.exists():
        return []
    kayitlar = []
    for satir in yol.read_text(encoding="utf-8").splitlines():
        try:
            k = json.loads(satir)
        except ValueError:
            continue
        if k.get("an", "") >= sinir and not k.get("kuru"):
            kayitlar.append(k)
    return kayitlar


def kod_kullanimi(env: dict) -> tuple[int, int, int]:
    """(verilen, kullanılan, okunamayan) — tüm zamanlar, kodlar.json'dan."""
    yol = DM / "kodlar.json"
    kodlar = json.loads(yol.read_text()) if yol.exists() else {}
    kullanilan = okunamayan = 0
    for k in kodlar.values():
        istek = urllib.request.Request(
            "https://www.wixapis.com/stores/v2/coupons/" + k["id"],
            headers={"Authorization": env["WIX_API_KEY"], "wix-site-id": env["WIX_SITE_ID"]})
        try:
            with urllib.request.urlopen(istek, timeout=30) as r:
                if int(json.load(r).get("coupon", {}).get("numberOfUsages") or 0) > 0:
                    kullanilan += 1
        except (urllib.error.URLError, ValueError):
            okunamayan += 1
    return len(kodlar), kullanilan, okunamayan


def ozet() -> tuple[str, str]:
    simdi = datetime.now(timezone.utc)
    sinir = (simdi - timedelta(hours=24)).isoformat(timespec="seconds")
    dm = son_gun(DM / "defter.jsonl", sinir)
    olay = Counter(k.get("olay") for k in dm)
    kodlu = [k for k in dm if k.get("olay") == "GONDERILDI" and k.get("kod")]
    # Kişinin SON olayı devirse hâlâ sahipte bekliyor; sonra cevaplandıysa listeye girmez.
    son: dict[str, dict] = {}
    for k in dm:
        if k.get("kullanici") and k.get("olay") in ("DEVRET", "GONDERILDI", "SESSIZ"):
            son[k["kullanici"]] = k
    devir = {u: (k.get("gerekce") or "")[:45].rstrip() for u, k in son.items() if k["olay"] == "DEVRET"}
    verilen, kullanilan, okunamayan = kod_kullanimi(ayarlar())

    parca = ["Son 24 saatte %d DM cevaplandı, %d kapanan konuşmaya yazılmadı, %d kişi sizde bekliyor."
             % (olay["GONDERILDI"], olay["SESSIZ"], len(devir))]
    if kodlu:
        parca.append("Bugün %d kişiye %%70 kodu gitti." % len(kodlu))
    parca.append("Toplam %d kod verildi, %d kullanıldı%s."
                 % (verilen, kullanilan, " (%d okunamadı)" % okunamayan if okunamayan else ""))
    if devir:
        parca.append("Devredilenler: " + "; ".join("@%s (%s)" % (u, g) for u, g in devir.items()))
    hata = olay["MODEL_YOK"] + olay["SEKME_HATA"] + olay["GONDERIM_HATA"]
    if hata:
        parca.append("%d aksaklık oldu (model/sekme/gönderim), sistem yeniden denedi." % hata)
    yorum = son_gun(YORUM, sinir)
    if yorum:
        y = Counter(k.get("olay") for k in yorum)
        parca.append("Yorumlar: %d cevaplandı, %d devredildi." % (y["GONDERILDI"], y["DEVRET"]))
    ayrinti = " ".join(parca)
    if len(ayrinti) > 600:
        ayrinti = ayrinti[:599] + "…"
    return "Instagram günlük özet %s" % simdi.astimezone(TR).strftime("%d.%m"), ayrinti


def main() -> int:
    konu, ayrinti = ozet()
    print(konu)
    print(ayrinti)
    if "--kuru" in sys.argv:
        return 0
    print("gönderildi:", sahibe_bildir.bildir(konu, ayrinti))
    return 0


if __name__ == "__main__":
    sys.exit(main())
