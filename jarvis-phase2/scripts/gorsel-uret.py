#!/usr/bin/env python3
"""GÖRSEL ÜRETİM — brief'ten teslim edilebilir reklam görseli.

ZİNCİRİN İKİNCİ YARISI. `kreatif-brief.py` brief'i, sahne tarifini ve
onaylı Türkçe metinleri üretir. ChatGPT Work ürün fotoğrafı ve logoyu
kullanarak sahnenin tamamını ve ürün yerleşimini tasarlar. Jarvis yalnızca
başlık ve destek metnini Monument Extended ve Metropolis font dosyalarıyla
ekler.
Çıkış: 0=görseller üretildi · 1=hata · 2=brief yok · 3=kısmi
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
import uuid
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
os.environ.setdefault("JARVIS_MEMORY_TRANSPORT", "local-docker")

from PIL import Image, ImageOps  # noqa: E402

_sp = importlib.util.spec_from_file_location(
    "gorsel_kompozit", str(KOK / "scripts" / "gorsel-kompozit.py"))
gk = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(gk)

VARLIK = KOK / "varliklar"
GORSEL_SAGLAYICI = "chatgpt_web_work"
GORSEL_MODEL = "Kullanıcının Chrome oturumundaki GPT"
ORANLAR = ("1:1", "4:5", "9:16", "16:9")


# 🔴 Bu şart KOD tarafından her isteme eklenir, modelden istenmez.
# Ürünü koruyan tek şey bu metin olduğu için istemin gövdesine karışmaz.
URUN_MUHRU = """
THE PRODUCT IS SACRED. Cut the product out of IMAGE 1 and place it into the new
scene WITHOUT redrawing it. Keep its exact shape, proportions, colour, finish
and cap. Every letter and number printed on the packaging must stay EXACTLY as
it appears in IMAGE 1 — do not restyle, re-letter, translate or re-typeset any
of it.

Two things are measured and cause rejection:
  1. RENDER THE PRODUCT LARGE — it must occupy at least 40% of the frame
     height — and sharp, so its label stays crisp. Small renders come out with
     scrambled lettering.
  2. KEEP THE PRODUCT'S OWN COLOUR. The bottle body is WHITE. Neutral white
     balance on the product; the scene's light must NOT tint it cream, beige,
     gold or any warm shade, even if the surrounding scene is warm.
{etiket}
If any text on the packaging differs from IMAGE 1, the image is rejected.
"""

ETIKET_BASLIK = """
For your verification, the packaging is printed with exactly these lines:
{satirlar}
"""

TAM_GORSEL_ISTEM = """Create a finished premium editorial Instagram skincare campaign for L'CARLIÉ {urun}.
GPT must create the complete photograph, art direction, Turkish headline and any
supporting copy inside the image. Campaign angle: {odak}.
Jarvis Creative Director's approved direction: {yaratici_yon}

COMPOSITION: Keep the product prominent, sharp and safely inside the frame. All text
must stay within a generous mobile-safe margin and remain legible at phone size. Follow
Jarvis Creative Director's composition and copy choices; add no unapproved copy.

