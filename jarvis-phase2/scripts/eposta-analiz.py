#!/usr/bin/env python3
"""info@lcarlie.com.tr gelen kutusu analizcisi: önemli maili kaçırmamak için.

30.11.2026 sahip: "maillere bak, önemli şeyler oluyor, kaçırıyoruz hep."
Ölçüm: 16 günde 162 mailin neredeyse tamamı okunmamıştı; Beymen sonucu,
ATON'un fiyat listesi isteği, n11 ürün güvenliği duyurusu bunların arasındaydı.

Akış (her koşu):
  1. INBOX + Spam, yalnız GÖRÜLMEMİŞ UID'ler, salt okunur (okundu işareti değişmez).
  2. Gürültü kuralla elenir (bizim robot uyarılarımız, n11 günlük satış/kampanya
     bültenleri, geri dönen posta, Meta onay/makbuz) -> yalnız sayılır.
  3. Kalanlar Claude'a gider: kategori, önem (1-3), özet, yapılacak iş.
  4. Önem >= 2 olan varsa rapor sahibin Gmail'ine gider; önem 3 ayrıca push.
     Model cevap vermezse rapor yine gider (konu satırlarıyla, "analiz yok").

Kullanım: eposta-analiz.py [--kuru] [--gun N]
  --kuru  e-posta/push göndermez, görülen listesini yazmaz; raporu ekrana basar.
  --gun   kaç gün geriye bakılsın (varsayılan 2; görülenler zaten atlanır).
"""
from __future__ import annotations

import argparse
import email
import html
import imaplib
import json
import os
import re
import socket
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
TR = ZoneInfo("Europe/Istanbul")
MSMTPRC = Path("/root/.msmtprc")
DURUM = Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "eposta-analiz"
ALICI = os.environ.get("EPOSTA_ANALIZ_ALICI", "moy.ozeryildiz@gmail.com")
GONDEREN = "L'CARLIE Mail Robotu <info@lcarlie.com.tr>"
MODEL = os.environ.get("EPOSTA_ANALIZ_MODEL", "claude-sonnet-5-5")
KUTULAR = ("INBOX", "Spam")
EN_COK_ANALIZ = 40

# Sahibin kalıcı tercihleri (30.11.2026): model bunlara göre önem verir.
SAHIP_KURALLARI = """\
- İş başvuruları (CV, "iş başvurusu", staj) önemsizdir: önem 1.
- UGC/influencer iş birliği teklifleri: önem 1, ama zaten çalıştığımız
  Gülcan Glow (@Gulcannglow, tucegcl6@gmail.com) önemlidir: önem 2.
- Pazaryeri (Trendyol, Hepsiburada, n11, Idefix, Farmazon, Pazarama) duyurusunda
  ilan kapatma, yaptırım, zorunlu bilgi, son tarih varsa önem 3; fiyat/kampanya
  bülteni önem 1.
- Distribütör/bayi/ihracat cevapları: ilgi, fiyat listesi, numune, MOQ isteği önem 3;
  nazik ret önem 2 (bilgi olarak kalsın).
- Satıcı başvuru sonuçları (Beymen, Boyner, Gratis, Watsons...): önem 2, kabul ise 3.
- Fatura, ödeme, askıya alma, alan adı/sunucu süresi: gerçekse önem 3.
- Sahte/oltalama şüphesi (gönderen alan adı içerikle uyuşmuyor, ödeme/askı tehdidi,
  şifre/giriş linki): kategori SAHTE, önem 2, aksiyon "linke tıklama".
- Müşteri soruları, sipariş/iade/şikâyet: önem 3.
"""

_TR = str.maketrans("çğıöşüÇĞİÖŞÜI", "cgiosucgiosui")


def sade(s: str) -> str:
    return (s or "").translate(_TR).lower()


def coz(b: str | None) -> str:
    try:
        return str(make_header(decode_header(b or "")))
    except (UnicodeError, LookupError, ValueError):
        return b or ""


