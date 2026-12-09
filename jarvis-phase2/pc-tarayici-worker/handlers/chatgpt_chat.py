# -*- coding: utf-8 -*-
"""chatgpt_chat — ChatGPT web arayuzunde metin uretir.

ARAYUZE DOKUNAN TEK YER BURASI.
"""
from __future__ import annotations

import os

from handlers import ortak

ADRES = "https://chatgpt.com/"
# 01.12.2026 sahip: işler dağılmasın, "Jarvis – L'CARLIÉ" projesinde toplansın;
# proje talimatı (orkestrasyon, cevap biçimi, mevzuat) her sohbete bağlam olur.


def proje_adresi() -> str:
    """İşçi .env'i handler içe aktarıldıktan sonra okur; ayar her işte okunur."""
    return os.environ.get("TARAYICI_CHATGPT_PROJE") or ADRES

KUTU = (
    "#prompt-textarea",
    'div[contenteditable="true"]#prompt-textarea',
    'textarea[data-id="root"]',
    'div[contenteditable="true"]',
)

GONDER = (
    'button[data-testid="send-button"]',
    'button[aria-label*="Send prompt" i]',
    'button[aria-label*="Mesaj gonder" i]',
)

MESAJ = (
    'div[data-message-author-role="assistant"]',
    "div.agent-turn",
    'article[data-testid^="conversation-turn"]',
)
ASISTAN_MESAJI = MESAJ[:2]

ZAMAN_ASIMI_S = 360.0          # yaratıcı istem üretimi uzun sürebilir; 420 sn iş kirası içinde kalır


YENI_SOHBET = "[YENI_SOHBET]"   # blog hattı: uzun metin, ayrı sekme + yeni sohbet
UZUN_ZAMAN_ASIMI_S = 1500.0     # 1.300+ kelimelik yazı/çeviri; kira 1800 sn (tarayici-kapi)
DURDUR = ('button[data-testid="stop-button"]', 'button[aria-label*="Stop" i]',
          'button[aria-label*="Durdur" i]')


def calistir(page, is_: dict, zaman_asimi_s: float | None = None) -> dict:
    istem = is_["istem"]
    if not istem.startswith(YENI_SOHBET):
        return _uret(page, is_, float(zaman_asimi_s or ZAMAN_ASIMI_S), uzun=False)
    # 25.11.2026: blog yazısı/çevirisi Gemini yerine burada üretilir; her iş
    # YENİ sohbette başlar ki önceki işin bağlamı karışmasın.
    # 09.12.2026 sahip: "sürekli yeni pencere açmana gerek yok, aynı sayfada
    # yapabilirsin." Yeni sekme açılmaz; aynı sekme projenin yeni sohbetine gider.
    page.goto(proje_adresi(), wait_until="domcontentloaded", timeout=60000)
    return _uret(page, dict(is_, istem=istem[len(YENI_SOHBET):].strip()),
                 float(zaman_asimi_s or UZUN_ZAMAN_ASIMI_S), uzun=True)


def _uret(page, is_: dict, tavan: float, uzun: bool) -> dict:

    # Aynı tarayıcı sekmesini ve sohbeti sürdür; yalnız yanlış/boş sayfadaysa yönlen.
    if "chatgpt.com" not in (page.url or ""):
        page.goto(ADRES, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1200)
    ortak.kapiyi_gec(page)

    kutu = ortak.ilk_bulunan(page, KUTU)
    onceki = ortak.mesaj_adedi(page, MESAJ)
    onceki_metin = _son_asistan_metin(page)

    # 01.12.2026: görsel inceleme Gemini görme yerine burada yapılır; işin girdi
    # dosyaları (sunucudaki görseller) sohbete eklenir. Yükleme küçük resmi
    # oluşmadan gönderilirse ChatGPT görseli görmeden cevaplar: dosya başına bekle.
    girdiler = [str(p) for p in (is_.get("local_input_files") or [])]
    if girdiler:
        from hatalar import HandlerHatasi
        alan = page.locator('input[type="file"]')
        if alan.count() == 0:
            raise HandlerHatasi("ChatGPT ek dosya alani bulunamadi")
        alan.last.set_input_files(girdiler)
        page.wait_for_timeout(2500 + 1500 * len(girdiler))

    ortak.istemi_yaz(page, kutu, is_["istem"])
    ortak.gonder(page, kutu, GONDER)

    # A conversation can virtualize/reuse assistant DOM nodes. Detect the new
    # reply by both message count and last assistant text, then require it to settle.
    import time
    bitis = time.monotonic() + tavan
    son_metin = ""
    son_degisim = 0.0
    while time.monotonic() < bitis:
        sebep = ortak.insan_gerekli_mi(page)
        if sebep:
            from hatalar import InsanGerekli
            raise InsanGerekli(sebep)
        adet = ortak.mesaj_adedi(page, MESAJ)
        metin = _son_asistan_metin(page)
        yeni_yanit = metin and (adet > onceki or metin != onceki_metin)
        # 08.12.2026 OLCULDU: model zinciri cevabi "JARVIS_CEVAP_SONU" satiriyla
        # biter. Isaret gelmis ve uretim durmussa cevap kesin bitmistir; metnin
        # 10 sn durulmasini beklemek tek kelimelik cevabi da 10 sn geciktiriyordu.
        if uzun and yeni_yanit and "JARVIS_CEVAP_SONU" in metin and not _uretiyor_mu(page):
            kod = _son_kod_blogu(page)
            if kod.rstrip().endswith("JARVIS_CEVAP_SONU"):
                return {"metin": kod, "dosyalar": []}
        if yeni_yanit and metin == son_metin and time.monotonic() - son_degisim >= (10 if uzun else 3):
            # Uzun işte düşünme/arama sırasında metin 10 sn'den uzun durabilir:
            # durdur düğmesi görünürken yanıt bitmiş sayılmaz.
            if not uzun:
                return {"metin": metin, "dosyalar": []}
            # Web araması sırasında ("Searching 46 websites") durdur düğmesi
            # görünmeyebilir ve metin dakikalarca durur (26.11 iş 408 erken
            # döndü). Uzun iş JSON kod bloğu ister: blok gelene dek beklenir.
            kod = "" if _uretiyor_mu(page) else _son_kod_blogu(page)
            if kod:
                return {"metin": kod, "dosyalar": []}
        if yeni_yanit and metin != son_metin:
            son_metin = metin
            son_degisim = time.monotonic()
        page.wait_for_timeout(700)
    if son_metin and uzun:
        # Kod bloğu hiç gelmedi: çağıran (blog hattı) JSON ayıklayamayıp
        # HATA'ya düşer; metin yine de görünür kalsın.
        return {"metin": _son_kod_blogu(page) or son_metin, "dosyalar": []}
    if son_metin:
        raise TimeoutError("GPT yanıtı süre içinde durulmadı; kısmi yanıt teslim edilmedi")
    raise TimeoutError("GPT Work yanıtı süre içinde alınamadı")