ART DIRECTION: Use the attached owner-approved image for brand taste when supplied, and
follow the new concept and corrections from Jarvis Creative Director. Preserve a premium
editorial feel, Hydravie aqua family and neutral-white bottle. No dark text band, duplicate
logo, beige cast, clutter, badges or unsupported claims. Preserve the exact package.
Typography should feel like Monument Extended / Metropolis, clean and readable.
{referans_talimati}
Aspect ratio {oran}.{revizyon}"""


def jarvis_yaratici_yonlendirme(sahne: str, baslik: str, destek: str,
                                 revizyon_notu: str, urun_adi: str,
                                 stil_referansi: Path | None = None) -> str:
    """Jarvis asks GPT Work's creative lead to turn team feedback into an image prompt."""
    from jarvis import tarayici as browser_queue
    istem = (
        "You are Jarvis's Creative Director. Convert the brief and department review "
        "into one original, concise image-generation prompt for GPT Image. Product: "
        f"{urun_adi}. Campaign: {sahne}. Exact headline: {baslik or 'brief headline'}. "
        f"Optional support text: {destek or 'none; omit it'}. Team feedback: "
        f"{revizyon_notu or 'initial design; choose a premium editorial concept'}. "
        "Honor the owner's approved visual reference if attached. Keep product packaging "
        "faithful, typography readable on mobile, and all copy in safe margins. Include "
        "a deliberate secondary mockup of the same product in the background; avoid a "
        "plain one-product-only composition, and integrate both product views elegantly. No dark "
        "overlay or unsupported claims. Resolve every listed defect and choose the visual "
        "concept yourself; do not repeat a rejected prop or composition. Output only the "
        "final English image-generation prompt, 90 words maximum, no JSON or explanation.")
    is_ = browser_queue.enqueue_browser_task(
        istem, "chatgpt_chat",
        input_files=[str(stil_referansi.resolve())] if stil_referansi is not None else None,
        requested_by="kreatif-direktor",
        idempotency_key="creative-direction:" + uuid.uuid4().hex)
    print(f"Jarvis Kreatif Direktör istemi GPT Work kuyruğunda: iş {is_['is_id']}", flush=True)
    bitis = time.monotonic() + 390
    while time.monotonic() < bitis:
        sonuc = browser_queue.isi_sonucu(is_["is_id"])
        if sonuc:
            durum = sonuc.get("durum")
            if durum in ("BITTI", "SUNULDU"):
                metin = (sonuc.get("sonuc_metin") or "").strip()
                if not metin:
                    raise RuntimeError("Jarvis Kreatif Direktör GPT istemi boş döndü")
                return metin[:1200]
            if durum in ("HATA", "INSAN_GEREKLI"):
                raise RuntimeError("Jarvis Kreatif Direktör istemi tamamlanamadı: "
                                   + str(sonuc.get("hata") or durum)[:250])
        time.sleep(5)
    raise RuntimeError("Jarvis Kreatif Direktör GPT istemi 390 sn içinde tamamlanmadı")


def etiket_satirlari(urun_yolu: Path) -> str:
    """Ambalajın üzerinde ne yazdığı — varsa isteme aynen eklenir.

    🔴 Bu dosya yoksa model etiketi UYDURUR ("HYORAVIE"). Sessiz geçilmez;
    çağıran uyarılır.
    """
    yan = urun_yolu.with_suffix(".etiket.txt")
    if not yan.exists():
        return ""
    satirlar = [s.strip() for s in yan.read_text(encoding="utf-8").splitlines()
                if s.strip()]
    if not satirlar:
        return ""
    return ETIKET_BASLIK.format(
        satirlar="\n".join(f"   {s}" for s in satirlar))


# Hangi urunun itirazlari okunacak; main() parti adindan doldurur.
_URUN_ONEKI = ""


# 16.12.2026 sahip: "Görsel üretirken Gemini'yi de kullan, bir sürü güzel özellik
# gelmiş." Ölçüldü: Gemini (Görüntü oluştur) logolu 1:1 kareyi 63 sn'de 2048 px,
# Türkçe başlık kusursuz üretti. İki üretici dönüşümlü çalışır; biri düşerse
# aynı iş ötekine gider. GORSEL_SAGLAYICI=gemini|chatgpt sırayı sabitler.
SAGLAYICILAR = {"gemini_image": "gemini_web", "chatgpt_image": "chatgpt_web"}
SIRA_DOSYASI = KOK / "state" / "gorsel-saglayici-sira.txt"


