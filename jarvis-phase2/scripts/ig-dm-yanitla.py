#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""INSTAGRAM DM OTOMATİK CEVAP — düşünerek, hazır kalıp olmadan.

08.12.2026 sahip: "otomatik gitmesi lazım ama düşünerek cevap verilmesi lazım,
hazır cevap değil." Bilgisayar kapansa da çalışsın diye sunucuda, timer ile.

AKIŞ (her tur)
  Graph API'den son IG konuşmaları -> son mesajı MÜŞTERİDEN gelen ve 24 saat
  penceresinde olanlar -> geçmiş + takipçi sayısı modele (providers.generate,
  muhakeme kademesi = Claude/ChatGPT web) -> karar CEVAP / DEVRET / SESSIZ ->
  kapılar -> /me/messages ile gönder. DEVRET sahibe Web Push olarak gider.

KAPILAR (model ne derse desin kod uygular)
  1. Anahtar: IG_DM_OTOMATIK=1 değilse GÖNDERMEZ (kuru koşu, deftere yazar).
  2. Mevzuat: compliance.review BLOCKED -> DEVRET.
  3. Fiyat / kod: metinde TL tutarı ya da UGC kodu varsa -> DEVRET.
     (Fiyat ve kod modelin uyduracağı türden olgulardır; ürün sayfasına yönlendirilir.)
  4. Uzunluk ve boşluk; konuşma başına günde en çok GUNLUK_TAVAN otomatik cevap.
  5. Her müşteri mesajı tek kez işlenir (state/ig-dm/islenen.json).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import string
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "webconsole"))
# Sahip 01.12: "API olmasın" -- cevabı Chrome'daki Claude/ChatGPT yazar.
os.environ.setdefault("JARVIS_WEB_MODEL", "1")
os.environ.setdefault("JARVIS_SUREC_SAGLAYICILARI", "claude_web,chatgpt_web")
os.environ.setdefault("JARVIS_WEB_MODEL_ZAMAN", "180")
os.environ.setdefault("JARVIS_MEMORY_TRANSPORT", "local-docker")   # sunucunun kendisinde koşar

from jarvis import compliance, providers, tarayici  # noqa: E402

import ig_reels  # noqa: E402  (aynı klasör)


def _en_taze_nabiz() -> dict:
    """tarayici.nabiz() ada göre İLK işçiye bakıyor (01.12'den beri susan pc1-chrome);
    canlı sunucu-chrome varken web modeli 'yok' sanılıyor. Bu süreç için en taze
    nabız esas alınır. Ortak modül değiştirilmedi (sahip kararı bekliyor)."""
    try:
        satirlar = tarayici._psql("SELECT worker || '|' || yas_s FROM core.tarayici_nabiz_oku();",
                                  "ai_reader")
    except Exception as h:  # noqa: BLE001
        return {"durum": "OKUNAMADI", "sebep": str(h)[:200], "worker": None, "yas_s": None}
    if not satirlar:
        return {"durum": "RAPOR_YOK", "worker": None, "yas_s": None, "sebep": "nabız yok"}
    worker, _, yas = min((s.partition("|") for s in satirlar), key=lambda p: float(p[2] or "inf"))
    yas_s = float(yas or 0)
    durum = "BAYAT" if yas_s > tarayici.NABIZ_BAYAT_ESIGI_S else "TAZE"
    return {"durum": durum, "worker": worker, "yas_s": yas_s, "sebep": None}


tarayici.nabiz = _en_taze_nabiz

API = "https://graph.facebook.com/v21.0/"
DURUM = Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "ig-dm"
ISLENEN = DURUM / "islenen.json"
DEFTER = DURUM / "defter.jsonl"
TABAN = DURUM / "baslangic.txt"

TUR_TAVANI = int(os.environ.get("IG_DM_TUR_TAVANI", "4"))        # tur başına konuşma
GUNLUK_TAVAN = int(os.environ.get("IG_DM_GUNLUK_TAVAN", "6"))    # konuşma başına/gün
BEKLEME_S = int(os.environ.get("IG_DM_BEKLEME_S", "45"))         # müşteri yazıyor olabilir
TAKIPCI_SINIRI = 20000
GUVEN_ORANI = 0.25          # son Reels izlenme ortancası / takipçi; altı = takipçi şüpheli
ETKILESIM_ORANI = 0.01      # (beğeni+yorum)/izlenme; altı = izlenme satın alınmış (sahip 09.12)
REELS = DURUM / "reels.json"
KODLAR = DURUM / "kodlar.json"      # kişi -> verilen %70 kodu (kişi başı tek kod)
KOD_BITIS = os.environ.get("IG_DM_KOD_BITIS", "2026-12-31T23:59:00+03:00")
KOD_YER = "{KOD}"
ISTEM_TAVANI = 7200
PENCERE = timedelta(hours=23, minutes=50)

TUTAR = re.compile(r"\d[\d.,]*\s*(tl|₺|lira)|₺\s*\d", re.I)
KOD = re.compile(r"\bUGC[A-Z0-9]{5,}\b")


