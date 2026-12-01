# -*- coding: utf-8 -*-
"""gemini_chat — Gemini web arayuzunde metin uretir.

01.12.2026 sahip: "Claude tukenirse ChatGPT, o da tukenirse Gemini devreye
girsin; Chrome'da Gemini uyeligimiz var." Giris yalniz sunucu Chrome'unda
yapildi; pc1-chrome bu hedefi ALMAZ (core.ai_orchestrator_config
tarayici_worker_hedefleri).

Seciciler 01.12.2026'da sunucu Chrome'unda olculdu: yazma kutusu Quill
editoru (rich-textarea), cevap model-response icindeki message-content.
"""
from __future__ import annotations

import os

from handlers import ortak

ADRES = "https://gemini.google.com/app"


def proje_adresi() -> str:
    """Jarvis Gem'i varsa yeni sohbet orada acilir; ayar her iste okunur."""
    return os.environ.get("TARAYICI_GEMINI_PROJE") or ADRES


KUTU = (
    'rich-textarea div[contenteditable="true"]',
    'div.ql-editor[contenteditable="true"]',
    'div[contenteditable="true"][aria-label*="istem" i]',
    'div[contenteditable="true"][aria-label*="prompt" i]',
)

GONDER = (
    'button[aria-label="Mesaj gönder"]',
    'button[aria-label*="Send message" i]',
    'button.send-button',
)

# Asistan mesajlari. message-content "Gemini şunu dedi:" basligini icermez.
MESAJ = (
    "model-response message-content",
    "model-response .markdown",
    "model-response",
)

ZAMAN_ASIMI_S = 240.0
YENI_SOHBET = "[YENI_SOHBET]"


def calistir(page, is_: dict, zaman_asimi_s: float | None = None) -> dict:
    tavan = float(zaman_asimi_s or ZAMAN_ASIMI_S)
    yeni_sohbet = is_["istem"].startswith(YENI_SOHBET)
    if yeni_sohbet:
        is_ = dict(is_, istem=is_["istem"][len(YENI_SOHBET):].strip())
    if yeni_sohbet or "gemini.google.com" not in (page.url or ""):
        page.goto(proje_adresi(), wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1500)
    ortak.kapiyi_gec(page)

    kutu = ortak.ilk_bulunan(page, KUTU)
    onceki = ortak.mesaj_adedi(page, MESAJ)

    ortak.istemi_yaz(page, kutu, is_["istem"])
    ortak.gonder(page, kutu, GONDER)

    metin = ortak.yanit_bekle(page, MESAJ, onceki, tavan)
    return {"metin": metin, "dosyalar": []}
