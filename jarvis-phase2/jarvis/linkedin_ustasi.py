# -*- coding: utf-8 -*-
"""LinkedIn (sahibin ŞAHSİ hesabı) post ustalığı: eksen dönüşümü, biçim ve
mevzuat kapıları.

SAHİP (01.12.2026): günde 2 post, sabah ~08:30 ve akşam ~18:30. Eksenler
dönüşümlü: kurucu/sektör, marka/ürün, B2B. Yayından önce WhatsApp onayı
(LINKEDIN_ONAY_MODU=whatsapp), 15.12.2026'dan sonra sahip isterse otomatik.

Instagram hattının (ig_ustasi) kapıları AYNEN kullanılır: aynı kural iki
yerde ayrı yazılırsa biri gevşer, diğeri fark etmez. Burada yalnız
LinkedIn'e özgü olanlar var: uzunluk, ilk iki satır, tek soru, hashtag,
yapay zekâ kalıpları, kanıtsız rakam, fiyat, rakip.

🔴 Bu modül AĞA ÇIKMAZ ve model çağırmaz. Kural koddadır; model yalnız yazar.
"""
from __future__ import annotations

import re
import unicodedata

from jarvis import compliance, ig_ustasi

EKSENLER: tuple[str, ...] = ("KURUCU", "MARKA", "B2B")
EKSEN_ADI = {
    "KURUCU": "Kurucu / sektör",
    "MARKA": "Marka / ürün",
    "B2B": "B2B / eczane / distribütör / ihracat",
}
SLOT_SAATI = {"SABAH": (8, 30), "OGLEN": (12, 30), "AKSAM": (18, 30)}
# SAHSI: Özer Yıldız'ın şahsi hesabı (SABAH + AKSAM). SIRKET: L'CARLIÉ şirket
# sayfası (OGLEN), varsayılan KAPALI (LINKEDIN_SIRKET_AKTIF).
HESAPLAR = ("SAHSI", "SIRKET")
# 10.12.2026 sahip: "bana günde 1, LCARLIÉye günde 2 post". Şahsi: SABAH;
# şirket sayfası: OGLEN + AKSAM.
HESAP_SLOTLARI = {"SAHSI": ("SABAH",), "SIRKET": ("OGLEN", "AKSAM")}
HESAP_ADI = {"SAHSI": "Özer Yıldız", "SIRKET": "L'CARLIÉ şirket sayfası"}


def slot_hesabi(slot: str) -> str:
    return "SAHSI" if slot == "SABAH" else "SIRKET"
DURUMLAR = ("TASLAK", "ONAY_BEKLIYOR", "ONAYLANDI", "REDDEDILDI", "YAYINLANDI", "HATA")

UZUNLUK_ALT, UZUNLUK_UST = 900, 1600
HASHTAG_ALT, HASHTAG_UST = 3, 5
EMOJI_TAVAN = 2
ILK_SATIR_TAVAN = 110      # "...daha fazla"dan önce ~2 satır görünür
IKINCI_SATIR_TAVAN = 140
PARAGRAF_TAVAN = 330       # kısa paragraf: telefonda 4-5 satırı geçmesin
TEKRAR_GUN = 14
TEKRAR_ESIK = 0.5
AYNI_GUN_ESIK = 0.3     # aynı gün şahsi + şirket postu: daha sıkı

_EMOJI = re.compile(r"[\U0001F300-\U0001FAFF☀-➿⭐⬆↔-↪]")
_HASHTAG = re.compile(r"(?<![\w&])#[\wçğıöşüÇĞİÖŞÜ]+")
_LINK = re.compile(r"(?i)https?://|www\.|\b[\w-]+\.(?:com|com\.tr|net|org|shop|io|co)\b")
_SAYI = re.compile(r"\d+(?:[.,:]\d+)*")
_FIYAT = re.compile(r"(?i)(?:\d[\d.,]*\s*(?:tl|₺|try|lira)\b|₺\s*\d|\bfiyat\w*|\bindirim\w*|\bkupon\w*|"
                    r"\bkampanya\w*|\bucuz\w*)")
