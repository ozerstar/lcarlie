"""Bir Instagram hesabının son Reels izlenme ve etkileşimini sunucu Chrome'undan (CDP 9223) okur.

Takipçi doğruluğu (sahip, 08-09.12.2026):
- izlenme oranı = son Reels izlenme ORTANCASI / takipçi; %25 altı = takipçi şüpheli.
- etkileşim oranı = (beğeni + yorum) / izlenme, birkaç Reels'in ortancası; %1 altı = izlenme
  satın alınmış (ör. 70,8 B izlenme, 42 beğeni). İzlenme tek başına kanıt değildir.
Giriş gerekmez: /reels/ sekmesi izlenmeyi, Reels sayfasının og:description'ı beğeni/yorumu verir.
"""
from __future__ import annotations

import re
import statistics

CDP = "http://127.0.0.1:9223"
SAYI = re.compile(r"^(\d+(?:[.,]\d+)*)\s*(B|Bn|Mn|K|M)?$", re.I)
ETKILESIM = re.compile(r"([\d.,]+\s*[KMB]?)\s+likes?,\s*([\d.,]+\s*[KMB]?)\s+comments?", re.I)


def sayi(metin: str) -> int | None:
    m = SAYI.match(metin.strip().replace("\xa0", " "))
    if not m:
        return None
    govde, birim = m.group(1), (m.group(2) or "").lower()
    if birim:
        deger = float(govde.replace(".", "").replace(",", ".")) if "," in govde else float(govde)
        carpan = 1_000 if birim in ("b", "bn", "k") else 1_000_000
        return int(deger * carpan)
    return int(govde.replace(".", "").replace(",", ""))


def olc(kullanici: str, adet: int = 12, etkilesim_adet: int = 4, tarayici=None) -> dict | None:
    """{'adet', 'izlenmeler', 'ortanca', 'etkilesim_orani'} ya da okunamazsa None.
    tarayici verilirse o CDP bağlantısı kullanılır (aynı iş parçacığında ikinci Playwright açılamaz)."""
    if tarayici is None:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            return olc(kullanici, adet, etkilesim_adet, p.chromium.connect_over_cdp(CDP, timeout=20000))
    sayfa = tarayici.contexts[0].new_page()
    try:
        sayfa.goto("https://www.instagram.com/%s/reels/" % kullanici,
                   wait_until="domcontentloaded", timeout=45000)
        try:
            sayfa.wait_for_selector("a[href*='/reel/']", timeout=15000)
        except Exception:  # noqa: BLE001
            return None
        kutular = sayfa.eval_on_selector_all(
            "a[href*='/reel/']", "els => els.map(e => [e.getAttribute('href'), e.innerText])")
        reelsler = []
        for href, metin in kutular[:adet]:
            # Kutucukta izlenme tek sayı olarak durur; beğeni/yorum hover'da çıkar.
            degerler = [sayi(s) for s in metin.split("\n") if s.strip()]
            degerler = [d for d in degerler if d is not None]
            if degerler:
                reelsler.append((href, degerler[0]))
        # Etkileşim: en yeni Reels atlanır (izlenmesi henüz oturmamış olabilir).
        oranlar = []
        for href, izlenme in reelsler[1:1 + etkilesim_adet]:
            if izlenme < 100:
                continue
            try:
                sayfa.goto("https://www.instagram.com" + href, wait_until="domcontentloaded",
                           timeout=45000)
                aciklama = sayfa.get_attribute("meta[property='og:description']", "content",
                                               timeout=10000) or ""
            except Exception:  # noqa: BLE001
                continue
            m = ETKILESIM.search(aciklama)
            if m:
                begeni, yorum = sayi(m.group(1)) or 0, sayi(m.group(2)) or 0
                oranlar.append((begeni + yorum) / izlenme)
    finally:
        sayfa.close()
    if not reelsler:
        return None
    izlenmeler = [i for _, i in reelsler]
    return {"adet": len(izlenmeler), "izlenmeler": izlenmeler,
            "ortanca": int(statistics.median(izlenmeler)),
            "etkilesim_orani": round(statistics.median(oranlar), 4) if oranlar else None}


if __name__ == "__main__":
    import sys
    print(olc(sys.argv[1]))
