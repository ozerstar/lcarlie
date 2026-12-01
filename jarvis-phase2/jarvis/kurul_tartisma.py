"""KURUL TARTIŞMASI — Claude, ChatGPT ve Gemini bir konuyu birlikte tartışır.

01.12.2026 sahip: "Bir konu tartışılması gerektiğinde tüm AI'lar tartışabilsin,
bu sistemi de kur." Üçü de sahibin aboneliğiyle sunucu Chrome'unda (Jarvis
projeleri içinde) çalışır; API kullanılmaz.

AKIŞ
  1. tur   her üye konuya kendi görüşünü yazar (birbirini görmeden)
  2. tur   her üye diğerlerinin görüşünü okur; katıldığı/katılmadığı noktaları
           gerekçesiyle yazar ve görüşünü günceller
  sentez   kurul başkanı (Claude → ChatGPT → Gemini, ilk cevap veren) ortak
           kararı, uzlaşılan ve ayrışan noktaları, önerilen adımı yazar

İSTEK KUYRUĞU
  Panel (jarvis-web kullanıcısı) arka plan işi başlatamaz; isteği
  state/kurul/bekleyen/<id>.json olarak bırakır. lcarlie-kurul.path dosyayı
  görünce scripts/kurul-tartisma.py çalışır, sonucu state/kurul/biten/'e yazar,
  sahibe bildirim ve e-posta gönderir.

SINIRLAR
  - En az iki üye 1. turda cevap vermezse kurul toplanmış sayılmaz (tek sesli
    "tartışma" sahibi yanıltırdı).
  - Claude web istemi 7.400 karakterle sınırlı: tura giren görüşler kısaltılır.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

UYELER = (("Claude", "claude_chat"), ("ChatGPT", "chatgpt_chat"), ("Gemini", "gemini_chat"))
BASKAN_SIRASI = ("claude_chat", "chatgpt_chat", "gemini_chat")
KOK = Path(os.environ.get("JARVIS_STATE_DIR", "/opt/lcarlie/jarvis-phase2/state")) / "kurul"
GORUS_TAVANI = 1600          # tura giren tek görüşün karakter tavanı
ZAMAN = float(os.environ.get("KURUL_UYE_ZAMAN", "420"))

# "kurul: ...", "tartışın: ...", "/kurul ..." -- mesajın BAŞINDA olmalı. Ayraç
# (iki nokta/tire) ŞART: "kurul ne zaman toplanıyor" bir soru, çağrı değil.
_TETIK = re.compile(r"^\s*(?:/(?:kurul|tart[ıi][sş][ıi]n)\s+"
                    r"|(?:kurul|tart[ıi][sş][ıi]n|kurula sor)\s*[:：\-–]\s*)(?P<konu>.{8,})$",
                    re.I | re.S)
_SONUC = re.compile(r"^\s*/?kurul (sonucu|sonuc|durumu|ne dedi)\b", re.I)


class KurulToplanamadi(RuntimeError):
    """Yeterli üye cevap vermedi."""


# ------------------------------------------------------------------ panel tarafı
def tetik(mesaj: str) -> str | None:
    """Mesaj bir kurul çağrısıysa konuyu döndürür."""
    m = _TETIK.match(mesaj or "")
    return m.group("konu").strip() if m else None


def sonuc_sorusu_mu(mesaj: str) -> bool:
    return bool(_SONUC.match(mesaj or ""))


def istek_birak(konu: str, isteyen: str = "panel") -> str:
    """İsteği kuyruğa atomik yazar, kimliğini döndürür."""
    kimlik = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    bekleyen = KOK / "bekleyen"
    bekleyen.mkdir(parents=True, exist_ok=True)
    gecici = bekleyen / (".%s.tmp" % kimlik)
    gecici.write_text(json.dumps({"id": kimlik, "konu": konu[:6000], "isteyen": isteyen,
                                  "olusturuldu": datetime.now(timezone.utc).isoformat()},
                                 ensure_ascii=False), encoding="utf-8")
    os.replace(gecici, bekleyen / (kimlik + ".json"))
    return kimlik


def son_sonuc() -> dict | None:
    """En son biten kurulun kaydı; yoksa (bekleyen/çalışan varsa durumu) None."""
    biten = sorted((KOK / "biten").glob("*.json")) if (KOK / "biten").is_dir() else []
    if not biten:
        return None
    try:
        return json.loads(biten[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def bekleyen_sayisi() -> int:
    return sum(len(list((KOK / d).glob("*.json"))) for d in ("bekleyen", "calisan") if (KOK / d).is_dir())


# ------------------------------------------------------------------ toplantı
def _sor(hedef: str, istem: str) -> str:
    from . import providers
    metin, *_ = providers._tarayici_web(hedef, [{"role": "user", "content": istem}], 2000)
    return (metin or "").strip()


def _paralel(gorevler: list[tuple[str, str, str]]) -> dict[str, str | None]:
    """[(ad, hedef, istem)] -> {ad: cevap|None}. Biri düşerse diğerleri sürer."""
    def bir(g):
        ad, hedef, istem = g
        try:
            return ad, _sor(hedef, istem)
        except Exception as hata:  # noqa: BLE001 - üye düşerse kurul onsuz sürer
            print("kurul: %s cevap vermedi: %s" % (ad, str(hata)[:160]))
            return ad, None
    with ThreadPoolExecutor(max_workers=len(gorevler)) as havuz:
        return dict(havuz.map(bir, gorevler))


def _kisa(metin: str) -> str:
    metin = re.sub(r"\s+\n", "\n", metin or "").strip()
    return metin if len(metin) <= GORUS_TAVANI else metin[:GORUS_TAVANI].rsplit(" ", 1)[0] + " …"


def toplan(konu: str, baglam: str = "") -> dict[str, Any]:
    baslangic = time.time()
    b = ("\n\nBAĞLAM:\n" + baglam.strip()[:2500]) if baglam.strip() else ""
    tur1 = _paralel([(ad, hedef, (
        "JARVIS TARTIŞMA KURULU — 1. TUR\n"
        "Kurulda Claude, ChatGPT ve Gemini var; sen %s üyesisin. Konu L'CARLIÉ sahibinin sorusu.\n\n"
        "KONU: %s%s\n\n"
        "Kendi görüşünü bağımsız ver. En fazla 220 kelime, Türkçe, şu başlıklarla:\n"
        "GÖRÜŞ: (tek cümle)\nGEREKÇE: (en fazla 4 madde)\nRİSK: (en fazla 2 madde)\nÖNERİ: (somut sonraki adım)"
    ) % (ad, konu, b)) for ad, hedef in UYELER])
    gelen = {ad: c for ad, c in tur1.items() if c}
    if len(gelen) < 2:
        raise KurulToplanamadi("1. turda yalnız %d üye cevap verdi (%s)" % (len(gelen), ", ".join(gelen) or "hiçbiri"))

    tur2_gorev = []
    for ad, hedef in UYELER:
        if ad not in gelen:
            continue
        digerleri = "\n\n".join("— %s:\n%s" % (a, _kisa(c)) for a, c in gelen.items() if a != ad)
        tur2_gorev.append((ad, hedef, (
            "JARVIS TARTIŞMA KURULU — 2. TUR (sen %s)\n\nKONU: %s\n\n"
            "Senin 1. tur görüşün:\n%s\n\nDiğer üyelerin görüşleri:\n%s\n\n"
            "Diğerlerini dürüstçe değerlendir: haklı oldukları yeri kabul et, katılmadığın yeri "
            "gerekçesiyle söyle, görüşünü güncelle. En fazla 200 kelime, Türkçe, şu başlıklarla:\n"
            "KATILDIĞIM: \nKATILMADIĞIM: \nGÜNCEL GÖRÜŞÜM: "
        ) % (ad, konu, _kisa(gelen[ad]), digerleri)))
    tur2 = _paralel(tur2_gorev)

    ozet = "\n\n".join("=== %s ===\n1. tur:\n%s\n\n2. tur:\n%s" % (
        ad, _kisa(gelen[ad]), _kisa(tur2.get(ad) or "(2. turda cevap vermedi)")) for ad in gelen)
    sentez_istemi = (
        "JARVIS TARTIŞMA KURULU — SENTEZ. Sen kurul başkanısın.\n\nKONU: %s\n\nKURUL TUTANAĞI:\n%s\n\n"
        "Sahibe gidecek kararı yaz. Türkçe, düz ve nedenli; iç terim kullanma. Başlıklar:\n"
        "ORTAK KARAR: (2-3 cümle)\nUZLAŞILAN NOKTALAR: (madde)\n"
        "AYRIŞAN NOKTALAR: (kim ne dedi, kısa)\nÖNERİLEN ADIM: (somut, sırayla)\n"
        "BELİRSİZLİK: (neyi bilmiyoruz, nasıl öğreniriz)\nEn fazla 350 kelime."
    ) % (konu, ozet)
    if len(sentez_istemi) > 7000:   # Claude web tavanı 7.400
        sentez_istemi = sentez_istemi[:6900]
    sentez, baskan = None, None
    for hedef in BASKAN_SIRASI:
        try:
            sentez = _sor(hedef, sentez_istemi)
        except Exception as hata:  # noqa: BLE001
            print("kurul: başkan %s düştü: %s" % (hedef, str(hata)[:160]))
            continue
        if sentez:
            baskan = dict((h, a) for a, h in UYELER)[hedef]
            break
    if not sentez:
        raise KurulToplanamadi("sentez yazılamadı (üç başkan adayı da düştü)")
    return {"konu": konu, "uyeler": list(gelen), "tur1": gelen, "tur2": tur2,
            "baskan": baskan, "sentez": sentez, "sure_sn": round(time.time() - baslangic)}