# ---------------------------------------------------------------- yardımcılar
def ayarlar() -> dict[str, str]:
    env: dict[str, str] = {}
    for satir in Path("/opt/lcarlie/n8n/.env").read_text().splitlines():
        if "=" in satir and not satir.lstrip().startswith("#"):
            k, v = satir.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def graph(yol: str, jeton: str, params: dict | None = None, govde: dict | None = None) -> dict:
    q = dict(params or {})
    q["access_token"] = jeton
    url = API + yol + "?" + urllib.parse.urlencode(q)
    veri = json.dumps(govde).encode() if govde is not None else None
    istek = urllib.request.Request(url, data=veri, method="POST" if govde is not None else "GET",
                                   headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(istek, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as h:
        # Hata gövdesinde jeton olmaz ama yine de yalnız mesajı al.
        try:
            hata = json.load(h).get("error", {})
        except Exception:  # noqa: BLE001
            hata = {}
        raise RuntimeError("Graph %s: %s" % (h.code, str(hata.get("message", ""))[:160])) from None


def wix(yontem: str, yol: str, env: dict, govde: dict | None = None) -> dict:
    istek = urllib.request.Request(
        "https://www.wixapis.com/" + yol, method=yontem,
        data=json.dumps(govde).encode() if govde is not None else None,
        headers={"Authorization": env["WIX_API_KEY"], "wix-site-id": env["WIX_SITE_ID"],
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(istek, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as h:
        raise RuntimeError("Wix %s: %s" % (h.code, h.read()[:160].decode("utf-8", "replace"))) from None


def kod_uret(kullanici: str, env: dict) -> str:
    """Kişiye tek kullanımlık %70 UGC kuponu (ekibin elle açtığı UGC70… kuponlarıyla aynı yapı).
    Kişi başı bir kod: daha önce verildiyse aynısı döner. Göndermeden önce Wix'ten geri okunur."""
    kodlar = json.loads(KODLAR.read_text()) if KODLAR.exists() else {}
    if kullanici in kodlar:
        return kodlar[kullanici]["kod"]
    kod = "UGC70" + "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
    spec = {"name": "UGC %70 paket - tek kullanım", "code": kod, "percentOffRate": 70,
            "type": "PercentOff", "usageLimit": 1, "limitedToOneItem": False,
            "appliesToSubscriptions": False, "active": True, "scope": {"namespace": "stores"},
            # Stores v2 zamanı milisaniye ister.
            "startTime": str(int(datetime.now(timezone.utc).timestamp() * 1000)),
            "expirationTime": str(int(datetime.fromisoformat(KOD_BITIS).timestamp() * 1000))}
    kid = wix("POST", "stores/v2/coupons", env, {"specification": spec}).get("id")
    if not kid:
        raise RuntimeError("Wix kupon kimliği dönmedi")
    # Kupon tuzağı: müşteriye yazmadan önce kuponun gerçekten aktif ve %70 olduğu okunur.
    geri = wix("GET", "stores/v2/coupons/" + kid, env).get("coupon", {}).get("specification", {})
    if geri.get("code") != kod or not geri.get("active") or geri.get("percentOffRate") != 70:
        raise RuntimeError("kupon doğrulanamadı")
    kodlar[kullanici] = {"kod": kod, "id": kid, "an": datetime.now(timezone.utc).isoformat()}
    KODLAR.write_text(json.dumps(kodlar, ensure_ascii=False))
    return kod


class ClaudeSekmesi:
    """Sunucu Chrome'unda DM'e ayrılmış 2. Claude sekmesi (sahip 09.12: "2. sayfayı aç, oradan kullan").
    İşçi kuyruğu görsel/ChatGPT işleriyle tıkanınca DM beklemesin diye kuyruğa girmez; işçinin
    claude_chat handler'ı (seçiciler tek yerde) kendi sekmemizde çalıştırılır. Sekme tur sonunda
    kapanır: işçi yeniden başlarsa son claude.ai sekmesini sahiplenir, bizimkini almasın."""

    ISCI = "/var/lib/lcarlie-tarayici/isci"

    def __init__(self) -> None:
        self.pw = self.tarayici = self.sayfa = None

    def baglan(self):
        if self.tarayici is None:
            from playwright.sync_api import sync_playwright
            self.pw = sync_playwright().start()
            self.tarayici = self.pw.chromium.connect_over_cdp(ig_reels.CDP, timeout=20000)
        return self.tarayici

    def uret(self, mesajlar: list[dict], dosyalar: list[str] | None = None) -> str:
        if self.ISCI not in sys.path:
            sys.path.insert(0, self.ISCI)
        from handlers import claude_chat, ortak
        if self.sayfa is None or self.sayfa.is_closed():
            self.sayfa = self.baglan().contexts[0].new_page()
        istem = providers._web_istem(mesajlar)
        if not dosyalar:
            return claude_chat.calistir(self.sayfa, {"istem": claude_chat.YENI_SOHBET + istem},
                                        240)["metin"]
        # Görsel ekli: handler dosya yüklemiyor; aynı adımlar + dosya girişi burada.
        sayfa = self.sayfa
        sayfa.goto(claude_chat.ADRES, wait_until="domcontentloaded", timeout=60000)
        sayfa.wait_for_timeout(1500)
        ortak.kapiyi_gec(sayfa)
        kutu = ortak.ilk_bulunan(sayfa, claude_chat.KUTU)
        sayfa.locator("input[type=file]").first.set_input_files(dosyalar)
        sayfa.wait_for_timeout(3000 + 2000 * len(dosyalar))
        onceki = ortak.mesaj_adedi(sayfa, claude_chat.MESAJ)
        ortak.istemi_yaz(sayfa, kutu, istem)
        ortak.gonder(sayfa, kutu, claude_chat.GONDER)
        return ortak.yanit_bekle(sayfa, claude_chat.MESAJ, onceki, 300)

    def kapat(self) -> None:
        for kapa in (lambda: self.sayfa and self.sayfa.close(), lambda: self.pw and self.pw.stop()):
            try:
                kapa()
            except Exception:  # noqa: BLE001
                pass


sekme = ClaudeSekmesi()


def zaman(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")


def defter(kayit: dict) -> None:
    kayit["an"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with DEFTER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


def push(baslik: str, metin: str) -> None:
    """Sahibe bildirim: WhatsApp şablonu, olmazsa e-posta (Web Push aboneliği yoktu)."""
    try:
        import sahibe_bildir
        yol = sahibe_bildir.bildir(baslik, metin)
        defter({"olay": "BILDIRIM", "yol": yol, "konu": baslik[:80]})
    except Exception as h:  # noqa: BLE001 - bildirim düşerse defter yine tutar
        defter({"olay": "BILDIRIM_HATA", "hata": str(h)[:160]})


# ---------------------------------------------------------------- ekler (görsel/video)
EK_KOK = Path("/opt/lcarlie/tarayici-cikti/gorme-gecici")   # Chrome (tarayici) okuyabilir
EK_TAVANI = 3


def ek_etiketi(m: dict) -> str:
    """Metinsiz mesajın ne olduğunu isteme yazar."""
    parca = []
    for a in (m.get("attachments") or {}).get("data") or []:
        parca.append("video" if a.get("video_data") else "görsel" if a.get("image_data") else "dosya")
    hikaye = m.get("story") or {}
    if "reply_to" in hikaye:
        parca.append("hikâyemize yanıt")
    if "mention" in hikaye:
        parca.append("hikâyesinde bizi etiketledi")
    for s in (m.get("shares") or {}).get("data") or []:
        parca.append("paylaşım: %s" % s.get("link", ""))
    return ", ".join(parca)


VIDEO_ARSIV = KOK / "state" / "ig-etiket" / "videolar"
_whisper = None


def konusma_metni(dosya: Path) -> str:
    """Videodaki konuşmayı yazıya döker (faster-whisper small, CPU). Olmazsa boş döner."""
    global _whisper
    try:
        if _whisper is None:
            from faster_whisper import WhisperModel
            _whisper = WhisperModel("small", device="cpu", compute_type="int8")
        parcalar, _ = _whisper.transcribe(str(dosya), language="tr")
        return " ".join(x.text.strip() for x in parcalar)[:1500]
    except Exception:  # noqa: BLE001
        return ""


def ekleri_indir(gecmis: list[dict], own: set[str], klasor: Path,
                 kullanici: str = "", videolar: list | None = None) -> list[str]:
    """Müşterinin en yeni EK_TAVANI görsel/videosunu indirir.
    Bizim son mesajımızdan SONRA gelen videolar için (10.12 sahip: "onayı ver ama kontrol et")
    3 kare + konuşma metni + mevzuat taraması yapılır ve `videolar` listesine yazılır."""
    son_biz = max((m["created_time"] for m in gecmis if (m.get("from") or {}).get("id") in own),
                  default="")
    adresler = []
    for m in reversed(gecmis):
        if (m.get("from") or {}).get("id") in own:
            continue
        for a in (m.get("attachments") or {}).get("data") or []:
            if a.get("image_data", {}).get("url"):
                adresler.append(("g", a["image_data"]["url"]))
            elif a.get("video_data", {}).get("url"):
                adresler.append(("v" if m["created_time"] > son_biz else "eskiv",
                                 a["video_data"]["url"]))
        hikaye = m.get("story") or {}
        for anahtar in ("reply_to", "mention"):
            if (hikaye.get(anahtar) or {}).get("link"):
                adresler.append(("?", hikaye[anahtar]["link"]))
    dosyalar: list[str] = []
    for sira, (tur, adres) in enumerate(adresler[:EK_TAVANI]):
        hedef = klasor / ("ek%d" % sira)
        try:
            with urllib.request.urlopen(adres, timeout=30) as r:
                tip = r.headers.get("Content-Type", "")
                hedef.write_bytes(r.read(25_000_000))
        except Exception:  # noqa: BLE001
            continue
        if tur == "v" and videolar is not None:
            sure = 0.0
            try:
                sure = float(subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                     str(hedef)], capture_output=True, text=True, timeout=30).stdout.strip() or 0)
            except (ValueError, subprocess.SubprocessError):
                pass
            for k, oran in enumerate((0.15, 0.5, 0.85)):
                kare = klasor / ("ek%d-kare%d.jpg" % (sira, k))
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "%.1f" % (sure * oran),
                                "-i", str(hedef), "-frames:v", "1", "-vf", "scale=720:-2",
                                str(kare)], timeout=60)
                if kare.exists():
                    dosyalar.append(str(kare))
            metin = konusma_metni(hedef)
            bulgu = sorted({f.matched for f in compliance.review(metin).blocked}) if metin else []
            videolar.append({"sira": sira, "sure": round(sure, 1), "konusma": metin,
                             "tarama": bulgu})
            try:
                arsiv = VIDEO_ARSIV / (kullanici or "bilinmeyen")
                arsiv.mkdir(parents=True, exist_ok=True)
                (arsiv / ("%s_%s_%d.mp4" % (kullanici, datetime.now(timezone.utc)
                                             .strftime("%Y-%m-%d_%H%M"), sira))).write_bytes(
                    hedef.read_bytes())
            except OSError:
                pass
        elif tur in ("v", "eskiv") or tip.startswith("video"):
            for k, sn in enumerate((1, 4)):
                kare = klasor / ("ek%d-kare%d.jpg" % (sira, k))
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(sn), "-i", str(hedef),
                                "-frames:v", "1", "-vf", "scale=720:-2", str(kare)], timeout=60)
                if kare.exists():
                    dosyalar.append(str(kare))
        elif tip.startswith("image"):
            yol = hedef.with_suffix(".jpg" if "jpeg" in tip else "." + tip.split("/")[-1][:4])
            hedef.rename(yol)
            dosyalar.append(str(yol))
    for d in dosyalar:
        os.chmod(d, 0o644)
    return dosyalar[:9]


# ---------------------------------------------------------------- olumsuz dil
OLUMSUZ = re.compile(r"\b(maalesef|ne yazık ki|üzgünüz|mümkün değil|yapamıyoruz|"
                     r"gönderilmiyor|gönderemiyoruz|veremiyoruz)\b", re.I)


def bugunku_otomatik(kullanici: str) -> int:
    if not DEFTER.exists():
        return 0
    gun = datetime.now(timezone.utc).date().isoformat()
    n = 0
    for satir in DEFTER.read_text(encoding="utf-8").splitlines()[-3000:]:
        try:
            k = json.loads(satir)
        except ValueError:
            continue
        if k.get("olay") == "GONDERILDI" and k.get("kullanici") == kullanici and k["an"][:10] == gun:
            n += 1
    return n


# ---------------------------------------------------------------- ürün bilgisi
def urun_listesi() -> str:
    """knowledge/20-urunler.md tablolarından 'AD (slug): tek satır' listesi."""
    satirlar = []
    for satir in (KOK / "knowledge" / "20-urunler.md").read_text(encoding="utf-8").splitlines():
        hucre = [h.strip() for h in satir.strip().strip("|").split("|")]
        if len(hucre) >= 3 and hucre[1].startswith("`"):
            satirlar.append("%s (%s)" % (hucre[0].split("·")[0].strip(), hucre[1].strip("`")))
    return ", ".join(satirlar)


SISTEM = """Sen L'CARLIÉ'nin Instagram DM temsilcisisin. L'CARLIÉ Türk dermokozmetik markası, site https://www.lcarlie.shop
Konuşmayı oku, kişinin gerçekte ne istediğini düşün ve ona özel cevap yaz. Hazır kalıp kopyalama; her cevap o kişiye yazılmış gibi olsun.

ÜSLUP: Türkçe, "siz" dili. ÇOK KISA: en fazla 3 cümle ve 350 karakter; övgü ve dolgu cümlesi yazma. Sıcak: selam, teşekkür, rica dili, 1-2 emoji. Emir kipi kullanma ("yazın", "girin" yerine "rica ederiz", "yeterli olur"). Olumsuz ya da savunmacı dil yok. Mesajı SORUYLA BİTİRME ("nasıl yardımcı olabiliriz?" yok); somut bir sonraki adımla bitir (çoğunlukla ürün sayfası ya da site linki). Yalnız "merhaba" gibi selam geldiyse: kısa selam + siteye davet + link. Hitap: profil adından cinsiyet belliyse "Ad Hanım/Bey", belli değilse yalnız adla; ad belirsizse hitapsız. Konuşmada daha önce selam verdiysen tekrar selamlama.

ÜRÜN KURALLARI: Ürünün tedavi ettiğini, iyileştirdiğini, kesin sonuç verdiğini söyleme; hastalık adı kullanma; "en iyi / tek / mucize" deme; rakip kötüleme yok. FİYAT RAKAMI, içerik listesi ve kupon kodu YAZMA; bunun yerine ürün sayfası linkini ver: https://www.lcarlie.shop/product-page/<slug>  (ürün belli değilse https://www.lcarlie.shop ). Bilmediğin bir olguyu uydurma.

UGC / İŞ BİRLİĞİ TEKLİFLERİ (ürün karşılığı video, reklam, tanıtım isteyen içerik üreticileri):
- Takipçi 20.000'in ALTINDAYSA: Bu ayki UGC iş birliği kotamızın dolduğunu, 1 Ocak'ta yeni dönemde görüşmeyi çok istediğimizi söyle, yeni yıl dileği ekle; o zamana kadar istediği üründen en fazla 3 adedi %70 indirimle deneyebileceği UGC paketimiz olduğunu, ilgilenirse detayları paylaşabileceğimizi belirt. Kendi cümlelerinle, kişinin mesajına değinerek yaz.
- Takipçi doğruluğu: kişi satırındaki "Reels güveni" hazır hesaplanmış karardır (izlenme ortancası takipçinin %25'i ve üstü VE beğeni+yorum izlenmenin %1'i ve üstü ise GÜVENLİ; biri tutmazsa ŞÜPHELİ: takipçi ya da izlenme satın alınmış). Bu kararı değiştirme.
- Takipçi 20.000 ve ÜSTÜ ve Reels güveni GÜVENLİ ise: DEVRET (gerekçede oranı yaz; karar sahibin).
- Takipçi 20.000 ve ÜSTÜ ama Reels güveni ŞÜPHELİ ise: 20.000 altı gibi davran (kota dolu + 1 Ocak + %70 paket); takipçi ya da oran konusundan hiç bahsetme.
- Takipçi ya da Reels güveni bilinmiyorsa ve takipçi 20.000 üstü olabilirse: DEVRET.
- Konuşmada L'CARLIÉ daha önce %70 UGC paketini teklif etmiş ve kişi şimdi açıkça kabul ediyor, istiyor ya da detay/kod istiyorsa: karar "KOD". Metinde kodun yerine aynen {{KOD}} yaz (kodu sistem üretir). Metin şunları kendi cümlelerinle içersin: size özel %70 indirim kodu {{KOD}}, istediği üründen en fazla 3 adet, tek siparişte geçerli, 31 Aralık'a kadar geçerli, lcarlie.shop'ta sepette kodu girmesi yeterli olur. "Tamam/teşekkürler" gibi yalnız nezaket kapanışı kabul DEĞİLDİR (kısa kapanış cevabı, CEVAP). Teklif hiç yapılmamışsa ya da takipçi 20.000 üstü ve Reels güveni GÜVENLİ ise KOD verme.
- Kod verilmiş kişi kodun çalışmadığını, siparişi ya da kargoyu soruyorsa: DEVRET.
- Süren iş birliğinde (10.12 sahip: "herkesi cevapla"): ürün ulaştı / çekim yapacağım / video gönderdim / paylaşabilir miyim / yalnız "merhaba" gibi mesajlara CEVAP ver: kısa teşekkür, videoyu heyecanla beklediğimizi ya da ekibin inceleyip buradan döneceğini söyle. Paylaşım onayı VERME (onay sahibin); "ekibimiz inceleyip buradan haber verecek" de. Ücret, ek ürün, sözleşme ya da teslim şartı değişikliği soruluyorsa: DEVRET.

DEVRET (cevap yazma, ekibe bırak): sağlık sorunu, yan etki, hamilelik/emzirme, ilaç; şikâyet; sipariş, kargo, iade, ödeme, kod çalışmıyor; adres/telefon/kişisel veri; bayi, toptan, eczane, ajans, tedarikçi, basın; sesli mesaj ya da ekte göremediğin içerik; emin olmadığın her şey.
EKLER: Müşterinin gönderdiği görseller ve videolardan kareler bu mesaja ekli olabilir; önce onlara bak ve içeriğe göre cevap ver. İş birliği videosu/içerik teslimi ise kısa teşekkür et ve ekibin inceleyip döneceğini söyle (CEVAP), gerekçede içeriği bir cümleyle anlat. Hikâyesinde bizi etiketlediyse içtenlikle teşekkür et. Görselde ürün ya da cilt sorunu soruluyorsa sağlık kuralları geçerli (DEVRET).
KAPANIŞ: kişi "tamam", "teşekkürler", iyi dilek ya da emojiyle kapattıysa yine CEVAP ver: tek cümle, sıcak kapanış (ör. rica, iyi günler/iyi çalışmalar dileği, 1 emoji); link şart değil, tekrar teklif yapma.
VİDEO ONAYI (10.12 sahip: "onayı ver ama kontrol et"): İsteğin sonunda "VİDEO KONTROLÜ" bölümü varsa süren iş birliğinde yeni video gelmiştir. Ekteki karelere ve konuşma metnine bak, şunların HEPSİNİ kontrol et:
 1) Karelerde L'CARLIÉ ürünü/ambalajı görünüyor ve konuşulan ürün o (konuşma metni otomatik çeviridir; "Likarli/Hidravi" gibi yazımlar L'CARLIÉ/HYDRAVIE demektir).
 2) Konuşmada ve ekrandaki yazılarda tedavi/iyileştirme/kesin sonuç vaadi, hastalık adı, "en iyi / tek / mucize", rakip kötüleme, olumsuz ya da savunmacı dil yok. Otomatik tarama bulgusunu bağlamıyla değerlendir.
 3) Uygunsuz, ilgisiz ya da başka markayı öne çıkaran içerik yok; ürün açıkça kullanılıyor ya da tanıtılıyor.
Hepsi uygunsa karar "ONAY": metin = kısa teşekkür + videonun onaylandığı + @lcarlie_tr ile ortak (Collab) Reels olarak paylaşabileceği + açıklamaya "iş birliği" ibaresi eklemesi rica + (3 versiyon henüz gelmediyse) diğer versiyonların müziksiz hallerini buradan iletmesi rica. Gerekçede kontrolü tek cümleyle özetle.
Bir madde bile şüpheliyse ya da kareler/konuşma değerlendirilemiyorsa: DEVRET, gerekçede sorunu tek cümleyle yaz. VİDEO KONTROLÜ bölümü yoksa ONAY verme.
SESSIZ yalnız şu durumlarda: mesaj metinsiz bir beğeni/tepki ise; ya da bizim son mesajımız zaten bir kapanış cevabıysa ve kişi yine yalnız teşekkür/emoji yazdıysa (teşekkür ping-pongu yapma).

ÜRÜNLER (ad (slug)):
{urunler}

ÇIKTI: Yalnız şu JSON, başka bir şey yazma:
{{"karar": "CEVAP" | "KOD" | "ONAY" | "DEVRET" | "SESSIZ", "metin": "gönderilecek mesaj (CEVAP ve KOD'da)", "gerekce": "tek kısa cümle"}}"""


def reels_guveni(kullanici: str, takipci) -> tuple[str, float | None]:
    """İsteme girecek satır ve oran. Ölçüm günde bir kez yapılır (reels.json önbelleği).
    20.000 altında karar değişmediği için ölçülmez."""
    if not takipci or takipci < TAKIPCI_SINIRI:
        return "ölçülmedi (20.000 altı)", None
    onbellek = json.loads(REELS.read_text()) if REELS.exists() else {}
    kayit = onbellek.get(kullanici)
    simdi = datetime.now(timezone.utc)
    if not kayit or simdi - datetime.fromisoformat(kayit["an"]) > timedelta(hours=24):
        try:
            olcum = ig_reels.olc(kullanici, tarayici=sekme.baglan())
        except Exception:  # noqa: BLE001
            olcum = None
        kayit = {"an": simdi.isoformat(), "olcum": olcum}
        onbellek[kullanici] = kayit
        REELS.write_text(json.dumps(onbellek, ensure_ascii=False))
    olcum = kayit["olcum"]
    if not olcum or not takipci:
        return "bilinmiyor (Reels okunamadı)", None
    oran = olcum["ortanca"] / takipci
    etk = olcum.get("etkilesim_orani")
    if oran < GUVEN_ORANI or (etk is not None and etk < ETKILESIM_ORANI):
        durum = "ŞÜPHELİ"
    elif etk is None:
        durum = "bilinmiyor (etkileşim okunamadı)"
    else:
        durum = "GÜVENLİ"
    return ("%s — son %d Reels izlenme ortancası %d (takipçiye oran %%%.0f), "
            "beğeni+yorum/izlenme %s"
            % (durum, olcum["adet"], olcum["ortanca"], oran * 100,
               "%%%.2f" % (etk * 100) if etk is not None else "okunamadı"), oran)


def istem(kullanici: str, ad: str, takipci, gecmis: list[dict], own: set[str],
          reels: str = "bilinmiyor") -> list[dict]:
    satirlar = []
    for m in gecmis:
        kim = "L'CARLIÉ" if (m.get("from") or {}).get("id") in own else "MÜŞTERİ"
        metin = (m.get("message") or "").strip()
        etiket = ek_etiketi(m)
        if etiket:
            metin = ("[%s; görseller/kareler ekte] " % etiket + metin).strip()
        if not metin:
            metin = "[metinsiz: sesli mesaj, beğeni ya da okunamayan içerik]"
        satirlar.append("%s %s: %s" % (m["created_time"][:16].replace("T", " "), kim, metin[:300]))
    sistem = SISTEM.format(urunler=urun_listesi())
    while True:
        govde = ("Kişi: %s (@%s), Instagram takipçi sayısı: %s\nReels güveni: %s\n\n"
                 "KONUŞMA (eskiden yeniye, saat UTC):\n%s\n\n"
                 "Son MÜŞTERİ mesaj(lar)ına cevap ver."
                 % (ad or kullanici, kullanici, takipci if takipci is not None else "bilinmiyor",
                    reels, "\n".join(satirlar)))
        mesajlar = [{"role": "system", "content": sistem}, {"role": "user", "content": govde}]
        # Claude web istem tavanı 7.400 karakter: sığmazsa en ESKİ mesaj düşer, son mesaj kalır.
        if len(providers._web_istem(mesajlar)) <= ISTEM_TAVANI or len(satirlar) <= 1:
            return mesajlar
        satirlar.pop(0)


def coz(metin: str) -> dict:
    try:
        d = json.loads(metin[metin.index("{"):metin.rindex("}") + 1])
    except ValueError:
        return {"karar": "DEVRET", "gerekce": "model cevabı JSON değil"}
    d["karar"] = str(d.get("karar") or "").upper().strip()
    d["metin"] = str(d.get("metin") or "").strip()
    if d["karar"] not in ("CEVAP", "KOD", "ONAY", "DEVRET", "SESSIZ"):
        return {"karar": "DEVRET", "gerekce": "tanınmayan karar %r" % d["karar"]}
    return d


def kapilar(metin: str) -> str:
    """Boş dönerse metin geçer; değilse DEVRET sebebi."""
    if not metin:
        return "boş metin"
    if len(metin) > 520:
        return "metin çok uzun (%d)" % len(metin)
    if TUTAR.search(metin):
        return "metinde fiyat tutarı var"
    if KOD.search(metin):
        return "metinde kupon kodu var"
    if OLUMSUZ.search(metin):
        return "olumsuz dil: " + OLUMSUZ.search(metin).group(0)
    bulgu = compliance.review(metin).blocked
    if bulgu:
        return "mevzuat: " + ", ".join(sorted({f.matched for f in bulgu}))[:120]
    return ""


# ---------------------------------------------------------------- ana döngü
def main() -> int:
    kuru = "--kuru" in sys.argv or os.environ.get("IG_DM_OTOMATIK", "0") != "1"
    DURUM.mkdir(parents=True, exist_ok=True)
    env = ayarlar()
    jeton, sayfa, ig = env["FB_PAGE_TOKEN"], env["FB_PAGE_ID"], env["IG_USER_ID"]
    own = {sayfa, ig}
    simdi = datetime.now(timezone.utc)
    if not TABAN.exists():
        # İlk kurulumda geçmişe dalmasın: yalnız son 2 saatin mesajları.
        TABAN.write_text((simdi - timedelta(hours=2)).isoformat())
    taban = datetime.fromisoformat(TABAN.read_text().strip())
    islenen: dict[str, str] = json.loads(ISLENEN.read_text()) if ISLENEN.exists() else {}

    # 10.12: 60'lik istek Meta'dan "reduce the amount of data" (500) aliyordu; kucuk sayfa + geri cekilme.
    alanlar = ("updated_time,messages.limit(10){id,message,from,created_time,attachments,"
               "story,shares{link}}")
    veri: dict = {}
    for adet in (20, 10, 5):
        try:
            veri = graph(sayfa + "/conversations", jeton,
                         {"platform": "instagram", "limit": adet, "fields": alanlar})
            break
        except RuntimeError as h:
            if "reduce the amount" not in str(h) or adet == 5:
                raise
    konusmalar = list(veri.get("data", []))
    # Yogun gunde tek sayfa yetmiyor (09.12: @laraozdmrr_ listeden dustu); pencere dolana dek sayfala.
    while ((veri.get("paging") or {}).get("next") and konusmalar
           and simdi - zaman(konusmalar[-1]["updated_time"]) < PENCERE):
        with urllib.request.urlopen(veri["paging"]["next"], timeout=30) as r:
            veri = json.load(r)
        konusmalar += veri.get("data", [])
    adaylar = []
    for k in konusmalar:
        mesajlar = (k.get("messages") or {}).get("data") or []
        if not mesajlar:
            continue
        son = mesajlar[0]                      # Graph en yeniyi önce verir
        if (son.get("from") or {}).get("id") in own or son["id"] in islenen:
            continue
        t = zaman(son["created_time"])
        if t < taban or simdi - t > PENCERE:
            continue
        if (simdi - t).total_seconds() < BEKLEME_S:
            continue                           # birkaç mesaj art arda geliyor olabilir
        adaylar.append((t, son, list(reversed(mesajlar))))
    adaylar.sort(key=lambda a: a[0])

    for _, son, gecmis in adaylar[:TUR_TAVANI]:
        kisi = son["from"]
        kullanici, kid = kisi.get("username", "?"), kisi["id"]
        kayit = {"kullanici": kullanici, "mesaj_id": son["id"][-16:], "kuru": kuru}
        try:
            profil = graph(kid, jeton, {"fields": "name,follower_count"})
        except RuntimeError:
            profil = {}
        takipci = profil.get("follower_count")
        kayit["takipci"] = takipci
        reels, oran = reels_guveni(kullanici, takipci)
        kayit["reels_oran"] = round(oran, 3) if oran is not None else None

        if bugunku_otomatik(kullanici) >= GUNLUK_TAVAN:
            karar = {"karar": "DEVRET", "gerekce": "bugün %d otomatik cevap verildi" % GUNLUK_TAVAN}
        else:
            mesajlar = istem(kullanici, profil.get("name", ""), takipci, gecmis, own, reels)
            with tempfile.TemporaryDirectory(prefix="igdm-", dir=EK_KOK) as gecici:
                os.chmod(gecici, 0o755)
                videolar: list = []
                ekler = ekleri_indir(gecmis, own, Path(gecici), kullanici, videolar)
                kayit["ek"] = len(ekler) or None
                if videolar:
                    kayit["video_kontrol"] = videolar
                    mesajlar[-1]["content"] += "\n\nVİDEO KONTROLÜ (yeni gelen %d video; kareler ekte):\n%s" % (
                        len(videolar), "\n".join(
                            "- video %d (%.0f sn): konuşma: %s | otomatik tarama: %s" % (
                                v["sira"] + 1, v["sure"], v["konusma"] or "(konuşma yok/anlaşılmadı)",
                                ", ".join(v["tarama"]) or "temiz") for v in videolar))
                try:
                    kayit["saglayici"] = "claude_sekme"
                    karar = coz(sekme.uret(mesajlar, ekler))
                    if karar["karar"] in ("CEVAP", "KOD") and OLUMSUZ.search(karar["metin"]):
                        # Bir kez olumlu dille yeniden yazdır; yine olumsuzsa kapı DEVRET eder.
                        kayit["olumsuz_ilk"] = karar["metin"]
                        duzelt = mesajlar + [{"role": "assistant", "content": json.dumps(
                            karar, ensure_ascii=False)}, {"role": "user", "content": (
                            "Bu cevapta olumsuz ifade var (%s). Aynı kararı ve bilgiyi koruyarak "
                            "tamamen olumlu dille yeniden yaz; ne yapamadığımızı değil ne "
                            "sunduğumuzu söyle. Aynı JSON biçimiyle ver."
                            % OLUMSUZ.search(karar["metin"]).group(0))}]
                        karar = coz(sekme.uret(duzelt, ekler))
                except Exception as h:  # noqa: BLE001 - sekme olmazsa işçi kuyruğu
                    defter({"olay": "SEKME_HATA", "kullanici": kullanici, "hata": str(h)[:160]})
                    sekme.sayfa = None
                    if ekler:
                        defter(dict(kayit, olay="MODEL_YOK", hata="ekli mesaj, sekme yok"))
                        continue
                    try:
                        cevap = providers.generate(mesajlar, max_tokens=700, kademe="muhakeme")
                        kayit["saglayici"] = cevap.get("provider")
                        karar = coz(cevap.get("text") or "")
                    except Exception as h2:  # noqa: BLE001
                        # Model yoksa mesaj İŞLENMİŞ sayılmaz; sonraki tur dener.
                        defter(dict(kayit, olay="MODEL_YOK", hata=str(h2)[:160]))
                        continue

        if karar["karar"] == "ONAY" and not kayit.get("video_kontrol"):
            karar = {"karar": "DEVRET", "gerekce": "ONAY verildi ama kontrol edilen yeni video yok",
                     "taslak": karar.get("metin", "")}
        if karar["karar"] in ("CEVAP", "KOD", "ONAY"):
            sebep = kapilar(karar["metin"])
            if not sebep and karar["karar"] == "KOD" and karar["metin"].count(KOD_YER) != 1:
                sebep = "KOD metninde {KOD} yer tutucusu tek değil"
            if sebep:
                karar = {"karar": "DEVRET", "gerekce": "kapı: " + sebep, "taslak": karar["metin"]}

        if karar["karar"] == "KOD":
            kayit["kod_karari"] = True
            if kuru:
                karar["metin"] = karar["metin"].replace(KOD_YER, "UGC70KURUKOSU")
            else:
                try:
                    kod = kod_uret(kullanici, env)
                    karar["metin"] = karar["metin"].replace(KOD_YER, kod)
                    kayit["kod"] = kod
                except RuntimeError as h:
                    karar = {"karar": "DEVRET", "gerekce": "kod üretilemedi: %s" % h,
                             "taslak": karar["metin"]}
            if karar["karar"] == "KOD":
                karar["karar"] = "CEVAP"
        if karar["karar"] == "ONAY":
            kayit["video_onay"] = True
            karar["karar"] = "CEVAP"
            if not kuru:
                push("Instagram: @%s videosu onaylandı" % kullanici,
                     "%s — konuşma: %s" % (karar.get("gerekce", ""), "; ".join(
                         (v["konusma"] or "-")[:200] for v in kayit["video_kontrol"])))

        kayit.update(karar=karar["karar"], gerekce=karar.get("gerekce", "")[:200])
        if karar["karar"] == "CEVAP":
            kayit["metin"] = karar["metin"]
            if kuru:
                defter(dict(kayit, olay="KURU"))
            else:
                try:
                    graph("me/messages", jeton, govde={"recipient": {"id": kid},
                                                     "message": {"text": karar["metin"]}})
                    defter(dict(kayit, olay="GONDERILDI"))
                except RuntimeError as h:
                    defter(dict(kayit, olay="GONDERIM_HATA", hata=str(h)))
                    push("IG cevap gönderilemedi", "@%s: %s" % (kullanici, h))
        elif karar["karar"] == "DEVRET":
            if karar.get("taslak"):
                kayit["taslak"] = karar["taslak"]
            defter(dict(kayit, olay="DEVRET"))
            if not kuru:
                push("Instagram: @%s size devredildi" % kullanici,
                     "%s — %s" % (karar.get("gerekce", ""), (son.get("message") or "")[:80]))
        else:
            defter(dict(kayit, olay="SESSIZ"))

        if not kuru:
            islenen[son["id"]] = simdi.isoformat(timespec="seconds")
            ISLENEN.write_text(json.dumps(islenen))   # her kişiden sonra: yarıda kalırsa tekrar yazmasın
    # Dosya şişmesin: 7 günden eskiyi at.
    sinir = (simdi - timedelta(days=7)).isoformat()
    islenen = {k: v for k, v in islenen.items() if v >= sinir}
    ISLENEN.write_text(json.dumps(islenen))
    if not kuru:
        hatirlat(veri, own, jeton, env)
    return 0


# ---------------------------------------------------------------- kod hatırlatma
HATIRLATMA_SAAT = 18      # kod verildikten en az bu kadar sonra, hâlâ kullanılmadıysa


def hatirlat(veri: dict, own: set[str], jeton: str, env: dict) -> None:
    """%70 kodunu alıp kullanmayana BİR kez nazik hatırlatma. Meta 24 saat kuralı: kişinin son
    mesajı 23 saatten yeni olmalı (İnsan Temsilci etiketi Meta incelemesi ister, yok)."""
    if not KODLAR.exists():
        return
    kodlar = json.loads(KODLAR.read_text())
    simdi = datetime.now(timezone.utc)
    son_musteri: dict[str, tuple[str, datetime]] = {}
    for k in veri.get("data", []):
        for m in (k.get("messages") or {}).get("data") or []:
            kisi = m.get("from") or {}
            if kisi.get("id") not in own:
                son_musteri.setdefault(kisi.get("username"), (kisi["id"], zaman(m["created_time"])))
                break
    for kullanici, k in kodlar.items():
        if k.get("hatirlatma") or kullanici not in son_musteri:
            continue
        kid, son_t = son_musteri[kullanici]
        if simdi - datetime.fromisoformat(k["an"]) < timedelta(hours=HATIRLATMA_SAAT):
            continue
        if simdi - son_t > timedelta(hours=23):
            continue
        try:
            kupon = wix("GET", "stores/v2/coupons/" + k["id"], env).get("coupon", {})
        except RuntimeError:
            continue
        if kupon.get("numberOfUsages") or not kupon.get("specification", {}).get("active"):
            k["hatirlatma"] = "gerek yok"
            continue
        metin = ("Merhaba 🌸 Size özel %%70 indirim kodunuz %s hâlâ sizi bekliyor; istediğiniz "
                 "üründen en fazla 3 adet için 31 Aralık'a kadar lcarlie.shop'ta kullanabilirsiniz ✨"
                 % k["kod"])
        try:
            graph("me/messages", jeton, govde={"recipient": {"id": kid}, "message": {"text": metin}})
            k["hatirlatma"] = simdi.isoformat(timespec="seconds")
            defter({"kullanici": kullanici, "olay": "HATIRLATMA", "kod": k["kod"], "metin": metin})
        except RuntimeError as h:
            defter({"kullanici": kullanici, "olay": "HATIRLATMA_HATA", "hata": str(h)[:160]})
    KODLAR.write_text(json.dumps(kodlar, ensure_ascii=False))


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        sekme.kapat()
