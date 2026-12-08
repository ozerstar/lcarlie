"""Bir Instagram hesabının son Reels izlenmelerini sunucu Chrome'undan (CDP 9223) okur.

Takipçi doğruluğu: son Reels izlenme ORTANCASI / takipçi. Sahip kuralı (08.12.2026):
oran %25 ve üstü = güvenli hesap. Giriş gerekmez; profilin /reels/ sekmesi izlenmeyi gösterir.
"""
from __future__ import annotations

import re
import statistics

CDP = "http://127.0.0.1:9223"
SAYI = re.compile(r"^(\d+(?:[.,]\d+)*)\s*(B|Bn|Mn|K|M)?$", re.I)


def sayi(metin: str) -> int | None:
    m = SAYI.match(metin.strip())
    if not m:
        return None
    govde, birim = m.group(1), (m.group(2) or "").lower()
    if birim:
        deger = float(govde.replace(".", "").replace(",", ".")) if "," in govde else float(govde)
        carpan = 1_000 if birim in ("b", "bn", "k") else 1_000_000
        return int(deger * carpan)
    return int(govde.replace(".", "").replace(",", ""))


def olc(kullanici: str, adet: int = 12) -> dict | None:
    """{'adet', 'izlenmeler', 'ortanca'} ya da okunamazsa None."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        tarayici = p.chromium.connect_over_cdp(CDP, timeout=20000)
        sayfa = tarayici.contexts[0].new_page()
        try:
            sayfa.goto("https://www.instagram.com/%s/reels/" % kullanici,
                       wait_until="domcontentloaded", timeout=45000)
            try:
                sayfa.wait_for_selector("a[href*='/reel/']", timeout=15000)
            except Exception:  # noqa: BLE001
                return None
            metinler = sayfa.eval_on_selector_all(
                "a[href*='/reel/']", "els => els.map(e => e.innerText)")
        finally:
            sayfa.close()
    izlenmeler = []
    for metin in metinler[:adet]:
        # Kutucukta izlenme tek sayı olarak durur; beğeni/yorum hover'da çıkar.
        degerler = [sayi(s) for s in metin.split("\n") if s.strip()]
        degerler = [d for d in degerler if d is not None]
        if degerler:
            izlenmeler.append(degerler[0])
    if not izlenmeler:
        return None
    return {"adet": len(izlenmeler), "izlenmeler": izlenmeler,
            "ortanca": int(statistics.median(izlenmeler))}


if __name__ == "__main__":
    import sys
    print(olc(sys.argv[1]))