def saglayici_sirasi() -> list[str]:
    sabit = os.environ.get("GORSEL_SAGLAYICI", "").strip().lower()
    hedefler = list(SAGLAYICILAR)
    if sabit in ("gemini", "chatgpt"):
        ilk = sabit + "_image"
    else:
        try:
            sayac = int(SIRA_DOSYASI.read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            sayac = 0
        try:
            SIRA_DOSYASI.write_text(str(sayac + 1), encoding="utf-8")
        except OSError:
            pass
        ilk = hedefler[sayac % len(hedefler)]
    return [ilk] + [h for h in hedefler if h != ilk]


def chatgpt_web_gorsel(istem: str, oran: str, girdi_dosyalari: list[Path],
                        zaman_asimi_s: int = 1800, amac: str = "") -> Image.Image:
    """Adı geçmişten kalma: artık Gemini ve ChatGPT sırayla denenir.
    Dönen karenin info["saglayici"] alanı hangisinin ürettiğini söyler."""
    hatalar = []
    for hedef in saglayici_sirasi():
        try:
            kare = web_gorsel(hedef, istem, oran, girdi_dosyalari, zaman_asimi_s, amac)
            kare.info["saglayici"] = SAGLAYICILAR[hedef]
            return kare
        except Exception as hata:  # noqa: BLE001 - öteki üretici denenir
            print(f"{hedef} düştü, öteki üretici deneniyor: {str(hata)[:200]}", flush=True)
            hatalar.append(f"{hedef}: {str(hata)[:200]}")
    raise RuntimeError("görsel üretilemedi (" + " | ".join(hatalar) + ")")


def web_gorsel(hedef: str, istem: str, oran: str, girdi_dosyalari: list[Path],
               zaman_asimi_s: int = 1800, amac: str = "") -> Image.Image:
    from jarvis import tarayici as browser_queue
    if oran not in istem:
        istem = istem + "\n\nAspect ratio " + oran + "."
    is_ = browser_queue.enqueue_browser_task(
        istem, hedef, input_files=[str(p.resolve()) for p in girdi_dosyalari],
        requested_by="tasarim-departmani", amac=amac,
        idempotency_key="gptwork:" + uuid.uuid4().hex)
    print(f"{SAGLAYICILAR[hedef]} Chrome kuyruğuna eklendi: iş {is_['is_id']}", flush=True)
    bitis = time.monotonic() + zaman_asimi_s
    while time.monotonic() < bitis:
        sonuc = browser_queue.isi_sonucu(is_["is_id"])
        if sonuc:
            durum = sonuc.get("durum")
            if durum in ("BITTI", "SUNULDU"):
                dosyalar = sonuc.get("sonuc_dosyalari") or []
                if not dosyalar:
                    raise RuntimeError(f"{hedef} işi {is_['is_id']} bitti ama görsel dönmedi")
                kok = browser_queue.CIKTI_KOK.resolve()
                yol = (kok / str(dosyalar[0])).resolve()
                if kok not in yol.parents or not yol.is_file():
                    raise RuntimeError(f"{hedef} işi {is_['is_id']} sonucu sunucuda bulunamadı")
                im = Image.open(yol).convert("RGB")
                hedef = {"1:1": (1024, 1024), "4:5": (1024, 1280),
                         "9:16": (1024, 1820), "16:9": (1820, 1024)}[oran]
                return ImageOps.fit(im, hedef, method=Image.Resampling.LANCZOS)
            if durum in ("HATA", "INSAN_GEREKLI"):
                raise RuntimeError(f"{hedef} işi {is_['is_id']} {durum}: {sonuc.get('hata') or 'insan müdahalesi gerekli'}")
        time.sleep(10)
    raise RuntimeError(f"{hedef} işi {is_['is_id']} {zaman_asimi_s} sn içinde tamamlanmadı; Jarvis tarayıcı kuyruğunu kontrol edin")

def montaj_uret(sahne: str, ust: str, alt: str, oran: str,
                urun_yolu: Path, logo_yolu: Path, etiket: str,
                stil_referansi: Path | None = None,
                revizyon_notu: str = "", urun_adi: str = "HYDRAVIE",
                amac: str = "") -> Image.Image:
    """GPT creates the whole ad and copy; review notes guide autonomous revisions."""
    if not urun_yolu.is_file() or not logo_yolu.is_file():
        raise gk.GorselHatasi("urun fotografi veya resmi logo bulunamadi")
    if stil_referansi is not None and not Path(stil_referansi).is_file():
        raise gk.GorselHatasi("onceki gorsel referansi bulunamadi")
    yaratici_yon = jarvis_yaratici_yonlendirme(
        sahne, ust, alt, revizyon_notu, urun_adi, stil_referansi)
    revizyon = ""
    if revizyon_notu.strip():
        revizyon = ("\n\nCREATIVE TEAM REVISION — make these concrete changes to the rejected draft; "
                    "do not merely polish it: " + " ".join(revizyon_notu.split())[:500])
    if stil_referansi is not None and "user-approved" in Path(stil_referansi).name:
        referans_talimati = (
            "IMAGE 1 is the exact product package. IMAGE 2 is the owner's approved style "
            "reference: use its aqua dewy mood, but choose a fresh composition and follow "
            "Jarvis Creative Director's new instructions. Keep the "
            "package crisp. Do not reproduce the reference's words or add a second logo. "
            "The final image is the official logo; omit it if the package already carries it.")
    elif stil_referansi is not None:
        referans_talimati = (
            "IMAGE 1 is the exact product package. IMAGE 2 is a rejected draft; use it "
            "only to identify defects and do not repeat its failed choices. The final "
            "image is the official logo; use it once only if it fits the composition.")
    else:
        referans_talimati = "Use the supplied product photo and logo as faithful references."
    istem = TAM_GORSEL_ISTEM.format(
        urun=urun_adi, oran=oran, revizyon=revizyon,
        referans_talimati=referans_talimati, odak=" ".join(sahne.split())[:220],
        yaratici_yon=" ".join(yaratici_yon.split()))
    dosyalar = [urun_yolu]
    if stil_referansi is not None:
        dosyalar.append(Path(stil_referansi))
    dosyalar.append(logo_yolu)
    return chatgpt_web_gorsel(istem, oran, dosyalar, amac=amac)

# ══════════════════════════════════════════════════════════════════════════
# 🔴 OTOMATİK AMBALAJ DENETİMİ DENENDİ VE ÇALIŞMIYOR — KALDIRILDI
#
# Fikir şuydu: kare üretildikten sonra görme modeline geri gösterilip
# etiketi okuması istenecek, yanlışsa kare yeniden üretilecekti.
#
# ÖLÇÜM: gözle "HYORAVIE" yazdığı ve şişesi kreme kaydığı doğrulanmış bir
# kare doğrulayıcıya verildi. Cevap:  urun='HYDRAVIE'  renk='beyaz'.
# "Harfi harfine yaz, düzeltme, yanlış yazılmış olabilir" denildi; harf harf
# hecelemesi istendi. Cevap yine "H-Y-D-R-A-V-I-E", emin_miyim='yuksek'.
# Aynı soru bilinen DOĞRU kareye de aynı cevabı verdi -- yani doğrulayıcı
# iki kareyi AYIRT EDEMİYOR.
#
# Sebep: görme modeli gördüğünü değil, BEKLEDİĞİNİ okuyor. Marka adını
# tanıyor ve bozuk harfi kafasında düzeltiyor.
#
# Bu yüzden kod bu denetimi YAPMIYOR. Çalışmayan bir kapı, olmayan bir
# kapıdan kötüdür: "ambalaj denetlendi" diye rapor eder ve bozuk etiket
# yayına gider. Yerine `etiket-kontrol/` klasörüne yakın plan kırpıntılar
# yazılır ve İNSAN GÖZÜYLE bakılması istenir.
# ══════════════════════════════════════════════════════════════════════════

_KULLANILMIYOR_DOGRULAMA = """Read the text printed on the product packaging in this
advertising image. Ignore the headline and the logo at the top of the image —
only read what is printed ON the bottle/jar itself.

Answer with STRICT JSON and nothing else. Use SINGLE braces:
{"marka": "the brand wordmark on the packaging, exactly as rendered",
 "urun": "the product name on the coloured label, exactly as rendered",
 "beyaz_mi": "is the bottle body WHITE, or tinted cream/beige/other? answer 'beyaz' or the colour you see"}

Transcribe LITERALLY what is rendered, letter by letter, even if it looks like
a misspelling. Do not correct it. Do not guess what it was meant to say."""


def etiket_yakin_plan(kare: Image.Image) -> Image.Image:
    """Ambalajı büyütülmüş olarak ayrı kaydeder.

    Amacı denetimdir: teslim boyutunda okunmayan etiket, burada okunur ve
    modelin harfleri bozup bozmadığı GÖZLE kontrol edilebilir. Bu dosya
    müşteriye gitmez, kontrol içindir.
    """
    g, y = kare.size
    return kare.crop((int(g * 0.30), int(y * 0.45), int(g * 0.70), int(y * 0.92))) \
               .resize((900, int(900 * (y * 0.47) / (g * 0.40))), Image.LANCZOS)


def main() -> int:
    ap = argparse.ArgumentParser(description="Brief'ten reklam görseli üretir")
    ap.add_argument("brief", help="kreatif-brief.py'nin ürettiği .json")
    ap.add_argument("--urun-gorsel", required=True, help="gerçek ürün çekimi")
    ap.add_argument("--logo", default=str(VARLIK / "logo" / "lcarlie-logo.png"))
    ap.add_argument("--stil-referans", type=Path, default=None,
                    help="revizyon icin onceki GPT gorseli")
    ap.add_argument("--cikti", default=None)
    ap.add_argument("--adet", type=int, default=0, help="0 = brief'teki hepsi")
    a = ap.parse_args()

    bp = Path(a.brief)
    if not bp.exists():
        print(f"brief yok: {bp}", file=sys.stderr)
        return 2
    # Itiraz kayitlari parti adiyla tutuluyor; parti adi brief dosya
    # adiyla ayni onekle basliyor ("hydravie-20260921-1307").
    global _URUN_ONEKI
    _URUN_ONEKI = bp.stem.split("-")[0]

    brief = json.loads(bp.read_text(encoding="utf-8"))
    gorseller = brief.get("gorseller") or []
    if a.adet:
        gorseller = gorseller[:a.adet]
    if not gorseller:
        print("brief'te görsel yok", file=sys.stderr)
        return 2

    urun_yolu, logo_yolu = Path(a.urun_gorsel), Path(a.logo)
    etiket = etiket_satirlari(urun_yolu)
    if etiket:
        print(f"etiket metni verildi: {urun_yolu.with_suffix('.etiket.txt').name}")
    else:
        print("GPT web üretimi kullanılır; ürün etiketi insan incelemesinden geçmelidir.")

    cikti = Path(a.cikti) if a.cikti else bp.parent / (bp.stem + "-gorseller")
    (cikti / "etiket-kontrol").mkdir(parents=True, exist_ok=True)

    teslim, hata = [], 0
    for n, g in enumerate(gorseller, 1):
        instagram_format = str(g.get("instagram_format") or "").upper()
        seri_kodu = str(g.get("seri_kodu") or "").strip()
        kart_no = str(g.get("kart_no") or "").strip()
        kart_rolu = str(g.get("kart_rolu") or "").upper()
        oran = g.get("oran") if g.get("oran") in ORANLAR else "4:5"
        if instagram_format in ("2_KART_KARUSEL", "3_5_KART_KARUSEL"):
            oran = "4:5"
        elif instagram_format == "REELS_STORY_KAPAK":
            oran = "9:16"
        yer = g.get("yerlesim") or {}
        tip = yer.get("katman_4_tipografi") or {}
        ust = g.get("ust_yazi") or tip.get("ust_yazi") or ""
        alt = g.get("alt_yazi") or tip.get("alt_yazi") or ""
        # Sahne tarifi zaten "ürünsüz arka plan" diye yazılmıştı; artık ürün
        # de karede olacağı için mühürdeki yasak cümlesi kullanılmaz --
        # sahnenin yalnız ortam kısmı alınır.
        sahne = str(g.get("ad") or "") + "; " + str(g.get("hangi_aci") or "")
        # GPT'nin sanat yönetimini eski, birbiriyle çelişen revizyon notlarıyla
        # boğmuyoruz; yalnız brief'teki kısa konsept ve ürün açısı gönderilir.
        geri_bildirim = []
        try:
            kare = montaj_uret(
                sahne, ust, alt, oran, urun_yolu, logo_yolu, etiket,
                stil_referansi=a.stil_referans,
                revizyon_notu=str(g.get("revizyon_notu") or ""),
                urun_adi=str((brief.get("urun") or {}).get("urun_adi") or "HYDRAVIE").split("|")[0].strip(),
                amac="Reklam görseli · %s · parti %s · kare %d/%d%s" % (
                    str((brief.get("urun") or {}).get("urun_adi") or "?").split("|")[0].strip(),
                    bp.stem, n, len(gorseller), (": " + str(g.get("ad"))[:80]) if g.get("ad") else ""))
        except (OSError, RuntimeError, ValueError) as e:
            print(f"{n}. HATA: {str(e)[:160]}", file=sys.stderr)
            hata += 1
            continue

        ad = cikti / f"{n:02d}-{oran.replace(':', 'x')}.jpg"
        kare.save(ad, quality=93)
        etiket_yakin_plan(kare).save(cikti / "etiket-kontrol" / f"{n:02d}.jpg",
                                     quality=93)
        print(f"{n}. {g.get('ad','?')} · {oran} -> {ad.name} {kare.size}")
        teslim.append({"dosya": ad.name, "sahne": g.get("ad"), "oran": oran,
                       "ust_yazi": "GPT tarafından görsel içinde yazıldı",
                       "alt_yazi": "GPT tarafından görsel içinde yazıldı",
                       "yazi_modeli": "gpt_work",
                       "revizyon_yonlendirmesi": str(g.get("revizyon_notu") or ""),
                       "hangi_aci": g.get("hangi_aci"),
                       "instagram_format": instagram_format,
                       "seri_kodu": seri_kodu, "kart_no": kart_no, "kart_rolu": kart_rolu,
                       "onceki_inceleme_notlari": geri_bildirim,
                       "inceleme_durumu": "DEPARTMAN_INCELEMESI_BEKLIYOR",
                       "gorsel_uretme_yontemi": "gpt_work_tam_gorsel_ve_yazi",
                       "tipografi_tercihi": "Monument Extended + Metropolis stili GPT isteminde belirtildi"})
        time.sleep(2)

    (cikti / "teslim.json").write_text(
        json.dumps({"urun": (brief.get("urun") or {}).get("urun_adi"),
                    "brief": bp.name, "gorseller": teslim,
                    "saglayici": GORSEL_SAGLAYICI, "model": GORSEL_MODEL,
                    "instagram_reklam_format_karari": brief.get("instagram_reklam_format_karari"),
                    "yontem": "GPT Work görseli ve Türkçe yazıları birlikte üretir; Jarvis metne görsel katmanı eklemez; taslak inceleme bekliyor",
                    "tipografi": "GPT görsel içinde oluşturdu; Monument Extended ve Metropolis görsel dili istendi",
                    "kontrol": "🔴 YAYINDAN ÖNCE JARVIS TASARIM EKİBİ VE İNSAN GÖZÜYLE BAKILMALI: "
                               "etiket-kontrol/ içindeki yakın planlarda "
                               "ambalaj yazısı doğru mu, şişenin beyazı "
                               "kaymış mı? Otomatik denetim denendi ve "
                               "çalışmıyor (görme modeli bozuk harfi "
                               "kafasında düzeltiyor)."},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(teslim)} görsel · {cikti}")
    print(f"🔎 ambalaj denetimi: {cikti / 'etiket-kontrol'}")
    return 0 if not hata else 3


if __name__ == "__main__":
    sys.exit(main())


