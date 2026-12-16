#!/usr/bin/env python3
"""GÖRSEL EKİP ONAYI — üretilen görselleri Jarvis'in kreatif ekibi onaylar.

09.12.2026 sahip: "bunlar için onay benim değil; Jarvis kreatif ve ajans
ekibindeki yetkili personellerin onaylaması gerekiyor."

Görsel onayları ekranındaki sıradaki görsel (gorsel_onay._adaylar) dört yetkili
göz tarafından AYRI AYRI incelenir (kreatif-inceleme.py'deki departmanlar:
Grafik Tasarım, Kreatif Direktör, Marka Stratejisti, Mevzuat); her biri görseli
Chrome köprüsündeki ChatGPT'de görür. Son kararı Kreatif Direktör kuralı verir
(kreatif-inceleme.direktor): bir RED varsa RED, DUZELT varsa DUZELT, yoksa GECER.

Karar core.gorsel_onay'a yazılır (BEGENDI / BEGENMEDI + departman gerekçeleri);
böylece ekibin ret nedenleri de jarvis/gorsel_tercih.py üzerinden yeni görsel
istemlerine "bunları tekrarlama" diye eklenir. Sahip artık sorulmaz; panel
ekibin kararlarını ve gerekçelerini gösterir.

🔴 Hiçbir departman inceleyemediyse (köprü kapalı) karar YAZILMAZ; görsel
   sırada kalır, sonraki tur yeniden denenir. Köprü kesintisini kopru-bekci
   zaten bildirir.

DÜZELTME DÖNGÜSÜ (09.12.2026 sahip: "düzeltilebildi mi?"): ekip DUZELT derse
görsel, departmanların kusur listesiyle ChatGPT'de yeniden yaptırılır (asıl
görsel referans olarak eklenir). Yeni hali kuyruğa girer ve ekip onu da
inceler; en çok EN_COK_TUR tur. Düzeltilmiş hali GECER alırsa ve asıl görsel
bir Instagram gönderisininse, gönderinin görseli yenisiyle değiştirilir
(eskisi gorsel_rapor.ekip_duzeltme.onceki'de kalır). RED düzeltilmez: kare
kullanılamaz demektir.

Elle: `gorsel-ekip-onay.py --ig DOSYA_ADI` belirli bir Instagram görselini
(başlangıç sınırından önce üretilmiş olsa da) ekibe inceletir.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "webconsole"))
os.environ.setdefault("JARVIS_MEMORY_TRANSPORT", "local-docker")

from PIL import Image  # noqa: E402

import gorsel_onay  # noqa: E402

_sp = importlib.util.spec_from_file_location("kreatif_inceleme", str(KOK / "scripts" / "kreatif-inceleme.py"))
ki = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(ki)

TARAYICI_DIR = KOK / "state" / "tarayici"
KREATIF_DIR = KOK / "state" / "kreatif-brief"
TUR_BASINA = int(os.environ.get("EKIP_ONAY_TUR_BASINA", "2"))
KARAR_VEREN = "Jarvis kreatif ekibi (Kreatif Direktör kararı)"
DUZELTME_DOSYA = KOK / "state" / "gorsel-duzeltme.json"
EN_COK_TUR = 2
CIKTI_KOK = Path("/opt/lcarlie/tarayici-cikti")
# Departmanın itirazı, sahibin eskiden seçtiği neden listesine eşlenir; böylece
# gorsel_tercih aynı istatistikten öğrenmeye devam eder.
NEDEN = {"MEVZUAT": "İddia / mevzuat riski", "MARKA": "Marka tarzına uymuyor",
         "KREATIF_DIREKTOR": "Marka tarzına uymuyor",
         "GRAFIK_TASARIM": "Kadraj ve kompozisyon kötü"}


def psql(sql: str, degisken: dict[str, str] | None = None) -> list[str]:
    arg = ["docker", "exec", "-i", "lcarlie-postgres", "psql", "-X", "-q", "-At",
           "-U", "n8n", "-d", "n8n", "-v", "ON_ERROR_STOP=1"]
    for k, v in (degisken or {}).items():
        arg += ["-v", "%s=%s" % (k, v)]
    p = subprocess.run(arg + ["-f", "-"], input=sql, capture_output=True, text=True,
                       timeout=60, check=False)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[:300])
    return [s for s in p.stdout.splitlines() if s.strip()]


def incele(aday: dict) -> dict | None:
    im = Image.open(aday["_yol"]).convert("RGB")
    aci = "%s (isteyen: %s)" % (aday.get("baslik") or "", aday.get("isteyen") or "Jarvis")
    gorusler = [ki.goz_incele(im, kod, ad, rubrik, "", "", aci, gpt_yazi=True)
                for kod, ad, rubrik in ki.GOZLER]
    if all(g["karar"] in ("SORAMADIM", "OKUNAMADI") for g in gorusler):
        return None
    karar, gerekce = ekip_karari(gorusler)
    return {"karar": karar, "gerekce": gerekce, "gorusler": gorusler}


def ekip_karari(gorusler: list[dict]) -> tuple[str, str]:
    """Kreatif Direktör kuralı (09.12.2026 sahip: "hiçbir şey onay çıkmıyor").

    Ölçülen: ilk 6 görselin 6'sı 4/4 DUZELT'ti; tek departmanın en küçük itirazı
    kareyi düşürüyordu. Artık: RED varsa RED · Mevzuat DUZELT derse DUZELT (veto) ·
    diğer departmanlardan en az İKİSİ kritik kusur bulursa DUZELT · yoksa GECER;
    tekil itirazlar ve notlar karara gerekçe olarak yazılır.
    """
    def ozet(g):
        return "%s: %s" % (g["uye"], "; ".join(g.get("kusurlar") or [g.get("gerekce", "")])[:200])
    red = [g for g in gorusler if g["karar"] == "RED"]
    if red:
        return "RED", " · ".join(ozet(g) for g in red)
    duzelt = [g for g in gorusler if g["karar"] == "DUZELT"]
    mevzuat = [g for g in duzelt if g["departman"] == "MEVZUAT"]
    if mevzuat or len(duzelt) >= 2:
        return "DUZELT", " · ".join(ozet(g) for g in duzelt)
    notlar = [n for g in gorusler for n in (g.get("notlar") or [])][:4]
    tekil = (" · tekil itiraz (engel değil): " + ozet(duzelt[0])) if duzelt else ""
    return "GECER", ("kritik kusur yok" + tekil
                     + ((" · notlar: " + "; ".join(notlar)) if notlar else ""))


def yaz(aday: dict, grup: list[str], sonuc: dict) -> None:
    begendi = sonuc["karar"] == "GECER"
    itiraz = [g for g in sonuc["gorusler"] if g["karar"] in ("RED", "DUZELT")]
    nedenler = [] if begendi else sorted({NEDEN[g["departman"]] for g in itiraz
                                           if g["departman"] in NEDEN})
    satirlar = ["%s: %s" % (g["uye"], g["karar"]) for g in sonuc["gorusler"]]
    yorum = ("Ekip kararı %s. %s. %s" % (sonuc["karar"], ", ".join(satirlar),
                                         sonuc["gerekce"]))[:1000]
    for i, anahtar in enumerate(grup):
        psql("""INSERT INTO core.gorsel_onay (kaynak, anahtar, baslik, karar, nedenler, yorum, karar_veren)
                VALUES (:'kaynak', :'anahtar', :'baslik', :'karar', :'nedenler'::text[], :'yorum', :'veren')
                ON CONFLICT (anahtar) DO NOTHING;""",
             {"kaynak": aday["kaynak"], "anahtar": anahtar, "baslik": (aday.get("baslik") or "")[:300],
              "karar": "BEGENDI" if begendi else "BEGENMEDI",
              "nedenler": "{%s}" % ",".join('"%s"' % n for n in (nedenler if i == 0 else [])),
              "yorum": yorum if i == 0 else "kopya: " + grup[0],
              "veren": KARAR_VEREN})


def _duzeltmeler() -> dict:
    try:
        return json.loads(DUZELTME_DOSYA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _duzeltme_kaydet(d: dict) -> None:
    gecici = DUZELTME_DOSYA.with_suffix(".yaziliyor")
    gecici.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(gecici, DUZELTME_DOSYA)


def _is_no(anahtar: str) -> str | None:
    import re
    m = re.match(r"tarayici/tarayici-(\d+)-dosyalar/", anahtar)
    return m.group(1) if m else None


def _asil_dosya(aday: dict) -> Path | None:
    """Referans olarak eklenecek dosya; tarayıcı kuyruğu yalnız izinli kökleri kabul eder."""
    if aday["kaynak"] == "ig":
        return Path(aday["_yol"])
    if aday["kaynak"] == "tarayici" and aday.get("is_no"):
        yol = CIKTI_KOK / ("is-%s" % aday["is_no"]) / Path(aday["_yol"]).name
        return yol if yol.is_file() else None
    return None          # kreatif partilerin kendi revizyon hattı var (kreatif-revizyon.py)


def _gercek_urun(ig_dosya: str) -> Path | None:
    """Instagram görselinin ürününün gerçek çekimi (urun-ham); bulunamazsa None.

    Ürün, dosya adından değil planın kendisinden okunur (eski dosya adları
    "femisia-for-women-kare-2025...jpg" gibi farklı düzende)."""
    if not ig_dosya:
        return None
    satir = psql("SELECT urun_slug FROM core.ig_gonderi_plani WHERE gorsel_dosya = :'f' LIMIT 1;",
                 {"f": ig_dosya})
    if not satir:
        return None
    slug = satir[0].strip()
    try:
        spec = importlib.util.spec_from_file_location("gorsel_kompozit", str(KOK / "scripts" / "gorsel-kompozit.py"))
        gk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gk)
        yol, _kaynak = gk.urun_kaynagi(slug)
        return Path(yol)
    except Exception:  # noqa: BLE001 - referans yoksa düzeltme yine gider
        return None


def duzelt(anahtar: str, aday: dict, sonuc: dict) -> str:
    from jarvis import tarayici
    kayit = _duzeltmeler()
    ust = kayit.get(_is_no(anahtar) or "", {})          # bu görsel zaten bir düzeltme mi?
    tur = int(ust.get("tur", 0)) + 1
    if tur > EN_COK_TUR:
        return "en çok %d düzeltme turu yapıldı; düzeltilemedi" % EN_COK_TUR
    asil = _asil_dosya(aday)
    if asil is None:
        return "referans dosyası yok; düzeltme kuyruğa konamadı"
    kusurlar = [k for g in sonuc["gorusler"] if g["karar"] in ("DUZELT", "RED")
                for k in (g.get("kusurlar") or [g.get("gerekce", "")])][:10]
    girdiler = [str(asil)]
    gercek = _gercek_urun(ust.get("ig_dosya") or (Path(aday["_yol"]).name if aday["kaynak"] == "ig" else ""))
    urun_notu = ""
    if gercek:
        girdiler.append(str(gercek))
        urun_notu = ("IMAGE 2 is the REAL product photo: the product in the ad must match IMAGE 2 "
                     "exactly (shape, cap, label, every printed letter). ")
    istem = ("IMAGE 1 is our current social media ad. " + urun_notu
             + "Recreate it as the corrected final version: "
             "keep the same composition, colours and brand style. Apply ALL of "
             "these fixes requested by our creative team (written in Turkish):\n- "
             + "\n- ".join(" ".join(str(k).split())[:240] for k in kusurlar)
             + "\nAll visible text must be correct Turkish with correct punctuation, a positive and "
               "inviting tone (no negative or 'stop doing' imperative), and large enough to read on a "
               "phone. Do not add claims, prices, badges or extra text.")
    kok = ust.get("kok") or anahtar
    ig_dosya = ust.get("ig_dosya") or (Path(aday["_yol"]).name if aday["kaynak"] == "ig" else None)
    is_ = tarayici.enqueue_browser_task(
        istem, tarayici.gorsel_hedefi(), input_files=girdiler, requested_by="kreatif-ekip-duzeltme",
        idempotency_key="ekip-duzelt:%s:t%d" % (hashlib.sha256(kok.encode()).hexdigest()[:20], tur),
        amac=("Ekip düzeltmesi tur %d: %s" % (tur, re.sub(r"^(Ekip düzeltmesi tur \d+: )+", "",
                                                         aday.get("baslik") or kok)))[:300])
    kayit[str(is_["is_id"])] = {"kok": kok, "tur": tur, "ig_dosya": ig_dosya, "onceki": anahtar}
    _duzeltme_kaydet(kayit)
    return "düzeltme kuyruğa girdi: iş #%s (tur %d)" % (is_["is_id"], tur)


def uygula(anahtar: str, aday: dict) -> str | None:
    """Onaylanan düzeltmeyi Instagram gönderisine bağlar."""
    ust = _duzeltmeler().get(_is_no(anahtar) or "")
    if not ust or not ust.get("ig_dosya"):
        return None
    eski = ust["ig_dosya"]
    yeni = "%s-ekip-r%d.jpg" % (Path(eski).stem, ust["tur"])
    Image.open(aday["_yol"]).convert("RGB").save(gorsel_onay.IG_DIR / yeni, "JPEG", quality=93)
    satir = psql("""UPDATE core.ig_gonderi_plani
           SET gorsel_rapor = coalesce(gorsel_rapor, '{}'::jsonb) || jsonb_build_object('ekip_duzeltme',
                 jsonb_build_object('onceki', gorsel_dosya, 'tur', :'tur'::int, 'is', :'is_no'::int,
                                    'zaman', now())),
               gorsel_dosya = :'yeni'
         WHERE gorsel_dosya = :'eski' RETURNING plan_id;""",
                 {"tur": str(ust["tur"]), "is_no": _is_no(anahtar), "yeni": yeni, "eski": eski})
    # Yayın hattı (ig-yayinla.py) görselin ekip onayını dosya anahtarından okur.
    psql("""INSERT INTO core.gorsel_onay (kaynak, anahtar, baslik, karar, nedenler, yorum, karar_veren)
            VALUES ('ig', :'anahtar', :'baslik', 'BEGENDI', '{}', :'yorum', :'veren')
            ON CONFLICT (anahtar) DO NOTHING;""",
         {"anahtar": "gonderi-gorsel/" + yeni, "baslik": (aday.get("baslik") or "")[:300],
          "yorum": "ekip düzeltmesi onaylandı (tur %d): %s" % (ust["tur"], anahtar), "veren": KARAR_VEREN})
    return "Instagram gönderisi %s görseli değişti: %s → %s" % (",".join(satir) or "-", eski, yeni)


def isle(grup: list[str], aday: dict) -> None:
    sonuc = incele(aday)
    if sonuc is None:
        print("  %s: ekip inceleyemedi (köprü?) — sırada kalıyor" % grup[0])
        return
    yaz(aday, grup, sonuc)
    print("  %s → %s · %s" % (grup[0], sonuc["karar"],
                             json.dumps([(g["uye"], g["karar"]) for g in sonuc["gorusler"]],
                                        ensure_ascii=False)))
    if sonuc["karar"] == "DUZELT":
        print("    " + duzelt(grup[0], aday, sonuc))
    elif sonuc["karar"] == "GECER":
        sonuc_ig = uygula(grup[0], aday)
        if sonuc_ig:
            print("    " + sonuc_ig)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ig", help="belirli bir Instagram görselini (dosya adı) ekibe inceletir")
    a = ap.parse_args()
    if a.ig:
        yol = gorsel_onay.IG_DIR / Path(a.ig).name
        urun = yol.stem[len("jarvis-gpt-web-"):].rsplit("-", 1)[0]
        aday = {"kaynak": "ig", "_yol": yol, "isteyen": "Instagram planı",
                "baslik": "Instagram gönderisi · %s" % urun.replace("-", " ").upper()}
        isle(["gonderi-gorsel/%s" % yol.name], aday)
        return 0
    adaylar = gorsel_onay._adaylar(TARAYICI_DIR, KREATIF_DIR)
    verilen = set(psql("SELECT anahtar FROM core.gorsel_onay;"))
    sira = [g for g in gorsel_onay._gruplar(adaylar) if not verilen.intersection(g)]
    # 09.12.2026 sahip: "Instagram için olanların yayına geçebilmesi lazım."
    # Metni yayına hazır (TEMIZ + itiraz yanıtlı + ONAYLANDI/GECER) ama görseli
    # ekipten geçmemiş gönderiler, başlangıç sınırından önce üretilmiş olsalar da
    # öne alınır (önce sahibin eskiden onayladıkları). Yayın: ig-yayinla.py.
    ig = [json.loads(r) for r in psql("""SELECT row_to_json(t) FROM (
        SELECT plan_id, urun_slug, gorsel_dosya FROM core.ig_gonderi_plani
         WHERE denetim = 'TEMIZ' AND gorsel_dosya IS NOT NULL
           AND coalesce(btrim(itiraza_yanit), '') <> ''
           AND (durum = 'ONAYLANDI' OR (durum = 'ONERI' AND uzman_karari = 'GECER'))
           AND NOT EXISTS (SELECT 1 FROM core.gorsel_onay o
                            WHERE o.anahtar = 'gonderi-gorsel/' || gorsel_dosya)
         ORDER BY (durum = 'ONAYLANDI') DESC, plan_id) t;""")]
    ig = [r for r in ig if (gorsel_onay.IG_DIR / r["gorsel_dosya"]).is_file()]
    print("sırada %d görsel + yayın bekleyen %d Instagram gönderisi" % (len(sira), len(ig)))
    is_hakki = TUR_BASINA
    for r in ig[:is_hakki]:
        isle(["gonderi-gorsel/" + r["gorsel_dosya"]],
             {"kaynak": "ig", "_yol": gorsel_onay.IG_DIR / r["gorsel_dosya"], "isteyen": "Instagram planı",
              "baslik": "Instagram gönderisi #%s · %s" % (r["plan_id"], r["urun_slug"].upper())})
        is_hakki -= 1
    for grup in sira[:max(0, is_hakki)]:
        isle(grup, adaylar[grup[0]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