# ------------------------------------------------------------------ gürültü
# (gönderen içerir, konu düzenli ifadesi) -> grup adı. Konu None = gönderenin hepsi.
_GURULTU = [
    ("mailer-daemon", None, "Geri dönen posta"),
    ("postmaster", None, "Geri dönen posta"),
    ("no-reply@info.n11.com", r"gunluk satis durumu", "n11 günlük satış özeti"),
    ("posta@i.n11.com", r"firsat|indirim|ayricalig|hediye|odemeler ile|nakit akis", "n11 kampanya bülteni"),
    ("business-updates.facebook", r"onaylandi|makbuz|portfolyo|devam edebilirsiniz", "Meta onay/makbuz"),
    ("business-marketing.facebook", None, "Meta pazarlama"),
    ("facebookmail.com", None, "Facebook bildirimi"),
    ("enews.beymen.com", r"degerlendiriliyor", "Beymen ara bilgi"),
]
# Kendi robotlarımızın info@'ya yolladığı uyarılar: elenmez ama tek satırda toplanır.
_ROBOT_KONU = re.compile(r"^(reklam ozeti|meta reklam uyarisi|blog|🛎️|sunucu faturasi|mail raporu)", re.I)


def gurultu_mu(kimden: str, konu: str) -> str | None:
    """Kuralla elenecekse grup adını döndürür, değilse None."""
    k, s = kimden.lower(), sade(konu)
    for gonderen, desen, grup in _GURULTU:
        if gonderen in k and (desen is None or re.search(desen, s)):
            return grup
    if re.search(r"undeliver|returned to sender|teslim edilemedi|delivery status", s):
        return "Geri dönen posta"
    return None


def robot_mu(kimden: str, konu: str) -> bool:
    return kimden.lower() == "info@lcarlie.com.tr" and bool(_ROBOT_KONU.search(sade(konu).strip()))


# ------------------------------------------------------------------ IMAP
class IMAP4v4(imaplib.IMAP4_SSL):
    """Yalnız IPv4: sunucunun IPv6 yolu yok ([Errno 101], 13.11 ölçüldü)."""

    def _create_socket(self, timeout):
        adres = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)[0][4]
        return self.ssl_context.wrap_socket(socket.create_connection(adres, timeout),
                                            server_hostname=self.host)


def kimlik() -> tuple[str, str]:
    alan: dict[str, str] = {}
    for satir in MSMTPRC.read_text(encoding="utf-8").splitlines():
        parca = satir.split(None, 1)
        if len(parca) == 2:
            alan.setdefault(parca[0].strip(), parca[1].strip())
    return alan.get("user", ""), alan.get("password", "")


class Kutu:
    """Yandex komut ortasında bağlantıyı kesiyor; her komut kopunca yeniden bağlanır."""

    def __init__(self, ad: str):
        self.ad, self.m = ad, None

    def uid(self, *arg):
        for deneme in range(5):
            try:
                if self.m is None:
                    self.m = IMAP4v4("imap.yandex.com", 993, timeout=45)
                    self.m.login(*kimlik())
                    self.m.select(self.ad, readonly=True)
                return self.m.uid(*arg)
            except (imaplib.IMAP4.abort, OSError) as hata:
                print("IMAP koptu (%s, %d): %s" % (self.ad, deneme + 1, str(hata)[:60]))
                self.m = None
        raise RuntimeError("IMAP %s: 5 denemede okunamadı" % self.ad)

    def kapat(self):
        try:
            if self.m is not None:
                self.m.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


def govde_metni(msj) -> str:
    duz = htm = None
    for p in msj.walk():
        if p.get_content_maintype() == "multipart":
            continue
        try:
            s = p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")
        except (AttributeError, LookupError):
            continue
        if p.get_content_type() == "text/plain" and duz is None:
            duz = s
        elif p.get_content_type() == "text/html" and htm is None:
            htm = s
    if not duz and htm:
        duz = re.sub(r"<(script|style).*?</\1>", "", htm, flags=re.S | re.I)
        duz = html.unescape(re.sub(r"<[^>]+>", " ", duz))
    duz = duz or ""
    # alıntılanan eski yazışmayı kes
    duz = re.split(r"\n\s*(?:On .{5,80}wrote:|.{0,80}tarihinde .{0,80}yazdı:|-----Original|________________)",
                   duz, maxsplit=1)[0]
    return re.sub(r"\s+", " ", duz).strip()


