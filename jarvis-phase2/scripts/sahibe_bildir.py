"""Sahibe kısa bildirim: önce WhatsApp şablonu (lcarlie_bildirim_v1), olmazsa e-posta.

Instagram DM devirleri, yorum devirleri ve günlük özet bunu kullanır (09.12.2026 sahip:
"devredilenler bana gelsin"). Web Push'a abone olunmadığı için push yetmiyordu.
Şablon değerinde satır sonu olamaz (Meta 132000); satırlar " · " ile birleştirilir.
"""
from __future__ import annotations

import re

SABLON = "lcarlie_bildirim_v1"


def _tek_satir(metin: str, sinir: int) -> str:
    metin = re.sub(r"\s*[\r\n\t]+\s*", " · ", str(metin or "")).strip(" ·")
    metin = re.sub(r" {2,}", " ", metin)
    return (metin[: sinir - 1] + "…") if len(metin) > sinir else (metin or "-")


def bildir(konu: str, ayrinti: str) -> str:
    """Gönderildiği yolu döndürür ('whatsapp' / 'eposta'); ikisi de düşerse hata fırlatır."""
    from jarvis import haberci, whatsapp

    try:
        whatsapp.sablon_gonder(haberci.SAHIP_TELEFON, SABLON,
                               [_tek_satir(konu, 120), _tek_satir(ayrinti, 900)],
                               onay_kaynagi=whatsapp.ONAY_OTOMATIK)
        return "whatsapp"
    except Exception as wa:  # noqa: BLE001 - şablon onaysızken e-postaya düş
        try:
            haberci.eposta_gonder("[Jarvis] " + konu, ayrinti)
            return "eposta"
        except Exception as ep:  # noqa: BLE001
            raise RuntimeError("bildirim gitmedi — whatsapp: %s | eposta: %s"
                               % (str(wa)[:80], str(ep)[:80])) from None
