# -*- coding: utf-8 -*-
"""claude_chat — Claude web arayuzunde metin uretir.

ARAYUZE DOKUNAN TEK YER BURASI. Secici bayatlarsa duzeltilecek dosya bu.
Her secici bir LISTE: arayuz degisince hepsi birden kirilmasin.
"""
from __future__ import annotations

import os

from handlers import ortak

ADRES = "https://claude.ai/new"
# 01.12.2026 sahip: işler dağılmasın, "Jarvis – L'CARLIÉ" projesinde toplansın;
# proje talimatı (orkestrasyon, cevap biçimi, mevzuat) her sohbete bağlam olur.


def proje_adresi() -> str:
    """İşçi .env'i handler içe aktarıldıktan sonra okur; ayar her işte okunur."""
    return os.environ.get("TARAYICI_CLAUDE_PROJE") or ADRES

# Yazma kutusu. Claude bir contenteditable div kullanir.
KUTU = (
    'div[contenteditable="true"][translate="no"]',
    'div.ProseMirror[contenteditable="true"]',
    'div[contenteditable="true"]',
    'textarea[placeholder*="Claude" i]',
)

GONDER = (
    'button[aria-label="Send message"]',
    'button[aria-label*="Send" i]',
    'button[type="submit"]:has(svg)',
)

# Asistan mesajlari.
MESAJ = (
    'div[data-testid="assistant-message"]',
    "div.font-claude-message",
    'div[data-is-streaming="false"] div.font-claude-response',
    'div[class*="font-claude"]',
)

ZAMAN_ASIMI_S = 180.0          # sohbet: 3 dk (sartname)
YENI_SOHBET = "[YENI_SOHBET]"


def calistir(page, is_: dict, zaman_asimi_s: float | None = None) -> dict:
    tavan = float(zaman_asimi_s or ZAMAN_ASIMI_S)

    # 01.12.2026: model zinciri işleri "[YENI_SOHBET]" ile gelir; önceki işin
    # sohbeti bağlama karışmasın diye her biri yeni sohbette üretilir.
    yeni_sohbet = is_["istem"].startswith(YENI_SOHBET)
    if yeni_sohbet:
        is_ = dict(is_, istem=is_["istem"][len(YENI_SOHBET):].strip())
    # Aynı tarayıcı sekmesini ve sohbeti sürdür; yalnız yanlış/boş sayfadaysa yönlen.
    if yeni_sohbet or "claude.ai" not in (page.url or ""):
        page.goto(proje_adresi(), wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1200)
    ortak.kapiyi_gec(page)

    kutu = ortak.ilk_bulunan(page, KUTU)
    onceki = ortak.mesaj_adedi(page, MESAJ)

    ortak.istemi_yaz(page, kutu, is_["istem"])
    ortak.gonder(page, kutu, GONDER)

    metin = ortak.yanit_bekle(page, MESAJ, onceki, tavan)
    return {"metin": metin, "dosyalar": []}
