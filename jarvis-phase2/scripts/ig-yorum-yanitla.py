#!/usr/bin/env python3
"""Instagram gönderi yorumlarına otomatik cevap (09.12.2026 sahip: "hepsini yap").

DM sistemiyle (ig-dm-yanitla.py) aynı mantık: cevabı sunucu Chrome'undaki Claude düşünerek
yazar (API yok), kapılardan geçen cevap yoruma yanıt olarak gider; emin olunmayan sahibe
devredilir (sahibe_bildir). Yorum herkese açık olduğu için cevap daha kısa ve temkinlidir.

  - Gönderiler: son GONDERI_GUN gün (hesap her gün paylaşmıyor; yorum eski gönderiye de gelir).
  - Yorumlar: son 48 saat, ilk kurulumda başlangıç = şimdi-24 saat (geçmişe dalmaz).
  - Bizim hesabın yanıt verdiği yorum ve kendi yorumlarımız atlanır.
  - IG_YORUM_OTOMATIK=1 değilse kuru koşu: deftere yazar, göndermez.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BURASI = Path(__file__).resolve().parent
sys.path.insert(0, str(BURASI))

_spec = importlib.util.spec_from_file_location("ig_dm", BURASI / "ig-dm-yanitla.py")
dm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dm)  # ayarlar, graph, coz, kapilar, ClaudeSekmesi; main çalışmaz

import sahibe_bildir  # noqa: E402

DURUM = dm.DURUM.parent / "ig-yorum"
ISLENEN = DURUM / "islenen.json"
DEFTER = DURUM / "defter.jsonl"
TABAN = DURUM / "baslangic.txt"

GONDERI_GUN = int(os.environ.get("IG_YORUM_GONDERI_GUN", "30"))
YORUM_PENCERE = timedelta(hours=48)
TUR_TAVANI = int(os.environ.get("IG_YORUM_TUR_TAVANI", "10"))
METIN_TAVANI = 300

SISTEM = """Sen L'CARLIÉ'nin Instagram hesabında gönderi yorumlarını cevaplayan temsilcisin. L'CARLIÉ Türk dermokozmetik markası, site lcarlie.shop
Yorum HERKESE AÇIK. Yorumu ve gönderiyi oku, kişinin ne demek istediğini düşün, ona özel kısa bir cevap yaz; hazır kalıp kopyalama.

ÜSLUP: Türkçe, "siz" dili, sıcak, 1 emoji yeterli. EN FAZLA 2 kısa cümle ve 250 karakter. Emir kipi yok ("yazın" yerine "rica ederiz"). Olumsuz ya da savunmacı dil yok ("maalesef", "değil", "yok" gibi). Soruyla bitirme. Kişiyi @ ile etiketleme. Link yazma.

YASAK: fiyat ya da tutar, indirim kodu, sağlık iddiası, hastalık adı, "en iyi" gibi üstünlük iddiası, tedavi/iyileştirme vaadi, içerik listesi. Bilmediğin olguyu uydurma.

KARAR:
- Övgü, beğeni, "çok güzel", ürünü merak eden genel yorum: CEVAP (teşekkür ya da kısa sıcak karşılık).
- Fiyat, sipariş, kargo, nereden alınır, ürün önerisi, "DM'e bakar mısınız" gibi kişisel konu: CEVAP ile nazikçe DM'e davet et ("detayları DM'den paylaşalım", "DM'inize dönüş yapıyoruz" gibi); bilgi verme.
- Şikâyet, olumsuz deneyim, yan etki, sağlık sorunu, hamilelik/bebek sağlığı, hukuki/basın, bayi/toptan: DEVRET (cevap yazma).
- Yalnız emoji, yalnız arkadaş etiketleme, spam, reklam, anlamsız yorum, başka hesabın tanıtımı: SESSIZ.
- Emin değilsen: DEVRET.

