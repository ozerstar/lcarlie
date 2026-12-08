#!/usr/bin/env python3
"""Sahibe giden genel bildirim şablonunu (lcarlie_bildirim_v1) Meta'ya kurar.

Instagram DM devirleri, günlük özet gibi düğmesiz bilgilendirmeler içindir.
Kullanim: wa-bildirim-sablon-kur.py          (META_WHATSAPP_TOKEN ortamda)
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

SURUM = "v21.0"
SABLON_ADI = "lcarlie_bildirim_v1"
GOVDE = (
    "🔔 Jarvis bildirimi\n\n"
    "Konu: {{1}}\n"
    "Ayrıntı: {{2}}\n\n"
    "Panel: jarvis.lcarlie.shop"
)
ORNEK = ["Instagram: @ornek_hesap size devredildi", "Paket teklifini kabul etti, ekip kararı gerekiyor"]


def sablon_kur() -> dict:
    bilesenler = [
        {"type": "BODY", "text": GOVDE, "example": {"body_text": [ORNEK]}},
        {"type": "FOOTER", "text": "L’CARLIÉ | Jarvis"},
    ]
    waba = os.environ.get("META_WABA_ID", "2418585758581265")
    istek = urllib.request.Request(
        f"https://graph.facebook.com/{SURUM}/{waba}/message_templates", method="POST",
        data=urllib.parse.urlencode({
            "name": SABLON_ADI, "language": "tr", "category": "UTILITY",
            "components": json.dumps(bilesenler, ensure_ascii=False)}).encode())
    istek.add_header("Authorization", "Bearer " + os.environ["META_WHATSAPP_TOKEN"])
    try:
        with urllib.request.urlopen(istek, timeout=60) as yanit:
            return json.loads(yanit.read().decode())
    except urllib.error.HTTPError as hata:
        raise SystemExit(f"HTTP {hata.code}: {hata.read().decode()[:900]}") from None


if __name__ == "__main__":
    print(json.dumps(sablon_kur(), ensure_ascii=False, indent=2))
