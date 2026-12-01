#!/usr/bin/env python3
"""Kurul kuyruğunu işler: state/kurul/bekleyen/*.json -> toplantı -> biten/.

lcarlie-kurul.path dosya görünce bu betiği çalıştırır (bkz. jarvis/kurul_tartisma.py).
Elle: kurul-tartisma.py --konu "..."   (kuyruğa koymadan doğrudan toplar, ekrana yazar)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jarvis import kurul_tartisma as kt  # noqa: E402


def _bildir(kayit: dict) -> None:
    try:
        from jarvis import haberci
    except Exception as hata:  # noqa: BLE001
        print("haberci yok:", hata)
        return
    konu = kayit["konu"]
    if kayit.get("durum") == "TAMAM":
        baslik = "🗣️ Kurul sonucu: " + konu[:60]
        govde = kayit["sentez"]
        uzun = ("KONU: %s\n\nKURUL: %s (başkan %s), %d dk\n\n%s\n\n"
                "— Tutanak (1. ve 2. tur) panelde 'kurul sonucu' yazınca ve %s dosyasında."
                % (konu, ", ".join(kayit["uyeler"]), kayit["baskan"], max(1, kayit["sure_sn"] // 60),
                   kayit["sentez"], kayit["dosya"]))
    else:
        baslik = "⚠️ Kurul toplanamadı: " + konu[:60]
        govde = uzun = "Sebep: %s. Chrome işçileri ya da oturumlar kontrol edilmeli." % kayit.get("hata")
    for ad, islev, args in (("push", haberci.push_gonder, (baslik, govde[:300], "kurul-" + kayit["id"])),
                            ("eposta", haberci.eposta_gonder, (baslik, uzun))):
        try:
            islev(*args)
        except Exception as hata:  # noqa: BLE001 - bildirim gitmese de kayıt durur
            print("%s gönderilemedi: %s" % (ad, str(hata)[:160]))


def isle(dosya: Path) -> None:
    calisan = kt.KOK / "calisan"
    biten = kt.KOK / "biten"
    calisan.mkdir(parents=True, exist_ok=True)
    biten.mkdir(parents=True, exist_ok=True)
    hedef = calisan / dosya.name
    try:
        os.replace(dosya, hedef)          # başka koşu aldıysa burada düşer
    except OSError:
        return
    istek = json.loads(hedef.read_text(encoding="utf-8"))
    kayit = dict(istek)
    print("kurul toplanıyor:", istek["id"], istek["konu"][:80])
    try:
        kayit.update(kt.toplan(istek["konu"], istek.get("baglam", "")), durum="TAMAM")
    except Exception as hata:  # noqa: BLE001 - toplanamayan kurul da kayda geçer
        kayit.update(durum="TOPLANAMADI", hata=str(hata)[:300])
    kayit["bitti"] = datetime.now(timezone.utc).isoformat()
    kayit["dosya"] = str(biten / dosya.name)
    (biten / dosya.name).write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
    hedef.unlink(missing_ok=True)
    _bildir(kayit)
    print("kurul bitti:", kayit["durum"], kayit.get("sure_sn"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--konu")
    a = ap.parse_args()
    if a.konu:
        print(json.dumps(kt.toplan(a.konu), ensure_ascii=False, indent=1))
        return 0
    bekleyen = kt.KOK / "bekleyen"
    while True:
        dosyalar = sorted(bekleyen.glob("*.json")) if bekleyen.is_dir() else []
        if not dosyalar:
            return 0
        isle(dosyalar[0])


if __name__ == "__main__":
    sys.exit(main())