def _son_asistan_metin(page) -> str:
    for secici in ASISTAN_MESAJI:
        try:
            loc = page.locator(secici)
            if loc.count():
                metin = (loc.last.inner_text(timeout=5000) or "").strip()
                if metin:
                    return metin
        except Exception:  # noqa: BLE001 - fall through to the next known message selector
            continue

    # The current ChatGPT Work UI no longer exposes these message selectors in
    # some layouts. Read the rendered conversation text as a fallback so Jarvis
    # can still capture a visible GPT answer without interacting with the UI.
    try:
        govde = (page.locator("body").inner_text(timeout=5000) or "").strip()
    except Exception:  # noqa: BLE001
        return ""

    baslangiclar = ("ChatGPT dedi:", "ChatGPT said:", "ChatGPT:")
    bas = max((govde.rfind(x) for x in baslangiclar), default=-1)
    if bas < 0:
        return ""
    metin = govde[bas:]
    for bitis in ("\nDüzenle\n", "\nSon yanıt\n", "\nKopyala\n", "\nPaylaş\n"):
        konum = metin.find(bitis)
        if konum >= 0:
            metin = metin[:konum]
    return metin.split(":", 1)[-1].strip()


def _uretiyor_mu(page) -> bool:
    for secici in DURDUR:
        try:
            loc = page.locator(secici)
            if loc.count() and loc.first.is_visible():
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _son_kod_blogu(page) -> str:
    """Son asistan mesajındaki en uzun kod bloğu (JSON/HTML işlenmeden, ham)."""
    try:
        # 28.11.2026 OLCULDU: ChatGPT arayuzu degisti; asistan mesaj kapsayicisi
        # (data-message-author-role) artik yok ama kod blogu <pre> olarak duruyor.
        # Kapsayici bulunamazsa sayfadaki bloklara bakilir ([YENI_SOHBET] islerinde
        # sayfada yalniz bu isin yaniti vardir). Kapsayicisiz okumada blok ancak
        # kapanmis bir JSON degeriyle bitiyorsa teslim edilir (yarim yanit donmesin).
        kapsam, kapsayici_var = page, False
        for secici in ASISTAN_MESAJI:
            loc = page.locator(secici)
            if loc.count():
                kapsam, kapsayici_var = loc.last, True
                break
        bloklar = kapsam.locator("pre code")
        if not bloklar.count():
            bloklar = kapsam.locator("pre")
        if not bloklar.count():
            # 01.12.2026 OLCULDU: yeni duzende kod blogu <pre> degil,
            # div[data-code-block] icindeki <code> ogesidir.
            bloklar = kapsam.locator("div[data-code-block] code")
        metinler = [(bloklar.nth(i).inner_text(timeout=5000) or "").strip() for i in range(bloklar.count())]
        if not metinler:
            return ""
        en_uzun = metinler[-1] if not kapsayici_var else max(metinler, key=len)
        # 01.12.2026: model zinciri cevabi JSON degil, isaret satiriyla biter.
        if not kapsayici_var and not en_uzun.rstrip().endswith(("}", "]", "JARVIS_CEVAP_SONU")):
            return ""
        return en_uzun
    except Exception:  # noqa: BLE001
        return ""
