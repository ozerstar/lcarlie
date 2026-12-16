# -*- coding: utf-8 -*-
"""gemini_image — Gemini web arayuzunde ("Gorüntü olustur" araci) gorsel uretir.

16.12.2026 sahip: "Gorsel uretirken Gemini'yi de kullan, bir suru guzel ozellik
gelmis." Giris yalniz sunucu Chrome'unda var; pc1-chrome bu hedefi ALMAZ
(core.ai_orchestrator_config tarayici_worker_hedefleri).

Seciciler 16.12.2026'da sunucu Chrome'unda olculdu (Is · Pro hesabi):
  - "Yukleme ve araclar" (+) menusu -> "Goruntu olustur" araci; kutu
    "Resminizi tarif edin" olur, alti "Resimler" cipi gosterir.
  - Girdi gorseli: accept="image/*,video/*" olan gizli dosya alani.
  - Sonuc: model-response icinde img.image (blob:, 2048x2048, alt
    "... yapay zekayla uretilmis"). Test: logolu 1:1 kare 63 sn.

🔴 blob: adresi fetch ile ALINAMIYOR ("Failed to fetch"; Gemini blob'u
   yukledikten sonra birakiyor). Gorsel canvas'a cizilip PNG olarak alinir;
   kaynak ayni koken oldugu icin canvas kirlenmez, tam cozunurluk gelir.
"""
from __future__ import annotations

import base64
import time

from handlers import ortak
from hatalar import HandlerHatasi, InsanGerekli

ADRES = "https://gemini.google.com/app"

ARAC_MENUSU = ('button[aria-label="Yükleme ve araçlar"]',
               'button[aria-label*="Upload and tools" i]')
ARAC_ADLARI = ("Görüntü oluştur", "Create image", "Create images")

KUTU = (
    'rich-textarea div[contenteditable="true"]',
    'div.ql-editor[contenteditable="true"]',
)

GONDER = (
    'button[aria-label="Mesaj gönder"]',
    'button[aria-label*="Send message" i]',
    'button.send-button',
)

MESAJ = ("model-response message-content", "model-response")

GORSEL = "model-response img.image"
EN_AZ_KENAR = 512              # kucuk onizleme/simge uretilmis gorsel degildir
EN_AZ_GORSEL_BAYT = 8 * 1024
ZAMAN_ASIMI_S = 300.0
METIN_SABRI_S = 90.0           # yazi durdu, gorsel yok -> bu kadar sabir (olculen uretim 63 sn)

GORSEL_TALIMATI = ("Aşağıdaki tarife göre ŞİMDİ tek bir görsel oluştur. Yazıyla açıklama, "
                   "öneri ya da soru verme; yalnız görseli üret.\n\n")

_CANVAS = """e => { const c = document.createElement('canvas');
    c.width = e.naturalWidth; c.height = e.naturalHeight;
    c.getContext('2d').drawImage(e, 0, 0);
    return c.toDataURL('image/png'); }"""


def _gorseller(page) -> list:
    loc = page.locator(GORSEL)
    sonuc = []
    for i in range(loc.count()):
        im = loc.nth(i)
        try:
            w, h, tamam = im.evaluate("e => [e.naturalWidth, e.naturalHeight, e.complete]")
        except Exception:                                  # noqa: BLE001
            continue
        if tamam and min(w or 0, h or 0) >= EN_AZ_KENAR:
            sonuc.append(im)
    return sonuc


def _araci_sec(page) -> None:
    ortak.ilk_bulunan(page, ARAC_MENUSU).click()
    page.wait_for_timeout(1200)
    katman = page.locator(".cdk-overlay-container")
    for ad in ARAC_ADLARI:
        oge = katman.get_by_text(ad, exact=True)
        if oge.count():
            oge.first.click()
            page.wait_for_timeout(1500)
            return
    page.keyboard.press("Escape")
    raise HandlerHatasi("Gemini 'Görüntü oluştur' aracı menüde bulunamadı")


def calistir(page, is_: dict, zaman_asimi_s: float | None = None) -> dict:
    tavan = float(zaman_asimi_s or ZAMAN_ASIMI_S)
    bitis = time.time() + tavan
    # Her gorsel temiz sohbette baslar; onceki isin baglami karismaz.
    page.goto(ADRES, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(2500)
    ortak.kapiyi_gec(page)
    _araci_sec(page)

    girdiler = [str(p) for p in (is_.get("local_input_files") or [])]
    if girdiler:
        alan = page.locator('input[type="file"][accept^="image"]')
        if alan.count() == 0:
            raise HandlerHatasi("Gemini görsel yükleme alanı bulunamadı")
        alan.first.set_input_files(girdiler)
        page.wait_for_timeout(2500 + 1500 * len(girdiler))

    kutu = ortak.ilk_bulunan(page, KUTU)
    onceki = ortak.mesaj_adedi(page, MESAJ)
    ortak.istemi_yaz(page, kutu, GORSEL_TALIMATI + is_["istem"])
    ortak.gonder(page, kutu, GONDER)

    bulunan: list = []
    son_metin, son_degisim = "", time.time()
    while time.time() < bitis:
        sebep = ortak.insan_gerekli_mi(page)
        if sebep:
            raise InsanGerekli(sebep)
        bulunan = _gorseller(page)
        if bulunan:
            page.wait_for_timeout(2000)
            bulunan = _gorseller(page)
            break
        if ortak.mesaj_adedi(page, MESAJ) > onceki:
            try:
                metin = page.locator("model-response").last.inner_text(timeout=1000) or ""
            except Exception:                              # noqa: BLE001
                metin = ""
            if metin != son_metin:
                son_metin, son_degisim = metin, time.time()
            elif len(metin.strip()) > 40 and time.time() - son_degisim >= METIN_SABRI_S:
                raise HandlerHatasi("gorsel uretilmedi; Gemini yaziyla cevap verdi: " + metin[:300])
        page.wait_for_timeout(2000)

    if not bulunan:
        raise HandlerHatasi("gorsel uretilmedi (%.0f sn beklendi)%s" % (
            tavan, (" — arayuzun yaniti: " + son_metin[:300]) if son_metin else ""))

    dosyalar: list[tuple[str, bytes]] = []
    for sira, im in enumerate(bulunan[:4], start=1):
        try:
            veri = im.evaluate(_CANVAS)
            ham = base64.b64decode(veri.split(",", 1)[1])
        except Exception:                                  # noqa: BLE001
            continue
        if len(ham) >= EN_AZ_GORSEL_BAYT:
            dosyalar.append(("gorsel-%d.png" % sira, ham))
    if not dosyalar:
        raise HandlerHatasi("gorsel DOM'da goruldu (%d adet) ama alinamadi" % len(bulunan))
    return {"metin": "", "dosyalar": dosyalar}
