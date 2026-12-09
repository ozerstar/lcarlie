# -*- coding: utf-8 -*-
"""chatgpt_image — ChatGPT web arayuzunde gorsel uretir ve indirir.

ARAYUZE DOKUNAN TEK YER BURASI.

🔴 GORSEL, TARAYICININ KENDI OTURUMUYLA INDIRILIR. `page.request.get`
   sayfanin cerezlerini tasir; `urllib` ile indirmek 403 doner cunku
   gorsel URL'leri oturuma baglidir. Ayrica Chrome'un indirme klasorune
   dusurmek yerine BELLEGE alinir: diskte dolasan dosya aramak, hangi
   indirmenin hangi ise ait oldugunu tahmin etmek demekti.

🔴 SAYFA INDIRME DUGMESI KULLANILMAZ. Indirme olayini yakalamak,
   Chrome'un indirme dizinine ve adlandirmasina bagimlilik yaratir.
"""
from __future__ import annotations

import re

from handlers import ortak
from hatalar import HandlerHatasi, ZamanAsimi

ADRES = "https://chatgpt.com/"

KUTU = (
    "#prompt-textarea",
    'div[contenteditable="true"]#prompt-textarea',
    'div[contenteditable="true"]',
)

GONDER = (
    'button[data-testid="send-button"]',
    'button[aria-label*="Send prompt" i]',
)

MESAJ = (
    'div[data-message-author-role="assistant"]',
    "div.agent-turn",
)

# Uretilen gorselin kendisi. Avatar/simge gorsellerini DISLAMAK icin
# kaynak adresi desenle suzulur.
GORSEL = (
    # Generated images have an explicit preview card in the current ChatGPT UI.
    # Never use broad image selectors: user-upload thumbnails are also blobs.
    '[data-testid="generated-image-preview"] img',
    'img[alt^="Oluşturulan görsel" i]',
    'img[alt^="Generated image" i]',
)

# Avatar/ikon kaynaklari: bunlar uretilmis gorsel DEGIL.
GORSEL_DISLANAN = re.compile(
    r"(avatar|profile|favicon|logo|sprite|\.svg(\?|$)|data:image/svg)", re.I)

ZAMAN_ASIMI_S = 300.0          # gorsel: 5 dk (sartname)
EN_AZ_GORSEL_BAYT = 8 * 1024   # 8 KB altindaki sey uretilmis gorsel degildir


def _gorsel_adresleri(page) -> list[str]:
    adresler: list[str] = []
    for secici in GORSEL:
        try:
            loc = page.locator(secici)
            for i in range(loc.count()):
                im = loc.nth(i)
                src = im.get_attribute("src") or ""
                if not src:
                    try:
                        src = im.evaluate("(el) => el.currentSrc || el.src") or ""
                    except Exception:                          # noqa: BLE001
                        src = ""
                if (src and not GORSEL_DISLANAN.search(src)
                        and src.startswith(("http://", "https://", "blob:", "data:image/"))
                        and src not in adresler):
                    adresler.append(src)
        except Exception:                              # noqa: BLE001
            continue
    return adresler


def _indir(page, adres: str) -> bytes | None:
    """Gorseli sayfanin oturumuyla indirir."""
    if adres.startswith("data:image/"):
        import base64
        try:
            return base64.b64decode(adres.split(",", 1)[1])
        except Exception:                                  # noqa: BLE001
            return None
    if adres.startswith("blob:"):
        # blob: adresi ag uzerinden alinamaz; sayfa icinde base64'e cevrilir.
        # 🔴 15.11.2026: eskiden bayt bayt `s += String.fromCharCode` ile
        #    birkac MB'lik PNG icin milyonlarca ara dize uretiliyordu (sekmenin
        #    1.120 MB V8 tavanina yakin). FileReader dogrudan base64 verir.
        try:
            veri = page.evaluate(
                """async (url) => {
                    const r = await fetch(url);
                    const b = await r.blob();
                    const d = await new Promise((ok, red) => {
                        const fr = new FileReader();
                        fr.onload = () => ok(String(fr.result || ''));
                        fr.onerror = () => red(fr.error);
                        fr.readAsDataURL(b);
                    });
                    return d.slice(d.indexOf(',') + 1);
                }""", adres)
        except Exception:                              # noqa: BLE001
            return None
        if not veri:
            return None
        import base64
        try:
            return base64.b64decode(veri)
        except Exception:                              # noqa: BLE001
            return None
    try:
        yanit = page.request.get(adres, timeout=90000)
        if not yanit.ok:
            return None
        return yanit.body()
    except Exception:                                  # noqa: BLE001
        return None


# 09.12.2026 OLCULDU: gorsel isleri sohbet isleriyle AYNI sekmede AYNI
# sohbeti suruyordu ("Urun Gorseli Olusturma"). Sohbet model-zinciri
# sorulariyla dolunca ChatGPT gorsel cizmek yerine istem hakkinda yaziyla
# "onerdigim yapi..." cevabi verdi; handler 300 sn gelmeyecek gorseli bekledi
# (is 1184/1186/1200). Artik:
#   - her gorsel isi AYRI SEKMEDE YENI SOHBETTE calisir, is bitince kapanir;
#   - istemin basinda acik "simdi gorsel olustur, yaziyla cevap verme" talimati;
#   - yanit yaziyla bitip gorsel gelmezse BIR kez durtulur, yine gelmezse
#     5 dk beklenmeden o yazi hata olarak doner (sebep panelde gorunur).
GORSEL_TALIMATI = (
    "Asagidaki tarife gore SIMDI bir gorsel olustur (gorsel uretme aracini kullan). "
    "Yaziyla aciklama, oneri, analiz ya da soru verme; yalniz gorseli uret.\n\n")
