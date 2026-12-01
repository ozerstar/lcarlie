"""WEB ARAMA — Gemini Google Search grounding'in yerine açık Chrome'daki ChatGPT/Claude.

01.12.2026 sahip: "Gemini kredisi kullanan tüm işleri ya açık kaynağa ya da Chrome
üzerinden GPT veya Claude görevlerine yükle." Gemini ön ödeme kredisi bitti (402);
araştırma, rakip fiyat, basın taraması, kreatif brif ve sohbet ajanının web aracı
hep Gemini'nin google_search aracına bağlıydı ve hepsi sessizce boş dönüyordu.

NE YAPAR
Soruyu PC-1'deki Chrome'da ChatGPT'ye (düşerse Claude'a) iş olarak verir,
"web'de ara, özetle, gerçekten açtığın sayfaların tam adreslerini ver" der,
cevabı JSON olarak okur. Model zinciri ile aynı kuyruk (core.tarayici_isi) ve
aynı işaret satırları kullanılır (providers._web_istem/_web_cevap); iş okunduktan
sonra onay kuyruğuna düşmesin diye kapatılır.

SINIRLAR
- 30-120 sn sürer: toplu işler için uygun; sohbette araç olarak beklenir.
- PC-1 kapalıysa ya da kuyruk doluysa AramaYok fırlatır; çağıran kendi yedeğine
  (DuckDuckGo vb.) iner ya da "web araştırması yapılamadı" der. Uydurma kaynak yok:
  adres listesi yalnız http(s) ve biçimce geçerli adreslerden oluşur.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse

from . import providers

HEDEFLER = ("chatgpt_chat", "claude_chat", "gemini_chat")
_URL = re.compile(r"https?://[^\s\"'<>)\]]+")
_IZ_PARAM = re.compile(r"^(utm_|fbclid|gclid|srsltid)")


class AramaYok(RuntimeError):
    """Web araması yapılamadı (işçi yok, kuyruk dolu, süre doldu, biçimsiz cevap)."""


def _temiz_url(u: str) -> str:
    u = u.rstrip(".,;:")
    try:
        p = urllib.parse.urlsplit(u)
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.netloc or "." not in p.netloc:
        return ""
    sorgu = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(p.query)
                                    if not _IZ_PARAM.match(k)])
    return urllib.parse.urlunsplit((p.scheme, p.netloc, p.path, sorgu, ""))


def _istem(soru: str, adet: int, talimat: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": (
        "WEB'DE GÜNCEL ARAMA YAP (arama aracını mutlaka kullan, bilgiyi ezberden verme).\n\n"
        "SORU: " + soru.strip() + "\n\n"
        + (talimat.strip() + "\n\n" if talimat else "")
        + "Cevabı YALNIZ şu JSON olarak ver, başka metin yazma:\n"
        '{"ozet": "Türkçe, tarih ve rakamlarla özet", '
        '"kaynaklar": [{"baslik": "sayfa başlığı", "url": "https://tam-adres"}]}\n'
        "Kaynaklar: en fazla %d tane, yalnız GERÇEKTEN açtığın sayfaların tam adresi; "
        "adres uydurma, ana sayfa yerine ilgili alt sayfayı ver." % adet)}]


def _calistir(hedef: str, mesajlar: list[dict[str, str]], zaman: float,
              dosyalar: list[str] | None = None) -> str:
    from . import tarayici
    istem = providers._web_istem(mesajlar)
    if len(istem) > providers.WEB_ISTEM_TAVANI[hedef]:
        raise AramaYok("istem çok uzun")
    n = tarayici.nabiz()
    yas = n.get("yas_s")
    if yas is None or float(yas) > float(os.environ.get("JARVIS_WEB_NABIZ_TAVAN", "1900")):
        raise AramaYok("PC-1 tarayıcı işçisi görünmüyor (%s)" % n.get("durum"))
    sayi = tarayici.sayim().get("sayilar") or {}
    if int(sayi.get("BEKLIYOR") or 0) + int(sayi.get("CALISIYOR") or 0) > int(
            os.environ.get("JARVIS_WEB_KUYRUK_TAVAN", "8")):
        raise AramaYok("tarayıcı kuyruğu dolu")
    ozet = hashlib.sha256(istem.encode("utf-8")).hexdigest()[:20]
    is_id = int(tarayici.enqueue_browser_task(
        istem, hedef, input_files=dosyalar or None, requested_by="web-arama",
        idempotency_key="wa:%s:%d" % (ozet, time.time_ns()), uyum_kapisi=False)["is_id"])
    bitis = time.time() + zaman
    durum = None
    while time.time() < bitis:
        time.sleep(float(os.environ.get("JARVIS_WEB_YOKLAMA_S", "5")))
        d = tarayici.isi_sonucu(is_id) or {}
        durum = d.get("durum")
        if durum in ("BITTI", "SUNULDU"):
            if durum == "BITTI":
                providers._web_kapat(tarayici, is_id)
            try:
                return providers._web_cevap(d.get("sonuc_metin") or "")
            except providers.WebKullanilamaz as h:
                raise AramaYok(str(h)) from None
        if durum in ("HATA", "INSAN_GEREKLI"):
            providers._web_kapat(tarayici, is_id)
            raise AramaYok("iş %d %s" % (is_id, durum))
    raise AramaYok("iş %d süre içinde bitmedi (%s)" % (is_id, durum))


def cevabi_coz(metin: str, adet: int) -> dict:
    """Model cevabından özet + kaynak listesi. JSON bozuksa metindeki adresler alınır."""
    ozet, ham = metin.strip(), []
    try:
        d = json.loads(metin[metin.index("{"):metin.rindex("}") + 1])
        ozet = str(d.get("ozet") or "").strip()
        for k in d.get("kaynaklar") or []:
            if isinstance(k, dict):
                ham.append((str(k.get("baslik") or "").strip(), str(k.get("url") or "")))
            elif isinstance(k, str):
                ham.append(("", k))
    except (ValueError, AttributeError):
        ham = [("", u) for u in _URL.findall(metin)]
    kaynaklar, gorulen = [], set()
    for baslik, u in ham:
        u = _temiz_url(u)
        if u and u not in gorulen:
            gorulen.add(u)
            kaynaklar.append({"baslik": baslik[:200], "url": u})
    return {"ozet": ozet, "kaynaklar": kaynaklar[:adet]}


def ara(soru: str, *, adet: int = 8, talimat: str = "", zaman: float | None = None) -> dict:
    """{"ozet", "kaynaklar": [{"baslik","url"}], "saglayici"} döner; olmazsa AramaYok."""
    zaman = zaman or float(os.environ.get("WEB_ARAMA_ZAMAN", "300"))
    hatalar = []
    for hedef in HEDEFLER:
        try:
            sonuc = cevabi_coz(_calistir(hedef, _istem(soru, adet, talimat), zaman), adet)
        except AramaYok as h:
            hatalar.append("%s: %s" % (hedef, h))
            if "görünmüyor" in str(h) or "kuyruk dolu" in str(h):
                break                     # ikinci hedef de aynı işçiye gider
            continue
        if sonuc["ozet"] or sonuc["kaynaklar"]:
            sonuc["saglayici"] = hedef.replace("_chat", "_web")
            return sonuc
        hatalar.append("%s: boş cevap" % hedef)
    raise AramaYok("; ".join(hatalar) or "web araması yapılamadı")


def adresler(soru: str, adet: int = 8, **kw) -> list[str]:
    """Yalnız kaynak adresleri (arama dizini olarak kullananlar için)."""
    return [k["url"] for k in ara(soru, adet=adet, **kw)["kaynaklar"]]


def metin_ve_kaynaklar(soru: str, *, talimat: str = "", adet: int = 10,
                       bicim: str = "url") -> tuple[str, list[str]]:
    """Eski Gemini grounding fonksiyonlarının (metin, kaynaklar) dönüşüyle aynı biçim.

    bicim="url": kaynak adresleri · bicim="baslik": "başlık — adres" (başlık yoksa adres).
    Arama yapılamazsa ("", []) döner: çağıranların hepsi kaynaksız cevabı zaten atar.
    """
    try:
        r = ara(soru, adet=adet, talimat=talimat)
    except AramaYok as h:
        print("web araması yapılamadı:", h)
        return "", []
    if bicim == "baslik":
        return r["ozet"], [("%s — %s" % (k["baslik"], k["url"])) if k["baslik"] else k["url"]
                           for k in r["kaynaklar"]]
    return r["ozet"], [k["url"] for k in r["kaynaklar"]]


def gorsel_sor(istem: str, dosyalar: list[str], *, zaman: float | None = None) -> str:
    """Görselleri Chrome'daki ChatGPT'ye ekleyip sorar, cevap metnini döner.

    01.12.2026: Gemini görme (inline_data) yerine. Dosyalar SUNUCUDAKİ yollar;
    PC-1 işçisi onları indirip sohbete ekler (handlers/chatgpt_chat.py). Claude
    web işleyicisi dosya eklemez, bu yüzden yalnız ChatGPT. Olmazsa AramaYok.
    """
    zaman = zaman or float(os.environ.get("WEB_GORME_ZAMAN", "420"))
    return _calistir("chatgpt_chat", [{"role": "user", "content": istem}], zaman,
                     dosyalar=[str(d) for d in dosyalar])