def topla(gun: int, gorulen: set[str]) -> tuple[list[dict], dict[str, int], list[str], set[str]]:
    """Yeni mailleri oku. Döner: analiz adayları, gürültü sayıları, robot konuları, yeni görülenler."""
    tarih = (datetime.now(TR) - timedelta(days=gun)).strftime("%d-%b-%Y")
    adaylar: list[dict] = []
    gurultu: dict[str, int] = {}
    robot: list[str] = []
    yeni: set[str] = set()
    for ad in KUTULAR:
        k = Kutu(ad)
        try:
            _, veri = k.uid("search", None, "SINCE", tarih)
            uidler = [u for u in (veri[0] or b"").split() if "%s/%s" % (ad, u.decode()) not in gorulen]
            for i in range(0, len(uidler), 20):
                _, parcalar = k.uid("fetch", b",".join(uidler[i:i + 20]),
                                    "(BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE)])")
                for parca in parcalar or []:
                    if not isinstance(parca, tuple):
                        continue
                    u = re.search(rb"UID (\d+)", parca[0])
                    if not u:
                        continue
                    b = email.message_from_bytes(parca[1])
                    ad_, kimden = parseaddr(coz(b.get("From")))
                    konu = coz(b.get("Subject")).strip()
                    anahtar = "%s/%s" % (ad, u.group(1).decode())
                    yeni.add(anahtar)
                    grup = gurultu_mu(kimden, konu)
                    if grup:
                        gurultu[grup] = gurultu.get(grup, 0) + 1
                    elif robot_mu(kimden, konu):
                        robot.append(konu)
                    elif kimden.lower() == "info@lcarlie.com.tr":
                        # bizim gönderdiğimiz maillerin Bcc kopyası; gelen mail değil
                        gurultu["Kendi giden kopyamız"] = gurultu.get("Kendi giden kopyamız", 0) + 1
                    else:
                        try:
                            zaman = parsedate_to_datetime(b.get("Date")).astimezone(TR).strftime("%d.%m %H:%M")
                        except (TypeError, ValueError):
                            zaman = ""
                        adaylar.append({"kutu": ad, "uid": u.group(1), "anahtar": anahtar, "ad": ad_,
                                        "kimden": kimden, "konu": konu, "zaman": zaman})
            for a in [x for x in adaylar if x["kutu"] == ad][:EN_COK_ANALIZ]:
                _, p = k.uid("fetch", a["uid"], "(BODY.PEEK[])")
                ham = p[0][1] if p and isinstance(p[0], tuple) else b""
                a["govde"] = govde_metni(email.message_from_bytes(ham))[:1800]
        finally:
            k.kapat()
    for a in adaylar:
        a.pop("uid", None)
    return adaylar, gurultu, robot, yeni