DURTME = "Yaziyla cevap verme. Yukaridaki tarife gore simdi gorseli olustur."
METIN_SABRI_S = 25.0           # yazi bitti + uretim yok + gorsel yok -> bu kadar sabir
URETIYOR = re.compile(r"(creating image|generating image|g[oö]rsel olu[sş]turuluyor|"
                      r"resim olu[sş]turuluyor|image created|olu[sş]turuluyor)", re.I)


def calistir(page, is_: dict, zaman_asimi_s: float | None = None) -> dict:
    # 09.12.2026 sahip: yeni pencere/sekme açılmaz; aynı sekme yeni sohbete gider
    # (her görsel yine temiz sohbette başlar, önceki işin bağlamı karışmaz).
    page.goto(ADRES, wait_until="domcontentloaded", timeout=60000)
    return _uret(page, is_, float(zaman_asimi_s or ZAMAN_ASIMI_S))


def _uret(page, is_: dict, tavan: float) -> dict:
    import time
    from handlers.chatgpt_chat import _son_asistan_metin, _uretiyor_mu
    bitis = time.time() + tavan

    page.wait_for_timeout(1200)
    ortak.kapiyi_gec(page)

    kutu = ortak.ilk_bulunan(page, KUTU)
    onceki = ortak.mesaj_adedi(page, MESAJ)
    onceki_gorsel = set(_gorsel_adresleri(page))

    # ChatGPT web UI oturumu icinde gercek urun/logo gorsellerini ekle.
    # API anahtari veya sunucu tarafli model cagrisina dusulmez.
    girdi_dosyalari = [str(p) for p in (is_.get("local_input_files") or [])]
    if girdi_dosyalari:
        dosya_girdileri = page.locator('input[type="file"]')
        if dosya_girdileri.count() == 0:
            raise HandlerHatasi("ChatGPT ek dosya alani bulunamadi")
        dosya_girdileri.last.set_input_files(girdi_dosyalari)
        page.wait_for_timeout(2500 + 1500 * len(girdi_dosyalari))

    ortak.istemi_yaz(page, kutu, GORSEL_TALIMATI + is_["istem"])
    ortak.gonder(page, kutu, GONDER)

    # Gorsel uretimi metinden cok daha uzun surer; mesaj sayisi artsa bile
    # gorsel henuz gelmemis olabilir. Bu yuzden METNI degil GORSELI bekleriz.
    yeni: list[str] = []
    durtuldu = False
    son_metin, son_degisim = "", time.time()
    while time.time() < bitis:
        sebep = ortak.insan_gerekli_mi(page)
        if sebep:
            from hatalar import InsanGerekli
            raise InsanGerekli(sebep)
        yeni = [a for a in _gorsel_adresleri(page) if a not in onceki_gorsel]
        if yeni:
            # Gorsel DOM'a girdi; akmasi bitsin diye kisa bir durulma.
            page.wait_for_timeout(2500)
            yeni = [a for a in _gorsel_adresleri(page) if a not in onceki_gorsel]
            break
        metin = _son_asistan_metin(page) if ortak.mesaj_adedi(page, MESAJ) > onceki else ""
        if metin != son_metin:
            son_metin, son_degisim = metin, time.time()
        yalniz_yazi = (metin and not _uretiyor_mu(page) and not URETIYOR.search(metin[-300:])
                       and time.time() - son_degisim >= METIN_SABRI_S)
        if yalniz_yazi:
            if durtuldu:
                raise HandlerHatasi("gorsel uretilmedi; ChatGPT yaziyla cevap verdi: "
                                    + metin[:300])
            durtuldu = True
            onceki = ortak.mesaj_adedi(page, MESAJ)
            ortak.istemi_yaz(page, kutu, DURTME)
            ortak.gonder(page, kutu, GONDER)
            son_metin, son_degisim = "", time.time()
        page.wait_for_timeout(1500)

    if not yeni:
        # 🔴 Metin geldi ama gorsel gelmediyse bu BASARI DEGILDIR.
        raise HandlerHatasi(
            "gorsel uretilmedi (%.0f sn beklendi)%s"
            % (tavan, (" — arayuzun yaniti: " + son_metin[:300]) if son_metin else ""))

    dosyalar: list[tuple[str, bytes]] = []
    for sira, adres in enumerate(yeni[:4], start=1):
        ham = _indir(page, adres)
        if not ham or len(ham) < EN_AZ_GORSEL_BAYT:
            continue
        dosyalar.append(("gorsel-%d.png" % sira, ham))

    if not dosyalar:
        raise HandlerHatasi(
            "gorsel DOM'da goruldu (%d adet) ama indirilemedi ya da "
            "%d bayttan kucuk geldi" % (len(yeni), EN_AZ_GORSEL_BAYT))

    # Yanindaki metin varsa alinir, ama yoklugu hata DEGILDIR.
    try:
        metin = ortak.yanit_bekle(page, MESAJ, onceki, 15.0, durulma_s=1.0)
    except (ZamanAsimi, HandlerHatasi):
        metin = ""
    return {"metin": metin, "dosyalar": dosyalar}
