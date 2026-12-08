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
"""
from __future__ import annotations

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
    karar, gerekce = ki.direktor({}, gorusler)
    return {"karar": karar, "gerekce": gerekce, "gorusler": gorusler}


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


def main() -> int:
    adaylar = gorsel_onay._adaylar(TARAYICI_DIR, KREATIF_DIR)
    verilen = set(psql("SELECT anahtar FROM core.gorsel_onay;"))
    sira = [g for g in gorsel_onay._gruplar(adaylar) if not verilen.intersection(g)]
    print("sırada %d görsel" % len(sira))
    for grup in sira[:TUR_BASINA]:
        aday = adaylar[grup[0]]
        sonuc = incele(aday)
        if sonuc is None:
            print("  %s: ekip inceleyemedi (köprü?) — sırada kalıyor" % grup[0])
            continue
        yaz(aday, grup, sonuc)
        print("  %s → %s · %s" % (grup[0], sonuc["karar"],
                                 json.dumps([(g["uye"], g["karar"]) for g in sonuc["gorusler"]],
                                            ensure_ascii=False)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
