#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LINKEDIN GÜNLÜK POST: sahibin ŞAHSİ hesabı için slot başına 1 post.

SAHİP (01.12.2026): günde 2 post, sabah ~08:30 ve akşam ~18:30. Eksenler
dönüşümlü (hepsi): KURUCU (dermokozmetik üretimi, 7 yönetim sistemi
belgesi, e-ticaret/pazaryeri, operasyonda yapay zekâ), MARKA (katalog
cümlesi AYNEN, fiyat yok), B2B (eczane, distribütör, ihracat daveti).

ZİNCİR (Instagram günlük hattıyla aynı desen, en çok 4 model çağrısı)
  eksen (en uzun süredir kullanılmayan) + kanıt (sabit liste + ölçüm)
  -> YAZAR postu JSON yazar ({S#} ürün cümlesi referanslı)
  -> KOD ölçer: biçim (uzunluk, ilk 2 satır, tek soru, hashtag, emoji,
     link), YZ kokusu, iddia fiili, YASAK NESNE, mevzuat, olumsuz dil,
     fiyat, rakip, KANITSIZ RAKAM, son 14 günün konu tekrarı
  -> DİREKTÖR inceler -> kapıdan geçemeyen YAZARA tek tur -> DİREKTÖR son
  -> core.linkedin_gonderi
       whatsapp modu: Jarvis görevi açılır -> öneri -> wa-onay.py sahibe
                      Onayla/Reddet gönderir -> linkedin-yayinla.py yayınlar
       otomatik modu: kapıdan geçen post doğrudan ONAYLANDI

🔴 RAKAM YALNIZ KANITTAN. Kanıt bloğunda olmayan her rakam bulgudur.
🔴 ÜRÜN CÜMLESİ YAZILMAZ, AYIKLANIR ({S#}, ig hattıyla aynı havuz).
🔴 BULGULU POST ONAYA GİTMEZ. TASLAK kalır, sebebi `hata`da yazar.
🔴 AYNI SLOTA İKİNCİ POST YOK ((gun, slot) şemada tekil).
🔴 Bu betik LinkedIn'e DOKUNMAZ. Yayın yalnız linkedin-yayinla.py'de.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import time

KOK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
# Sağlayıcı zaman aşımı: ig hattında ölçüldü (60 sn -> sessiz yedek model).
os.environ.setdefault("JARVIS_PROVIDER_TIMEOUT_S", "480")

from jarvis import linkedin_ustasi as lu  # noqa: E402

# Instagram günlük hattının model çağrısı, JSON onarımı, ürün havuzu ve
# psql işlevleri AYNEN kullanılır (aynı tuzaklar orada ölçülüp kapatıldı).
_sp = importlib.util.spec_from_file_location("ig_gunluk_uret", str(KOK / "scripts" / "ig-gunluk-uret.py"))
ig = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(ig)
psql = ig.psql

IS_ANAHTARI = "linkedin_gunluk"
UZMAN = "linkedin_icerik_direktoru"
MODEL = os.environ.get("LINKEDIN_MODEL", os.environ.get("IG_GUNLUK_MODEL", "claude-sonnet-5-5"))
ONAY_MODU = os.environ.get("LINKEDIN_ONAY_MODU", "whatsapp").strip().lower()
KANIT_DOSYA = KOK / "config" / "linkedin-kanit.json"
SPEC_DIZIN = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "agency" / "pending"
PANEL = "https://jarvis.lcarlie.shop"
KANAL_ADI = {"wix": "kendi e-ticaret sitemiz", "trendyol": "Trendyol", "idefix": "Idefix",
             "hepsiburada": "Hepsiburada", "n11": "n11", "amazon": "Amazon", "pttavm": "PttAVM"}


# --------------------------------------------------------------------------
# KANIT
# --------------------------------------------------------------------------
def _timer_sayisi() -> int | None:
    try:
        p = subprocess.run(["systemctl", "list-timers", "lcarlie-*", "--all", "--no-legend"],
                           capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    n = len([s for s in p.stdout.splitlines() if s.strip()])
    return n or None


def kanit_topla(eksen: str, katalog: dict | None, kanal_sorgu=True) -> list[str]:
    """Yazarın kullanabileceği olgular: sabit liste + bugünkü ölçüm."""
    veri = json.loads(KANIT_DOSYA.read_text(encoding="utf-8"))
    satir = []
    for o in veri["olgular"]:
        if eksen not in o["eksen"]:
            continue
        s = "[%s] %s" % (o["kod"], o["metin"])
        if o.get("kural"):
            s += " KURAL: " + o["kural"]
        satir.append(s)
    if eksen in ("KURUCU", "B2B") and kanal_sorgu:
        try:
            kanallar = [r["kanal"] for r in psql(
                "SELECT row_to_json(t) FROM (SELECT DISTINCT kanal FROM core.pazaryeri_siparis"
                " ORDER BY 1) t;")]
        except SystemExit:
            kanallar = []
        adlar = [KANAL_ADI.get(k, k) for k in kanallar]
        if adlar:
            satir.append("[KANAL_OLCUM] Sipariş alınan satış kanalları: %s "
                         "(core.pazaryeri_siparis). Adet/ciro yazılmaz." % ", ".join(adlar))
    if katalog and eksen in ("KURUCU", "MARKA"):
        # Promosyon ürünleri (matara, çanta...) kozmetik portföyü değildir: INCI'si olan sayılır
        n = len([u for u in katalog.get("urunler") or []
                 if str(u.get("yayinda")).lower() in ("true", "1")
                 and (u.get("inci") or "").strip()])
        if n:
            satir.append("[PORTFOY_OLCUM] Kendi sitemizde yayında %d kozmetik ürün "
                         "(katalog ölçümü; promosyon ürünleri hariç)." % n)
    if eksen == "KURUCU":
        t = _timer_sayisi()
        if t:
            satir.append("[OTOMASYON_OLCUM] Sunucuda %d zamanlanmış otomatik iş çalışıyor "
                         "(systemd ölçümü)." % t)
    return satir


# --------------------------------------------------------------------------
# GEÇMİŞ + SEÇİM
# --------------------------------------------------------------------------
def gecmis_oku(gun: str, gun_sayisi: int = 30) -> list[dict]:
    """Yeniden eskiye: aynı gün AKSAM, SABAH'tan yenidir."""
    return psql(
        "SELECT row_to_json(t) FROM (SELECT gun::text, slot, hesap, eksen, konu, urun_slug, durum"
        " FROM core.linkedin_gonderi WHERE gun > :'gun'::date - :'n'::int"
        " ORDER BY gun DESC, CASE slot WHEN 'AKSAM' THEN 0 ELSE 1 END) t;",
        {"gun": gun, "n": gun_sayisi})


AYNI_GUN_KONULARI: list[str] = []
AKTIF_HESAP = ["SAHSI"]   # olc() şirket sesini denetlesin diye main ayarlar


def son_konular(gecmis: list[dict], gun: str) -> list[str]:
    sinir = (dt.date.fromisoformat(gun) - dt.timedelta(days=lu.TEKRAR_GUN)).isoformat()
    return [r["konu"] for r in gecmis if r["gun"] > sinir and r.get("konu")]


def urun_sec(katalog: dict, gecmis: list[dict], zorla: str = "") -> dict:
    adaylar = ig.uygun_urunler(katalog)
    if zorla:
        adaylar = [u for u in adaylar if u["slug"] == zorla]
    if not adaylar:
        raise SystemExit("DURDU: MARKA ekseni için uygun ürün yok")
    son = {}
    for r in gecmis:
        if r.get("urun_slug") and r["urun_slug"] not in son:
            son[r["urun_slug"]] = r["gun"]
    return sorted(adaylar, key=lambda u: (son.get(u["slug"], "0000-00-00"), u["slug"]))[0]


def marka_adi(urun: dict) -> str:
    return (urun.get("ad") or "").split("(")[0].strip()


# --------------------------------------------------------------------------
# İSTEMLER
# --------------------------------------------------------------------------
PERSONA = {
    "SAHSI": """Sen Özer Yıldız'ın LinkedIn yazarısın. Özer, L'CARLIÉ markasının ve
Lemos Medikal Sağlık A.Ş.'nin kurucusu. Post ONUN ŞAHSİ hesabından, birinci
tekil şahısla ("ben", yer yer "biz") çıkacak. Okur: kozmetik ve sağlık
sektörü profesyonelleri, eczacılar, distribütörler, e-ticaret ve girişim
dünyası. Ton: sade, somut, samimi, kendinden emin; abartısız. Kusursuz
Türkçe dilbilgisi. Kurumsal broşür dili değil, bir kurucunun kendi gözlemi.""",
    "SIRKET": """Sen L'CARLIÉ'nin LinkedIn ŞİRKET SAYFASI yazarısın (Lemos Medikal Sağlık
A.Ş.'nin dermokozmetik markası). Post şirket sayfasından, MARKA SESİYLE ve
"biz" diliyle çıkar. Kurucu anlatısı YOK: "ben" yazılmaz, kurucunun kişisel
hikâyesi anlatılmaz, Özer Yıldız'ın ağzından konuşulmaz. Okur: sektör
profesyonelleri, eczacılar, distribütörler, iş ortağı adayları, aday
çalışanlar. Ton: sade, somut, güven veren, sıcak ama kurumsal; abartısız.
Kusursuz Türkçe dilbilgisi.""",
}

YAZAR_SISTEM = """{persona}

BUGÜNÜN EKSENİ: {eksen_adi}
{eksen_yonergesi}

KANIT KURALI (en önemli kural)
- Olgu ve RAKAM yalnız KANIT bloğundan. Kanıtta olmayan rakam, yüzde, süre,
  müşteri sayısı, ülke adı, ortaklık YAZILMAZ. Kod her rakamı kanıtla
  karşılaştırır; kanıtsız rakam postu düşürür.
- Kanıttaki KURAL satırlarına harfiyen uy.
- Rakam şart değil. Gözlem, karar ve öğrenilen ders rakamsız da güçlüdür.

MEVZUAT (kozmetik; denetlenen NESNE)
- Sağlık/tedavi/hastalık iddiası, semptom (ağrı, kaşıntı, akne, yara...),
  fizyolojik işlev (dolaşım, hücre, kolajen, uyku, onarım...), sonuç vaadi
  ("fark görürsünüz", önce/sonra, "X günde", yüzde, garanti, kanıtlanmış)
  YASAK.
- "En iyi, tek, lider, ilk, bir numara, rakipsiz" YASAK. Başka marka ya da
  "piyasadaki ürünler" anılmaz, kötülenmez. "İçermez" kalıbı yasak.
- Etki fiilleri serbest metinde YASAK: kazandırır, sağlar, korur, besler,
  nemlendirir, azaltır, yatıştırır, rahatlatır, onarır, destekler, önler,
  iyileştirir, güçlendirir, yeniler, canlandırır, giderir.
- Ürünün ne yaptığı YALNIZ {S#} cümleleriyle söylenir: {S1} gibi bir
  referansı kendi satırına TAM CÜMLE olarak koy; kod onaylı cümleyi AYNEN
  yerleştirir. Önüne/arkasına kelime ekleme.
- Fiyat, indirim, kampanya, kupon YAZILMAZ.
- OLUMSUZ DİL YASAK: "yapmaz, olmaz, gerek yok, zorunlu değil, önerilmez,
  kanıtlanmadı, işe yaramaz, efsane" türü hüküm yok. Her cümleyi olumlu kur.

LINKEDIN BİÇİMİ
- İlk 2 satır kancadır: 1. satır en çok 100 karakter, 2. satır en çok 130.
  Selam, önsöz, "bugün", "L'CARLIÉ olarak" ile AÇILMAZ. Somut bir gözlem,
  karar anı ya da merak uyandıran bir cümleyle açıl.
- Kısa paragraflar: her blok 1-3 cümle, en çok 300 karakter, bloklar arası
  BOŞ SATIR. En az 5 blok.
- Toplam 1000-1450 karakter (hashtag'ler hariç); kod hashtag dahil 900-1600
  arası ister.
- Metinde TEK soru işareti olur ve o soru son paragraftır (okura açık uçlu
  bir soru). Başka hiçbir yerde "?" kullanma, retorik soru da yok.
- Hashtag'ler metinde değil "hashtagler" alanında: 3-5 adet, sektörel
  (#dermokozmetik #girişimcilik #eticaret gibi), hastalık adı yok.
- Emoji en çok 2 (tercihen hiç). Link yazma. "@" ile kimseyi etiketleme.
  Uzun tire (—) kullanma.

YAPAY ZEKÂ KOKAN KALIPLAR YASAK
- "X değil, Y'dir" / "sadece X değil" / "bir X değil, bir Y" karşıtlığı.
- günümüzde, hadi gelin, gelin birlikte, bu yazıda, sonuç olarak, özetle,
  unutmayın, peki ya, işte tam bu noktada, hızla değişen dünyada, yolculuk,
  inanılmaz, büyük bir gururla, heyecanla paylaşıyorum, sinerji, vizyoner,
  fark yaratan, değer katan, eşsiz, vazgeçilmez, hiç düşündünüz mü.
- Üçlü sıfat yığını, slogan cümlesi, her paragrafı aynı kalıpla açmak.

TEKRAR YASAĞI: Aşağıdaki son 14 günün konularını TEKRARLAMA; farklı bir
açı ve farklı bir konu seç.

ÇIKTI: yalnız JSON, açıklama yok:
{{"konu": "en çok 60 karakter, postun özgül konusu (tekrar denetimi için)",
  "metin": "postun tamamı, hashtag'siz, paragraflar arasında boş satır",
  "hashtagler": ["#...", "#...", "#..."]}}"""

EKSEN_YONERGE = {
    "KURUCU": ("Kurucunun sektör gözlemi: dermokozmetik üretimi, yönetim sistemi belgeleri ve "
               "denetimle yaşamak, e-ticaret ve pazaryeri deneyimi, operasyonda yapay zekâ "
               "kullanımı. Bir karar anı, bir öğrenme ya da sahadan bir gözlem anlat. Ürün "
               "tanıtma; ürün adı verme."),
    "MARKA": ("Tek bir ürünün hikâyesi: neden geliştirildiği, hangi kullanım anına yazıldığı, "
              "ambalaj ya da formül kararının arkasındaki düşünce. Ürünün NE YAPTIĞINI yalnız "
              "{S#} cümleleriyle söyle (en az 1, en çok 3 referans). Fiyat ve satış çağrısı yok; "
              "son soru okurun deneyimine dair olsun."),
    "B2B": ("İş ortaklığı: eczaneler, dermokozmetik distribütörleri, yurt dışı iş ortakları. "
            "Kurucunun iş birliğine bakışı, bir ortakta aradığı şey, sahadan bir gözlem. "
            "Yapılmış ihracat ya da anlaşma UYDURMA; davet ve açıklık dili kullan. Son soru "
            "sektör profesyonellerine yönelsin."),
}

UZMAN_SISTEM = """Sen bir LinkedIn içerik direktörüsün: kurucu iletişimi ve B2B
sağlık/kozmetik sektöründe 12 yıl. Özer Yıldız'ın (L'CARLIÉ kurucusu) şahsi
hesabı için yazılmış postu yayına hazırlık açısından inceliyorsun. Nazik
değil, net ve somut ol.

Ölçütlerin: ilk 2 satır akışta kaydırmayı durdurur mu; gerçek bir kurucu
sesi mi yoksa kurumsal broşür/yapay zekâ metni mi; özgül mü (başka bir
marka aynısını yazabilir mi); kısa paragraflar; sonda tek ve gerçek bir
soru; Türkçe kusursuz mu; mevzuat; kanıtsız olgu/rakam var mı.

{kurallar}

Kod ölçümleri sana veriliyor. Kod BULGU verdiyse post GECER olamaz.
Düzeltme yazarsan aynı kurallara uy ({S#} referansları korunur; kanıtta
olmayan rakam ekleme).

ÇIKTI: yalnız JSON:
{{"karar": "GECER" | "DUZELT",
  "not": "en çok 300 karakter: neden; DUZELT ise ne değişmeli",
  "yeni_metin": "DUZELT ise düzeltilmiş tam metin (hashtag'siz), yoksa boş",
  "yeni_hashtagler": []}}"""

REVIZYON_EK = """

Aşağıdaki post kalite kapısından GEÇEMEDİ. Direktörün notuna ve kod
bulgularına göre YENİDEN yaz. Aynı JSON şemasıyla döndür."""


def _kurallar() -> str:
    """Direktöre giden kural özeti: yazar isteminin ÇIKTI öncesi kısmı."""
    return "MEVZUAT (" + YAZAR_SISTEM.split("ÇIKTI:")[0].split("MEVZUAT (", 1)[1]


SIRKET_YONERGE = {
    "KURUCU": ("Şirket ve sektör: dermokozmetik üretimi, yönetim sistemi belgeleriyle çalışma "
               "düzeni, e-ticaret ve pazaryeri, operasyonda yapay zekâ. Ekibin çalışma biçimini "
               "ve şirketin bakışını 'biz' diliyle anlat; kurucunun kişisel anısı yok. Ürün adı "
               "verme."),
}


def yazar_sistemi(eksen: str, hesap: str = "SAHSI") -> str:
    yonerge = (SIRKET_YONERGE.get(eksen) if hesap == "SIRKET" else None) or EKSEN_YONERGE[eksen]
    return (YAZAR_SISTEM.replace("{persona}", PERSONA[hesap])
            .replace("{eksen_adi}", lu.EKSEN_ADI[eksen])
            .replace("{eksen_yonergesi}", yonerge)
            .replace("{{", "{").replace("}}", "}"))


def yazar_istegi(eksen: str, slot: str, gun: str, kanit: list[str], konular: list[str],
                 urun: dict | None, havuz: list[str]) -> str:
    parca = ["GÜN: %s · SLOT: %s (%s)" % (gun, slot, "sabah okuması" if slot == "SABAH" else "akşam okuması"),
             "", "KANIT:", *kanit, "",
             "SON 14 GÜNÜN KONULARI (tekrarlama):",
             *(["- " + k for k in konular] or ["- (yok)"])]
    if urun:
        parca += ["", "ÜRÜN: %s" % marka_adi(urun),
                  "KULLANIM: %s" % (urun.get("kullanim") or "-")[:400],
                  "CÜMLE HAVUZU (ürün etkisi yalnız bunlardan, referansla):",
                  *["{S%d} %s" % (i + 1, c) for i, c in enumerate(havuz)],
                  "ZORUNLU UYARILAR (gerekirse aynen):",
                  *["- " + x for x in (urun.get("zorunlu_uyarilar") or [])[:4]]]
    return "\n".join(parca)


# --------------------------------------------------------------------------
# ÖLÇÜM
# --------------------------------------------------------------------------
def _ac(metin: str, havuz: list[str]) -> str:
    acik, _ = ig.genislet(metin, havuz)
    return ig.ig_ustasi.noktalama_duzelt(ig.ig_ustasi.insanlastir(acik))


def olc(taslak: dict, eksen: str, kanit: list[str], havuz: list[str], konular: list[str],
        muaf: tuple = ()) -> dict:
    ham = (taslak.get("metin") or "").strip()
    _, eksik = ig.genislet(ham, havuz)
    acik = _ac(ham, havuz)
    # paragraf aralarını koru: noktalama_duzelt satır sonlarını değiştirmez
    etiketler = lu.hashtag_temizle(taslak.get("hashtagler"))
    o = lu.olc(ham, acik, etiketler, eksen, "\n".join(kanit), muaf)
    if eksik:
        o["mevzuat_notu"].append("Havuzda olmayan cümle referansı: " + ", ".join(eksik))
        o["denetim"] = "BULGULU"
    if eksen == "MARKA" and not re.search(r"\{S\d+\}", ham):
        o["bicim_notu"].append("MARKA postunda en az bir {S#} ürün cümlesi olmalı.")
    tekrar = lu.konu_tekrari(taslak.get("konu") or "", konular)
    if tekrar:
        o["bicim_notu"].append("Konu tekrarı (son 14 gün): " + tekrar)
    # Aynı gün diğer hesabın konusu: daha sıkı eşik (iki hesap aynı günü
    # aynı konuyla doldurmasın).
    if AKTIF_HESAP[0] == "SIRKET":
        ben = lu.tekil_birinci_sahis(re.sub(r"\{S\d+\}", " ", ham))
        if ben:
            o["bicim_notu"].append("Şirket sayfası 'biz' diliyle yazılır; kurucu sesi: " + ", ".join(ben[:5]))
    ayni = lu.konu_tekrari(taslak.get("konu") or "", AYNI_GUN_KONULARI, lu.AYNI_GUN_ESIK)
    if ayni and not tekrar:
        o["bicim_notu"].append("Bugün diğer hesapta işlenen konuya çok yakın: " + ayni)
    o.update({"acik": acik, "etiketler": etiketler, "ham": ham,
              "konu": (taslak.get("konu") or "").strip()[:120]})
    return o


def _olcum_ozeti(o: dict) -> dict:
    return {"konu": o["konu"], "metin_referansli": o["ham"], "metin_yayindaki": o["acik"],
            "hashtagler": o["etiketler"], "karakter": o["karakter"],
            "kod_olcumu": {"bicim_notlari": o["bicim_notu"], "mevzuat": o["denetim"],
                           "mevzuat_notlari": o["mevzuat_notu"]}}


def direktor(o: dict, kanit: list[str], havuz: list[str]) -> dict:
    sistem = (UZMAN_SISTEM.replace("{kurallar}", _kurallar())
              .replace("{{", "{").replace("}}", "}"))
    istek = "KANIT:\n%s\n\nCÜMLE HAVUZU:\n%s\n\nPOST:\n%s" % (
        "\n".join(kanit), "\n".join("{S%d} %s" % (i + 1, c) for i, c in enumerate(havuz)) or "-",
        json.dumps(_olcum_ozeti(o), ensure_ascii=False, indent=1))
    return ig._cagir(sistem, istek, 16000) or {}


# --------------------------------------------------------------------------
# ONAY
# --------------------------------------------------------------------------
def oneri_gerekcesi(satir: dict) -> str:
    """REQUEST_HUMAN_REVIEW 'reason' (<= 2000). wa-onay.py 1. satırı konu,
    sonraki satırları (Dayanak: hariç) ~600 karakterlik özet yapar."""
    saat = "%02d:%02d" % lu.SLOT_SAATI[satir["slot"]]
    bas = "LinkedIn %s · %s %s · %s · %s" % (
        "Şirket" if satir.get("hesap") == "SIRKET" else "Şahsi",
        {"SABAH": "Sabah", "OGLEN": "Öğlen"}.get(satir["slot"], "Akşam"), saat,
        dt.date.fromisoformat(satir["gun"]).strftime("%d.%m"), lu.EKSEN_ADI[satir["eksen"]])
    son = ("Dayanak: konu \"%s\"; kod denetimi %s; direktör %s. Onaylanırsa %s'dan sonra "
           "%s LinkedIn hesabında yayınlanır, reddedilirse yayınlanmaz. Panel: %s"
           % (satir["konu"][:80], satir["denetim"], satir["uzman_karari"], saat,
              lu.HESAP_ADI[satir.get("hesap", "SAHSI")], PANEL))
    govde = satir["metin"]
    yer = 1950 - len(bas) - len(son) - 2
    if len(govde) > yer:
        govde = govde[:yer - 1].rstrip() + "…"
    return "\n".join([bas, govde, son])


def onaya_gonder(gonderi_id: int, satir: dict) -> int:
    """Ajans şartnamesi + Jarvis görevi. Döngü öneriyi yazar (firewall ve
    sözleşme kapılarından geçerek); wa-onay.py sahibe gönderir."""
    slug = "linkedin-%d-%s-%s" % (gonderi_id, satir["gun"], satir["slot"].lower())
    hesap_adi = lu.HESAP_ADI[satir.get("hesap", "SAHSI")]
    SPEC_DIZIN.mkdir(parents=True, exist_ok=True)
    spec = {"product": "LinkedIn (%s)" % hesap_adi, "concept_name": satir["konu"][:70],
            "kaynak": "linkedin-gunluk", "gonderi_id": gonderi_id,
            "payload": {"subject_ref": "linkedin:%d" % gonderi_id,
                        "reason": oneri_gerekcesi(satir)}}
    yol = SPEC_DIZIN / ("%s.json" % slug)
    yol.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    os.environ.setdefault("JARVIS_MEMORY_TRANSPORT", "local-docker")
    from jarvis.operator import OperatorSession
    sonuc = OperatorSession(host=None).create_task("HUMAN_REVIEW_REQUEST", slug)
    task_id = str(sonuc.get("task_id") or "").strip()
    if not task_id.isdigit():
        raise RuntimeError("gorev acilamadi: %r" % sonuc)
    return int(task_id)


# --------------------------------------------------------------------------
def varsayilan_slot(simdi: dt.datetime) -> str:
    return "SABAH" if simdi.hour < 11 else ("OGLEN" if simdi.hour < 15 else "AKSAM")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", default="", help="SABAH | AKSAM (şahsi) | OGLEN (şirket); varsayılan saate göre")
    ap.add_argument("--gun", default="", help="YYYY-MM-DD (varsayılan bugün)")
    ap.add_argument("--eksen", default="", help="KURUCU | MARKA | B2B (döngü yerine)")
    ap.add_argument("--urun", default="", help="MARKA ekseninde ürün slug'ı")
    ap.add_argument("--kuru", action="store_true", help="DB'ye yazmadan, onaya göndermeden göster")
    a = ap.parse_args()
    t0 = time.time()
    simdi = dt.datetime.now()
    gun = a.gun or simdi.date().isoformat()
    slot = (a.slot or varsayilan_slot(simdi)).upper()
    if slot not in lu.SLOT_SAATI:
        raise SystemExit("DURDU: slot SABAH ya da AKSAM olmalı")
    if ONAY_MODU not in ("whatsapp", "otomatik"):
        raise SystemExit("DURDU: LINKEDIN_ONAY_MODU whatsapp|otomatik olmalı, gelen: %r" % ONAY_MODU)

    hesap = lu.slot_hesabi(slot)
    if hesap == "SIRKET" and os.environ.get("LINKEDIN_SIRKET_AKTIF", "false").strip().lower() not in ("1", "true", "evet"):
        print("SIRKET_KAPALI: LINKEDIN_SIRKET_AKTIF=false -- şirket sayfası postu üretilmedi")
        return 0
    if not a.kuru and psql(
            "SELECT row_to_json(t) FROM (SELECT count(*) n FROM core.linkedin_gonderi"
            " WHERE gun = :'gun'::date AND slot = :'slot' AND hesap = :'hesap') t;",
            {"gun": gun, "slot": slot, "hesap": hesap})[0]["n"]:
        print("bu slotun postu zaten var (%s %s) -- ikinci post yazılmaz" % (gun, slot))
        return 0

    gecmis = gecmis_oku(gun)
    # Eksen döngüsü hesap başınadır; konu tekrarı İKİ hesabı birlikte tarar
    # (aynı gün şahsi ve şirket postu aynı konuyu işlemesin).
    eksen = (a.eksen or lu.eksen_sec([r["eksen"] for r in gecmis
                                      if r.get("hesap", "SAHSI") == hesap])).upper()
    if eksen not in lu.EKSENLER:
        raise SystemExit("DURDU: eksen KURUCU|MARKA|B2B olmalı")
    konular = son_konular(gecmis, gun)
    AKTIF_HESAP[0] = hesap
    AYNI_GUN_KONULARI[:] = [r["konu"] for r in gecmis if r["gun"] == gun and r.get("konu")]
    katalog = json.loads(ig.KATALOG.read_text(encoding="utf-8")) if ig.KATALOG.exists() else None
    urun, havuz, muaf = None, [], ()
    if eksen == "MARKA":
        if not katalog:
            raise SystemExit("DURDU: katalog yok -- MARKA ekseni yazılamaz")
        urun = urun_sec(katalog, gecmis, a.urun)
        havuz = [ig.havuz_temizle(c) for c in urun["satis_cumleleri"] if len(c) < 240]
        muaf = tuple(urun.get("zorunlu_uyarilar") or ())
    kanit = kanit_topla(eksen, katalog)
    print("LINKEDIN %s %s %s · eksen %s%s · mod %s · model %s" % (
        hesap, gun, slot, eksen, (" · ürün " + marka_adi(urun)) if urun else "", ONAY_MODU, MODEL))

    # ig hattının _cagir'i bu iş anahtarı ve modelle kullanılır.
    ig.MODEL, ig.IS_ANAHTARI = MODEL, IS_ANAHTARI

    # 1) YAZAR
    taslak = ig._cagir(yazar_sistemi(eksen, hesap),
                       yazar_istegi(eksen, slot, gun, kanit, konular, urun, havuz), 20000)
    o = olc(taslak, eksen, kanit, havuz, konular, muaf)

    # 2) DİREKTÖR
    duzeltildi = False    # direktörün kendi düzeltmesi kapıdan geçip uygulandı mı
    ilk = direktor(o, kanit, havuz)
    if ilk.get("karar") == "DUZELT" and (ilk.get("yeni_metin") or "").strip():
        yeni = {"konu": o["konu"], "metin": ilk["yeni_metin"],
                "hashtagler": ilk.get("yeni_hashtagler") or o["etiketler"]}
        o2 = olc(yeni, eksen, kanit, havuz, konular, muaf)
        if lu.kapidan_gecer(o2) or not lu.kapidan_gecer(o):
            o = o2
            duzeltildi = lu.kapidan_gecer(o2)
    karar = ilk

    # 3) GEÇEMEDİYSE YAZARA TEK TUR + DİREKTÖR SON KARAR
    revize = False
    if not lu.kapidan_gecer(o) or (ilk.get("karar") == "DUZELT" and not (ilk.get("yeni_metin") or "").strip()):
        notlar = _olcum_ozeti(o)
        notlar["direktor_notu"] = ilk.get("not", "")
        rev = ig._cagir(yazar_sistemi(eksen, hesap) + REVIZYON_EK,
                        yazar_istegi(eksen, slot, gun, kanit, konular, urun, havuz)
                        + "\n\nGEÇEMEYEN POST:\n" + json.dumps(notlar, ensure_ascii=False, indent=1),
                        20000)
        if (rev.get("metin") or "").strip():
            o = olc(rev, eksen, kanit, havuz, konular, muaf)
            revize = True
            duzeltildi = False
            karar = direktor(o, kanit, havuz)
            if karar.get("karar") == "DUZELT" and (karar.get("yeni_metin") or "").strip():
                o3 = olc({"konu": o["konu"], "metin": karar["yeni_metin"],
                          "hashtagler": karar.get("yeni_hashtagler") or o["etiketler"]},
                         eksen, kanit, havuz, konular, muaf)
                if lu.kapidan_gecer(o3):
                    o = o3
                    duzeltildi = True

    gecer = lu.kapidan_gecer(o)
    ukarar = karar.get("karar") or "INCELENMEDI"
    if ukarar not in ("GECER", "DUZELT"):
        ukarar = "INCELENMEDI"
    if ukarar == "DUZELT" and duzeltildi and gecer:
        # Direktör kendi düzeltmesini yazdı ve o metin kapıdan geçti: yayına
        # giden metin direktörün metnidir.
        ukarar = "GECER"
        karar = dict(karar, **{"not": "[direktör düzeltti] " + (karar.get("not") or "")})
    if ukarar == "GECER" and not gecer:
        ukarar = "DUZELT"          # kod kapısı direktörden üstündür
    metin = lu.birlestir(o["acik"], o["etiketler"])
    modeller = " · ".join(dict.fromkeys(ig.CAGRILAR))
    unot = ("[revize edildi] " if revize else "") + (karar.get("not") or "").strip()
    print("\n----- POST (%d karakter · %s · direktör %s%s) -----\n%s\n-----" % (
        len(metin), o["denetim"], ukarar, " · revize" if revize else "", metin))
    if not gecer:
        print("KAPI: " + " | ".join(o["bicim_notu"] + o["mevzuat_notu"]))
    print("konu: %s\nmodeller: %s · %d çağrı · %.1f sn" % (o["konu"], modeller, len(ig.CAGRILAR),
                                                           time.time() - t0))
    if a.kuru:
        return 0

    satir = {"gun": gun, "slot": slot, "hesap": hesap, "eksen": eksen, "konu": o["konu"] or "(konusuz)",
             "urun": (urun or {}).get("slug") or "", "metin": metin, "karakter": o["karakter"],
             "etiket": " ".join(o["etiketler"]), "kanit": "\n".join(kanit),
             "denetim": o["denetim"], "dnot": " · ".join(o["mevzuat_notu"])[:1500],
             "bnot": " · ".join(o["bicim_notu"])[:1500], "ukarar": ukarar, "unot": unot[:1500],
             "mod": ONAY_MODU, "modeller": modeller,
             "hata": "" if gecer else ("Kapıdan geçmedi, onaya gönderilmedi: "
                                       + " · ".join(o["bicim_notu"] + o["mevzuat_notu"]))[:1500]}
    yazilan = psql("""WITH i AS (INSERT INTO core.linkedin_gonderi
        (gun, slot, hesap, eksen, konu, urun_slug, metin, karakter, hashtagler, kanit, denetim,
         denetim_notu, bicim_notu, uzman_karari, uzman_notu, durum, onay_modu, hata, modeller)
        VALUES (:'gun'::date, :'slot', :'hesap', :'eksen', :'konu', NULLIF(:'urun', ''), :'metin',
                :'karakter'::int, string_to_array(NULLIF(:'etiket', ''), ' '), :'kanit',
                :'denetim', NULLIF(:'dnot', ''), NULLIF(:'bnot', ''), :'ukarar',
                NULLIF(:'unot', ''), 'TASLAK', :'mod', NULLIF(:'hata', ''), :'modeller')
        ON CONFLICT (gun, slot, hesap) DO NOTHING RETURNING gonderi_id)
        SELECT row_to_json(i) FROM i;""", satir)
    if not yazilan:
        print("bu slot bu arada başka bir koşuda yazıldı -- dokunulmadı")
        return 0
    gid = int(yazilan[0]["gonderi_id"])
    if not gecer:
        print("gonderi_id=%d TASLAK (kapıdan geçmedi, onaya gitmedi)" % gid)
        return 0
    if ONAY_MODU == "otomatik":
        psql("UPDATE core.linkedin_gonderi SET durum = 'ONAYLANDI', onay_at = now(),"
             " guncelleme_at = now() WHERE gonderi_id = :'id'::bigint;", {"id": gid})
        print("gonderi_id=%d ONAYLANDI (otomatik mod)" % gid)
        return 0
    try:
        task_id = onaya_gonder(gid, satir)
    except Exception as hata:  # noqa: BLE001 - post kaybolmaz, panelde TASLAK durur
        psql("UPDATE core.linkedin_gonderi SET hata = :'h', guncelleme_at = now()"
             " WHERE gonderi_id = :'id'::bigint;",
             {"id": gid, "h": "Onaya gönderilemedi: %s" % str(hata)[:300]})
        print("gonderi_id=%d TASLAK -- onaya gönderilemedi: %s" % (gid, str(hata)[:200]))
        return 1
    psql("UPDATE core.linkedin_gonderi SET durum = 'ONAY_BEKLIYOR', gorev_id = :'t'::bigint,"
         " guncelleme_at = now() WHERE gonderi_id = :'id'::bigint;", {"id": gid, "t": task_id})
    print("gonderi_id=%d ONAY_BEKLIYOR · gorev %d (Jarvis döngüsü öneriyi yazar, wa-onay gönderir)"
          % (gid, task_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