ÖZEL DM ("dm" alanı): Yorumda DM'e davet ettiysen (fiyat, sipariş, nereden alınır, ürün önerisi, iş birliği), kişiye ayrıca özel bir DM yaz; yorumda bilgi verme ama DM'de ver. DM kuralları: "siz" dili, en fazla 3 cümle ve 350 karakter, sıcak, emir kipi yok, olumsuz dil yok, soruyla bitirme; fiyat rakamı yazma, ilgili ürün sayfası linkiyle bitir: https://www.lcarlie.shop/product-page/<slug> (ürün belli değilse https://www.lcarlie.shop). Kod verme. İş birliği teklifinde yalnız teşekkür et ve detayları DM'den konuşabileceğimizi söyle. Kişi zaten "DM'e bakar mısınız" diyorsa dm alanını boş bırak (konuşma zaten açık). Diğer durumlarda dm boş.
ÜRÜNLER (AD (slug)): {urunler}

ÇIKTI: Yalnız şu JSON:
{{"karar": "CEVAP" | "DEVRET" | "SESSIZ", "metin": "yorum yanıtı (yalnız CEVAP'ta)", "dm": "özel DM metni ya da boş", "gerekce": "tek kısa cümle"}}"""


def defter(kayit: dict) -> None:
    kayit["an"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with DEFTER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


def istem(kullanici: str, yorum: str, aciklama: str, onceki: list[str]) -> list[dict]:
    govde = ("GÖNDERİ AÇIKLAMASI (kısaltılmış): %s\n\n%sYORUM (@%s): %s\n\nBu yoruma karar ver."
             % ((aciklama or "-")[:600].replace("\n", " "),
                ("AYNI KİŞİNİN ÖNCEKİ YORUMLARI: %s\n\n" % " | ".join(onceki)) if onceki else "",
                kullanici, yorum[:500]))
    return [{"role": "system", "content": SISTEM.format(urunler=dm.urun_listesi())}, {"role": "user", "content": govde}]


def ozel_dm(y: dict, karar: dict, kayit: dict, jeton: str, simdi: datetime) -> None:
    """Yorum sahibine yoruma bağlı TEK özel DM (Meta: yorumdan sonraki 7 gün, yorum başına bir kez).
    Kişi yazarsa konuşma DM sistemine (ig-dm-yanitla) geçer."""
    metin = str(karar.get("dm") or "").strip()
    if not metin or simdi - dm.zaman(y["timestamp"]) > timedelta(days=7):
        return
    sebep = dm.kapilar(metin)
    if sebep:
        defter(dict(kayit, olay="OZEL_DM_KAPI", sebep=sebep, taslak=metin))
        return
    try:
        dm.graph("me/messages", jeton, govde={"recipient": {"comment_id": y["id"]},
                                               "message": {"text": metin}})
        defter(dict(kayit, olay="OZEL_DM", metin=metin))
    except RuntimeError as h:
        defter(dict(kayit, olay="OZEL_DM_HATA", hata=str(h)[:160]))


def main() -> int:
    kuru = "--kuru" in sys.argv or os.environ.get("IG_YORUM_OTOMATIK", "0") != "1"
    DURUM.mkdir(parents=True, exist_ok=True)
    env = dm.ayarlar()
    jeton, ig = env["FB_PAGE_TOKEN"], env["IG_USER_ID"]
    biz = (dm.graph(ig, jeton, {"fields": "username"}).get("username") or "lcarlie_tr").lower()
    simdi = datetime.now(timezone.utc)
    if not TABAN.exists():
        TABAN.write_text((simdi - timedelta(hours=24)).isoformat())
    taban = max(datetime.fromisoformat(TABAN.read_text().strip()), simdi - YORUM_PENCERE)
    islenen: dict[str, str] = json.loads(ISLENEN.read_text()) if ISLENEN.exists() else {}

    gonderiler = dm.graph(ig + "/media", jeton, {
        "fields": "id,caption,timestamp,comments_count", "limit": 40}).get("data", [])
    adaylar = []
    for g in gonderiler:
        if dm.zaman(g["timestamp"]) < simdi - timedelta(days=GONDERI_GUN) or not g.get("comments_count"):
            continue
        yorumlar = dm.graph(g["id"] + "/comments", jeton, {
            "fields": "id,text,username,timestamp,replies{username,text}", "limit": 50}).get("data", [])
        for y in yorumlar:
            if (y.get("username") or "").lower() == biz or y["id"] in islenen:
                continue
            if dm.zaman(y["timestamp"]) < taban:
                continue
            if any((r.get("username") or "").lower() == biz for r in (y.get("replies") or {}).get("data", [])):
                continue
            onceki = [x.get("text", "")[:120] for x in yorumlar
                      if x.get("username") == y.get("username") and x["id"] != y["id"]][:3]
            adaylar.append((dm.zaman(y["timestamp"]), y, g, onceki))
    adaylar.sort(key=lambda a: a[0])

    sekme = dm.ClaudeSekmesi()
    try:
        for _, y, g, onceki in adaylar[:TUR_TAVANI]:
            kullanici = y.get("username") or "?"
            kayit = {"kullanici": kullanici, "yorum_id": y["id"], "gonderi": g["id"], "kuru": kuru,
                     "yorum": (y.get("text") or "")[:200]}
            mesajlar = istem(kullanici, y.get("text") or "", g.get("caption") or "", onceki)
            try:
                kayit["saglayici"] = "claude_sekme"
                karar = dm.coz(sekme.uret(mesajlar))
            except Exception as h:  # noqa: BLE001 - sekme olmazsa işçi kuyruğu
                defter({"olay": "SEKME_HATA", "kullanici": kullanici, "hata": str(h)[:160]})
                sekme.sayfa = None
                try:
                    cevap = dm.providers.generate(mesajlar, max_tokens=500, kademe="muhakeme")
                    kayit["saglayici"] = cevap.get("provider")
                    karar = dm.coz(cevap.get("text") or "")
                except Exception as h2:  # noqa: BLE001
                    defter(dict(kayit, olay="MODEL_YOK", hata=str(h2)[:160]))
                    continue   # işlenmiş sayılmaz, sonraki tur dener

            if karar["karar"] == "KOD":   # yorumda kod verilmez
                karar = {"karar": "DEVRET", "gerekce": "yorumda kod istendi"}
            if karar["karar"] == "CEVAP":
                sebep = dm.kapilar(karar["metin"])
                if not sebep and len(karar["metin"]) > METIN_TAVANI:
                    sebep = "yorum yanıtı çok uzun (%d)" % len(karar["metin"])
                if sebep:
                    karar = {"karar": "DEVRET", "gerekce": "kapı: " + sebep, "taslak": karar["metin"]}

            kayit.update(karar=karar["karar"], gerekce=karar.get("gerekce", "")[:200])
            if karar["karar"] == "CEVAP":
                kayit["metin"] = karar["metin"]
                kayit["dm"] = karar.get("dm") or None
                if kuru:
                    defter(dict(kayit, olay="KURU"))
                else:
                    try:
                        dm.graph(y["id"] + "/replies", jeton, govde={"message": karar["metin"]})
                        defter(dict(kayit, olay="GONDERILDI"))
                    except RuntimeError as h:
                        defter(dict(kayit, olay="GONDERIM_HATA", hata=str(h)))
                        continue
                    ozel_dm(y, karar, kayit, jeton, simdi)
            elif karar["karar"] == "DEVRET":
                if karar.get("taslak"):
                    kayit["taslak"] = karar["taslak"]
                defter(dict(kayit, olay="DEVRET"))
                if not kuru:
                    try:
                        sahibe_bildir.bildir("Instagram yorumu: @%s size devredildi" % kullanici,
                                             "%s — Yorum: %s" % (karar.get("gerekce", ""),
                                                                 (y.get("text") or "")[:200]))
                    except Exception as h:  # noqa: BLE001
                        defter({"olay": "BILDIRIM_HATA", "hata": str(h)[:160]})
            else:
                defter(dict(kayit, olay="SESSIZ"))

            if not kuru:
                islenen[y["id"]] = simdi.isoformat(timespec="seconds")
    finally:
        sekme.kapat()

    sinir = (simdi - timedelta(days=7)).isoformat()
    ISLENEN.write_text(json.dumps({k: v for k, v in islenen.items() if v >= sinir}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