_RAKIP = re.compile(r"(?i)(?<!\w)(?:rakip\w*|diğer markalar\w*|öbür markalar\w*|piyasadaki (?:ürün|marka)\w*|"
                    r"taklit\w*|sahte\w*|kalitesiz\w*|ucuz muadil\w*|muadil\w*)")
_ZAYIF_ACILIS = ("merhaba", "selam", "değerli", "sevgili", "bugün", "bu yazıda", "bu yazımda",
                 "herkese", "günaydın", "iyi akşamlar", "l'carlié olarak", "lcarlie olarak")

# Yapay zekâ kokusu: ig_ustasi.KOKU + LinkedIn'e özgü kalıplar. Kalıp bulunursa
# metin "şablon" gibi okunur; sahip özellikle şunları yasakladı: "X değil,
# Y'dir", "hadi gelin", "günümüzde".
LI_KOKU: tuple[str, ...] = (
    "günümüzde", "hadi gelin", "gelin birlikte", "bu yazıda", "bu yazımda", "özetle",
    "sonuç olarak", "unutmayın", "peki ya", "işte tam bu noktada", "hızla değişen",
    "dijital çağ", "dijital dönüşüm çağında", "oyunun kuralları", "game changer",
    "yolculuğ", "bir düşünün", "hiç düşündünüz mü", "inanılmaz", "büyük bir gururla",
    "heyecanla paylaşıyorum", "paylaşmaktan mutluluk", "sizce de öyle değil mi",
    "kısacası", "her şeyden önce", "altını çizmek", "şunu belirtmek isterim",
    "bir adım öne", "fark yaratan", "değer katan", "sinerji", "vizyoner",
)
_DEGIL_KALIBI = re.compile(
    r"(?i)(?<!\w)(?:değil(?:dir|di)?\s*[,;:—–-]\s*\S+|sadece\s+\S+(?:\s+\S+)?\s+değil|"
    r"yalnızca\s+\S+(?:\s+\S+)?\s+değil|bir\s+\S+\s+değil,?\s+bir|"
    # "raftaki şişe değil masadaki dosya": virgülsüz karşıtlık. Soru eki
    # (değil mi) ve cümle sonu hariç.
    r"\S+\s+değil\s+(?!m[iıuü]\b|m[iıuü]y|m[iıuü]s)\w+)")


def katla(metin: str) -> str:
    return unicodedata.normalize("NFC", metin or "").replace("İ", "i").replace("I", "ı").lower()


# --------------------------------------------------------------------------
# EKSEN DÖNÜŞÜMÜ
# --------------------------------------------------------------------------
def eksen_sec(son_eksenler: list[str]) -> str:
    """Yeniden eskiye sıralı geçmişten bir sonraki ekseni seçer.

    En uzun süredir kullanılmayan eksen kazanır; hiç kullanılmamış olan en
    önce gelir. Biri elle zorlanmış olsa bile döngü kendini düzeltir.
    """
    sira = {}
    for i, e in enumerate(son_eksenler or []):
        if e in EKSENLER and e not in sira:
            sira[e] = i
    hic = [e for e in EKSENLER if e not in sira]
    if hic:
        return hic[0]
    return max(EKSENLER, key=lambda e: sira[e])


# --------------------------------------------------------------------------
# KONU TEKRARI
# --------------------------------------------------------------------------
_DOLGU = {"için", "ile", "olarak", "gibi", "daha", "nasıl", "neden", "bizim", "kendi",
          "çok", "her", "bir", "olan", "ve", "veya", "ama", "üzerine", "hakkında"}


def _kokler(metin: str) -> set[str]:
    kel = re.findall(r"[0-9a-zçğıöşüâîû]+", katla(metin))
    return {k[:5] for k in kel if len(k) > 3 and k not in _DOLGU}


def konu_benzerligi(a: str, b: str) -> float:
    ka, kb = _kokler(a), _kokler(b)
    if not ka or not kb:
        return 0.0
    return len(ka & kb) / len(ka | kb)


def konu_tekrari(konu: str, gecmis: list[str], esik: float = TEKRAR_ESIK) -> str | None:
    """Son 14 günün konularından biriyle aynıysa o konuyu döndürür."""
    for g in gecmis or []:
        if g and (katla(g).strip() == katla(konu).strip() or konu_benzerligi(konu, g) >= esik):
            return g
    return None