# ------------------------------------------------------------------ model
def analiz(adaylar: list[dict]) -> list[dict] | None:
    anahtar = os.environ.get("ANTHROPIC_API_KEY", "").strip()   # env dosyası CRLF taşıyabiliyor
    if not adaylar or not anahtar:
        return None
    girdi = [{"no": i, "kutu": a["kutu"], "kimden": "%s <%s>" % (a["ad"], a["kimden"]),
              "konu": a["konu"], "zaman": a["zaman"], "metin": a.get("govde", "")}
             for i, a in enumerate(adaylar[:EN_COK_ANALIZ])]
    istem = (
        "L'CARLIÉ (Lemos Medikal A.Ş., Ankara; doğal-bitkisel dermokozmetik, 36 ürün; "
        "Trendyol/Hepsiburada/n11/Idefix/Farmazon/Wix'te satış; yurt dışı distribütör arıyor) "
        "şirketinin info@lcarlie.com.tr kutusuna gelen yeni mailler aşağıda. Sahip bunları okumuyor, "
        "önemli olanı kaçırıyor. Her mail için JSON üret.\n\nSahibin kuralları:\n" + SAHIP_KURALLARI +
        "\nÇıktı YALNIZ şu JSON dizisi olsun, başka metin yok:\n"
        '[{"no": 0, "kategori": "MUSTERI|ORTAKLIK|PAZARYERI|BASVURU_SONUC|FATURA|RESMI|SAHTE|'
        'IS_BASVURUSU|ISBIRLIGI_TEKLIF|BILGI|PROMO", "onem": 1, '
        '"ozet": "tek cümle Türkçe, kim ne istiyor/ne oldu", '
        '"aksiyon": "sahibin yapması gereken somut iş, yoksa boş", "son_tarih": "varsa GG.AA, yoksa boş"}]\n'
        "Spam klasöründeki gerçek bir iş mailini özellikle belirt (aksiyon: 'Spam'den çıkar').\n\n"
        "MAILLER:\n" + json.dumps(girdi, ensure_ascii=False))
    istek = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps({"model": MODEL, "max_tokens": 4000,
                         "messages": [{"role": "user", "content": istem}]}).encode(),
        headers={"x-api-key": anahtar, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    try:
        with urllib.request.urlopen(istek, timeout=180) as y:
            cevap = json.loads(y.read())
        metin = "".join(c.get("text", "") for c in cevap.get("content", []))
        dizi = json.loads(metin[metin.index("["):metin.rindex("]") + 1])
    except (OSError, ValueError, KeyError) as hata:
        # hata metni başlık değerini (anahtarı) içerebilir: yalnız türü yazılır
        print("model analizi yapılamadı:", type(hata).__name__, getattr(hata, "code", ""))
        return None
    sonuc = []
    for d in dizi:
        try:
            a = dict(adaylar[int(d["no"])])
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        a.update(kategori=str(d.get("kategori", "")), onem=int(d.get("onem") or 1),
                 ozet=str(d.get("ozet", "")), aksiyon=str(d.get("aksiyon", "")),
                 son_tarih=str(d.get("son_tarih", "")))
        sonuc.append(a)
    return sonuc


# ------------------------------------------------------------------ rapor
def rapor_metni(sonuc: list[dict] | None, adaylar: list[dict], gurultu: dict[str, int],
                robot: list[str]) -> tuple[str, str, int]:
    simdi = datetime.now(TR)
    satirlar: list[str] = []
    if sonuc is None:
        acil, onemli, bilgi = [], [], []
        satirlar += ["⚠️ Model analizi yapılamadı; yeni mailler konu satırıyla:", ""]
        satirlar += ["• %s · %s · %s%s" % (a["zaman"], a["ad"] or a["kimden"], a["konu"],
                                           "  [SPAM]" if a["kutu"] == "Spam" else "") for a in adaylar]
    else:
        acil = sorted([s for s in sonuc if s["onem"] >= 3], key=lambda s: s["zaman"])
        onemli = [s for s in sonuc if s["onem"] == 2]
        bilgi = [s for s in sonuc if s["onem"] <= 1]

        def blok(baslik: str, liste: list[dict], ayrinti: bool) -> None:
            if not liste:
                return
            satirlar.extend([baslik, ""])
            for s in liste:
                kim = s["ad"] or s["kimden"]
                satirlar.append("• %s — %s%s" % (kim, s["ozet"], "  [SPAM klasöründe]" if s["kutu"] == "Spam" else ""))
                if ayrinti:
                    satirlar.append("   Konu: %s  (%s, %s)" % (s["konu"][:90], s["zaman"], s["kimden"]))
                    if s["aksiyon"]:
                        satirlar.append("   👉 %s%s" % (s["aksiyon"], " — son tarih " + s["son_tarih"] if s["son_tarih"] else ""))
            satirlar.append("")

        blok("🔴 ACİL — SENDEN İŞ BEKLİYOR", acil, True)
        blok("🟡 ÖNEMLİ — BİLMEN GEREKEN", onemli, True)
        blok("🟢 BİLGİ / ÖNEMSİZ", bilgi, False)
    if robot:
        sayi: dict[str, int] = {}
        for k in robot:
            kok = re.sub(r"\s*·.*$", "", k).strip()
            sayi[kok] = sayi.get(kok, 0) + 1
        satirlar += ["⚙️ Kendi sistem uyarılarımız: " + ", ".join("%s ×%d" % (k, n) for k, n in sayi.items()), ""]
    if gurultu:
        satirlar += ["🔇 Elenen: " + ", ".join("%s %d" % (k, n) for k, n in sorted(gurultu.items())), ""]
    satirlar += ["—", "info@lcarlie.com.tr · INBOX+Spam · maillere dokunulmadı (okundu işareti değişmedi).",
                 "Üreten: lcarlie-eposta-analiz.timer (08:30, 13:00, 18:00)"]
    n_acil = len(acil) if sonuc is not None else 0
    baslik = "📬 Mail raporu %s — %d acil, %d önemli" % (simdi.strftime("%d.%m %H:%M"), n_acil,
                                                         len(onemli) if sonuc is not None else len(adaylar))
    return baslik, "\n".join(satirlar), n_acil


def eposta_gonder(konu: str, metin: str) -> bool:
    from email.message import EmailMessage
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = GONDEREN, ALICI, konu
    m.set_content(metin)
    p = subprocess.run(["msmtp", "--account=lcarlie", ALICI], input=m.as_bytes(),
                       capture_output=True, timeout=120)
    if p.returncode:
        print("rapor GÖNDERİLEMEDİ:", p.stderr.decode("utf-8", "replace")[:200])
    return p.returncode == 0


def push(baslik: str, metin: str) -> None:
    try:
        from jarvis import haberci
        haberci.push_gonder(baslik, metin, "eposta-analiz")
    except Exception as e:  # noqa: BLE001 - push gitmese de e-posta raporu gider
        print("push gitmedi:", e)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kuru", action="store_true")
    ap.add_argument("--gun", type=int, default=2)
    a = ap.parse_args()
    DURUM.mkdir(parents=True, exist_ok=True)
    dosya = DURUM / "gorulen.json"
    try:
        gorulen = set(json.loads(dosya.read_text()))
    except (OSError, ValueError):
        gorulen = set()
    adaylar, gurultu, robot, yeni = topla(a.gun, gorulen)
    print("yeni %d mail: %d analiz adayı, %d robot uyarısı, elenen %s"
          % (len(yeni), len(adaylar), len(robot), gurultu))
    sonuc = analiz(adaylar) if adaylar else []
    konu, metin, n_acil = rapor_metni(sonuc, adaylar, gurultu, robot)
    gonderilecek = (sonuc is None and adaylar) or any(s["onem"] >= 2 for s in (sonuc or []))
    if a.kuru:
        print(konu + "\n\n" + metin)
        return 0
    if gonderilecek:
        if not eposta_gonder(konu, metin):
            return 1     # görülenler yazılmaz: bir sonraki koşu yeniden dener
        for s in (sonuc or []):
            if s["onem"] >= 3:
                push("📬 " + (s["ad"] or s["kimden"])[:40], (s["ozet"] + " 👉 " + s["aksiyon"])[:200])
        print("rapor gönderildi:", konu)
    else:
        print("önemli yeni mail yok, rapor gönderilmedi")
    dosya.write_text(json.dumps(sorted(gorulen | yeni)[-20000:]))
    (DURUM / "son.json").write_text(json.dumps(
        {"zaman": datetime.now(TR).isoformat(), "konu": konu, "gonderildi": bool(gonderilecek),
         "acil": n_acil}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