# --------------------------------------------------------------------------
# METİN YARDIMCILARI
# --------------------------------------------------------------------------
def hashtag_temizle(etiketler: list) -> list[str]:
    temiz = []
    for e in etiketler or []:
        e = re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", str(e).lstrip("#"))
        if e:
            temiz.append("#" + e)
    return list(dict.fromkeys(temiz))


def birlestir(govde: str, etiketler: list[str]) -> str:
    govde = (govde or "").strip()
    return govde + ("\n\n" + " ".join(etiketler) if etiketler else "")


def paragraflar(govde: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", govde or "") if p.strip()]


def kanit_sayilari(kanit_metni: str) -> set[str]:
    """Kanıt bloğunda geçen her sayı (ve parçaları): '9001:2015' -> 9001, 2015."""
    sayilar = set()
    for s in _SAYI.findall(kanit_metni or ""):
        sayilar.add(s)
        sayilar.update(x for x in re.split(r"[.,:]", s) if x)
    return sayilar


def kanitsiz_rakamlar(ham_metin: str, kanit_metni: str) -> list[str]:
    """{S#} cümleleri ve hashtag'ler dışında kalan, kanıtta OLMAYAN rakamlar."""
    temiz = _HASHTAG.sub(" ", re.sub(r"\{S\d+\}", " ", ham_metin or ""))
    izinli = kanit_sayilari(kanit_metni)
    return sorted({s for s in _SAYI.findall(temiz)
                   if s not in izinli and not all(x in izinli for x in re.split(r"[.,:]", s) if x)})


_BEN = re.compile(r"(?i)(?<![\wçğıöşü])(?:ben|benim|bana|beni|bende|benden|kendim)(?![\wçğıöşü])|"
                  r"\w+(?:ıyorum|iyorum|uyorum|üyorum|ırdım|irdim|urdum|ürdüm|ardım|erdim)(?![\wçğıöşü])")


def tekil_birinci_sahis(metin: str) -> list[str]:
    """Şirket sayfası 'biz' diliyle konuşur; 'ben', 'isterdim', 'olsam' kurucu sesidir."""
    return sorted({m.group(0) for m in _BEN.finditer(metin or "")})


def koku_bul(metin: str) -> list[str]:
    k = katla(metin)
    bulgu = [x for x in LI_KOKU if x in k]
    bulgu += [x for x in ig_ustasi.KOKU if x in k and x not in bulgu]
    m = _DEGIL_KALIBI.search(metin or "")
    if m:
        bulgu.append("'X değil, Y' kalıbı: " + m.group(0)[:40])
    return bulgu


def olumsuz_dil(metin: str) -> list[str]:
    """Blog hattının olumsuz dil kapısı (sahip kuralı 13.11 / 28.11)."""
    try:
        from jarvis import blog_hatti
    except Exception:  # noqa: BLE001 - modül yoksa kapı yok sayılmaz, aşağıda ele alınır
        return ["olumsuz dil kapısı yüklenemedi"]
    return ["%s: %s" % (b["tur"], b["eslesen"])
            for b in blog_hatti.olumsuz_dil_kapisi("", "tr", ek_metinler=[metin or ""])]


# --------------------------------------------------------------------------
# DENETİM
# --------------------------------------------------------------------------
def bicim_denetle(govde: str, etiketler: list[str]) -> list[str]:
    """LinkedIn biçim kusurları. Boş liste = temiz."""
    notlar = []
    tam = birlestir(govde, etiketler)
    if not UZUNLUK_ALT <= len(tam) <= UZUNLUK_UST:
        notlar.append("Uzunluk %d karakter; hedef %d-%d (hashtag dahil)."
                      % (len(tam), UZUNLUK_ALT, UZUNLUK_UST))
    satirlar = [s.strip() for s in (govde or "").strip().split("\n")]
    dolu = [s for s in satirlar if s]
    if dolu:
        if len(dolu[0]) > ILK_SATIR_TAVAN:
            notlar.append("İlk satır %d karakter (tavan %d); kanca '...daha fazla'dan önce kesilir."
                          % (len(dolu[0]), ILK_SATIR_TAVAN))
        if len(dolu) > 1 and len(dolu[1]) > IKINCI_SATIR_TAVAN:
            notlar.append("İkinci satır %d karakter (tavan %d)." % (len(dolu[1]), IKINCI_SATIR_TAVAN))
        if any(katla(dolu[0]).startswith(z) for z in _ZAYIF_ACILIS):
            notlar.append("Zayıf açılış (selam/önsöz/marka adı); ilk satır kanca olmalı.")
    pars = paragraflar(govde)
    if len(pars) < 4:
        notlar.append("Yalnız %d paragraf; kısa paragraflarla en az 4 blok olmalı." % len(pars))
    uzun = [i + 1 for i, p in enumerate(pars) if len(p) > PARAGRAF_TAVAN]
    if uzun:
        notlar.append("Uzun paragraf (%s. blok) > %d karakter." % (",".join(map(str, uzun)), PARAGRAF_TAVAN))
    soru = (govde or "").count("?")
    if soru != 1:
        notlar.append("Metinde %d soru işareti var; sonda TEK soru olmalı." % soru)
    elif not (pars and pars[-1].rstrip().endswith("?")):
        notlar.append("Soru metnin sonunda değil; son paragraf tek soruyla bitmeli.")
    if _HASHTAG.search(govde or ""):
        notlar.append("Gövdede hashtag var; hashtag'ler yalnız sonda.")
    if not HASHTAG_ALT <= len(etiketler or []) <= HASHTAG_UST:
        notlar.append("%d hashtag; %d-%d olmalı." % (len(etiketler or []), HASHTAG_ALT, HASHTAG_UST))
    emoji = len(_EMOJI.findall(tam))
    if emoji > EMOJI_TAVAN:
        notlar.append("%d emoji, tavan %d." % (emoji, EMOJI_TAVAN))
    if _LINK.search(tam):
        notlar.append("Gövdede link var; LinkedIn linkli postun erişimini kısar, link yazılmaz.")
    if "@" in tam:
        notlar.append("'@' etiketi var; kişi/şirket etiketi elle yapılır, metinde olmaz.")
    if "—" in tam or "–" in tam:
        notlar.append("Uzun tire var (yapay zekâ izi).")
    koku = koku_bul(tam)
    if koku:
        notlar.append("Yapay zekâ kokusu: " + ", ".join(koku[:5]))
    return notlar


def mevzuat_denetle(ham_govde: str, acik_govde: str, etiketler: list[str], eksen: str,
                    kanit_metni: str, muaf: tuple[str, ...] = ()) -> list[str]:
    """Mevzuat + iddia + sahip kuralları. Boş liste = TEMIZ.

    ham_govde: {S#} referansları AÇILMAMIŞ metin (serbest metin denetimi için).
    acik_govde: yayına gidecek metin (birleşim yeni iddia doğurabilir).
    """
    bulgu = []
    serbest = ig_ustasi.serbest_iddia(ham_govde)
    if serbest:
        bulgu.append("Serbest metinde iddia fiili: " + ", ".join(serbest[:5]))
    nesne = ig_ustasi.yasak_nesne(ham_govde, muaf)
    if nesne:
        bulgu.append("Yasak nesne: " + ", ".join(nesne[:6]))
    r = compliance.review(birlestir(acik_govde, etiketler))
    for f in r.findings:
        # GMP/ISO anımı: kurucu ve B2B eksenlerinde şirketin YÖNETİM SİSTEMİ
        # belgesi olarak anılabilir (01.12.2026 kapsam üretimi de içeriyor).
        # Ürün postunda belge = ürün faydası kurgusu olur, orada bulgudur.
        if f.rule == "GMP/ISO kullanımı" and eksen != "MARKA":
            continue
        bulgu.append("%s %s: %s" % (f.label, f.rule, (f.matched or "")[:50]))
    olumsuz = olumsuz_dil(ham_govde)
    if olumsuz:
        bulgu.append("Olumsuz dil: " + ", ".join(olumsuz[:4]))
    temiz = re.sub(r"\{S\d+\}", " ", ham_govde or "")
    if _FIYAT.search(temiz):
        bulgu.append("Fiyat/indirim/kampanya dili: " + _FIYAT.search(temiz).group(0))
    if _RAKIP.search(temiz):
        bulgu.append("Rakip anımı: " + _RAKIP.search(temiz).group(0))
    rakam = kanitsiz_rakamlar(ham_govde, kanit_metni)
    if rakam:
        bulgu.append("Kanıtta olmayan rakam: " + ", ".join(rakam[:6]))
    if re.search(r"(?i)(?<!\w)(?:önce\w*\s+ve\s+sonra\w*|öncesi\w*\s*/\s*sonrası\w*)", temiz):
        bulgu.append("Önce-sonra kalıbı")
    return bulgu


def olc(ham_govde: str, acik_govde: str, etiketler: list[str], eksen: str,
        kanit_metni: str, muaf: tuple[str, ...] = ()) -> dict:
    bicim = bicim_denetle(acik_govde, etiketler)
    mevzuat = mevzuat_denetle(ham_govde, acik_govde, etiketler, eksen, kanit_metni, muaf)
    return {"bicim_notu": bicim, "mevzuat_notu": mevzuat,
            "denetim": "BULGULU" if mevzuat else "TEMIZ",
            "karakter": len(birlestir(acik_govde, etiketler))}


def kapidan_gecer(o: dict) -> bool:
    return o["denetim"] == "TEMIZ" and not o["bicim_notu"]


def yayin_oncesi_engel(metin: str) -> list[str]:
    """Yayın betiğinin son bakışı: onaydan sonra metin değişmiş olsa bile
    bloklu iddia, yasak nesne ya da link LinkedIn'e gitmez."""
    engel = []
    r = compliance.review(metin or "")
    engel += ["%s: %s" % (f.rule, f.matched) for f in r.blocked]
    engel += ig_ustasi.yasak_nesne(metin or "")
    if _LINK.search(metin or ""):
        engel.append("link")
    if not (metin or "").strip():
        engel.append("boş metin")
    return engel


# --------------------------------------------------------------------------
# LINKEDIN "LITTLE TEXT" BİÇİMİ
# --------------------------------------------------------------------------
_AYRILMIS = set("\\|{}@[]()<>#*_~")


SIRKET_URN = "urn:li:organization:145525509"
SIRKET_AD = "L’CARLIÉ"          # LinkedIn sayfa adı birebir (tipografik kesme)
KISI_AD = "Murat Özer Yıldız"   # LinkedIn profil adı birebir


def capraz_etiket(hesap: str, kisi_urn: str = "") -> str:
    """10.12.2026 sahip: "birbirlerine etiket yap, etkileşim artsın".

    Şahsi post L'CARLIÉ sayfasını, şirket postu Özer Yıldız'ı anar. Little
    text mention biçimi; kişi urn'ü yoksa (şahsi bağlantı kurulmadıysa) boş döner.
    """
    if hesap == "SIRKET":
        return "@[%s](%s)" % (KISI_AD, kisi_urn) if kisi_urn.startswith("urn:li:person:") else ""
    return "@[%s](%s)" % (SIRKET_AD, SIRKET_URN)


def etiketli_little_text(metin: str, etiket: str) -> str:
    """Gövde + etiket satırı + hashtag satırı; etiket kaçışsız kalır (mention)."""
    if not etiket:
        return little_text(metin)
    govde, _, son = (metin or "").rstrip().rpartition("\n\n")
    if govde and son.lstrip().startswith("#"):
        return little_text(govde) + "\n\n" + etiket + "\n\n" + little_text(son)
    return little_text(metin) + "\n\n" + etiket


def little_text(metin: str) -> str:
    """/rest/posts 'commentary' alanı ayrılmış karakterleri kaçışlı ister.

    Kaçışsız '(' ya da '#' postu kesik yayınlatır ya da 422 döndürür.
    Hashtag'ler {hashtag|\\#|etiket} şablonuna çevrilir.
    """
    parcalar = []
    son = 0
    for m in _HASHTAG.finditer(metin or ""):
        parcalar.append(_kacir(metin[son:m.start()]))
        parcalar.append("{hashtag|\\#|%s}" % m.group(0)[1:])
        son = m.end()
    parcalar.append(_kacir((metin or "")[son:]))
    return "".join(parcalar)


def _kacir(s: str) -> str:
    return "".join("\\" + c if c in _AYRILMIS else c for c in s)
