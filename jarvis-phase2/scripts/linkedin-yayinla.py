#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ONAYLANMIŞ LinkedIn postlarını resmî LinkedIn API'siyle yayınlar.

Her 10 dakikada bir (lcarlie-linkedin-yayinla.timer):
  1) ONAY_BEKLIYOR postların önerisine bakar (core.ai_action_proposal,
     görev kimliğiyle): onaylandıysa ONAYLANDI, reddedildi/süresi dolduysa
     REDDEDILDI, görev düştüyse HATA.
  2) Token yoksa "TOKEN_YOK" yazar ve TEMİZ çıkar; postlar ONAYLANDI'da bekler.
  3) Token bitimine 7 gün kala sahibe TEK uyarı (push + onay kuyruğu ->
     WhatsApp). Hesap başına ayrı token: SAHSI (LINKEDIN_ACCESS_TOKEN,
     yazar urn:li:person) ve SIRKET (LINKEDIN_ORG_ACCESS_TOKEN, yazar
     LINKEDIN_ORG_URN = urn:li:organization:<id>).
  4) Saati gelmiş (SABAH 08:30 / OGLEN 12:30 / AKSAM 18:30) en eski ONAYLANDI postu
     yayınlar: POST https://api.linkedin.com/rest/posts.

🔴 TEKRAR YAYIN YOK. linkedin_urn dolu satır seçilmez (şemada da tekil).
   Yayından ÖNCE yayin_deneme_at yazılır; çökme olursa o post bir daha
   otomatik gönderilmez, HATA'ya alınır ve sahip profilden bakar. İki kez
   yayınlanmasından iyidir (wa-onay.py ile aynı ilke).
🔴 Koşu başına hesap başına en çok 1 post; aynı hesapta iki yayın arası en az 3 saat.
🔴 Yalnız resmî API. Çerez, kazıma, bağlantı isteği, mesaj YOK.
🔴 Token ve istemci sırrı hiçbir koşulda yazdırılmaz.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

KOK = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "webconsole"))

from jarvis import linkedin_ustasi as lu  # noqa: E402

API = "https://api.linkedin.com"
DURUM = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "linkedin-yayin.json"
KAP = "lcarlie-postgres"
ARALIK_SAAT = 3            # iki yayın arası en az
BAYAT_SAAT = 36            # slot saatinden bu kadar sonra onaylanan yayınlanmaz
EN_FAZLA_DENEME = 3
UYARI_GUN = 7
ONAYLI = ("APPROVED", "EXECUTING", "EXECUTED")
RED = ("REJECTED", "CANCELLED")
KESIN_RED = (400, 401, 403, 404, 410, 422, 426, 429)   # LinkedIn kaydetmedi
# Hesap başına token. SIRKET: Community Management API (w_organization_social),
# yazar urn:li:organization:<id>; şahsi tokenla şirket sayfasına yazılamaz.
TOKEN_AD = {"SAHSI": "LINKEDIN_ACCESS_TOKEN", "SIRKET": "LINKEDIN_ORG_ACCESS_TOKEN"}
BITIS_AD = {"SAHSI": "LINKEDIN_TOKEN_BITIS", "SIRKET": "LINKEDIN_ORG_TOKEN_BITIS"}


def psql(sql: str, degiskenler: dict | None = None) -> list[dict]:
    komut = ["docker", "exec", "-i", KAP, "psql", "-X", "-q", "-At", "-U", "n8n", "-d", "n8n"]
    for ad, deger in (degiskenler or {}).items():
        komut += ["-v", "%s=%s" % (ad, "" if deger is None else str(deger))]
    komut += ["-f", "-"]
    p = subprocess.run(komut, input="\\set ON_ERROR_STOP on\n" + sql + "\n",
                       capture_output=True, text=True, timeout=120, check=False)
    if p.returncode:
        raise SystemExit("psql: " + (p.stderr or p.stdout)[:400])
    return [json.loads(s) for s in p.stdout.splitlines() if s.strip()]


def api_surumu(bugun: dt.date | None = None) -> str:
    """LinkedIn-Version: YYYYMM. Sürümler ~1 yıl desteklenir; yeni ay sürümü
    ayın ortasında çıkabildiği için varsayılan iki ay öncesidir."""
    elle = os.environ.get("LINKEDIN_API_VERSION", "").strip()
    if elle:
        return elle
    b = bugun or dt.date.today()
    ay = b.year * 12 + b.month - 1 - 2
    return "%04d%02d" % (ay // 12, ay % 12 + 1)


# ------------------------------------------------------------------- durum
def durum_oku() -> dict:
    try:
        return json.loads(DURUM.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def durum_yaz(durum: dict) -> None:
    DURUM.parent.mkdir(parents=True, exist_ok=True)
    fd, gecici = tempfile.mkstemp(prefix=".linkedin-", dir=DURUM.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(durum, f, ensure_ascii=False)
        os.chmod(gecici, 0o600)
        os.replace(gecici, DURUM)
    finally:
        if os.path.exists(gecici):
            os.unlink(gecici)


# -------------------------------------------------------------- 1) onaylar
def onaylari_esle(kuru: bool = False) -> list[str]:
    satirlar = psql("""SELECT row_to_json(t) FROM (
      SELECT g.gonderi_id, g.oneri_id, p.action_id, p.state, p.decided_at::text AS decided_at,
             p.decision_reason, (p.expires_at < now()) AS suresi_doldu,
             tk.state AS gorev_durumu, tk.last_error
        FROM core.linkedin_gonderi g
        LEFT JOIN core.ai_action_proposal p ON p.task_id = g.gorev_id
        LEFT JOIN core.ai_task tk ON tk.task_id = g.gorev_id
       WHERE g.durum = 'ONAY_BEKLIYOR'
       ORDER BY g.gonderi_id) t;""")
    olaylar = []
    for s in satirlar:
        gid = s["gonderi_id"]
        yeni, hata = None, None
        if s.get("action_id") and s["state"] in ONAYLI:
            yeni = "ONAYLANDI"
        elif s.get("action_id") and s["state"] in RED:
            yeni, hata = "REDDEDILDI", "Reddedildi: %s" % (s.get("decision_reason") or s["state"])
        elif s.get("action_id") and s["state"] == "PROPOSED" and s.get("suresi_doldu"):
            yeni, hata = "REDDEDILDI", "Onay süresi doldu (karar verilmedi)"
        elif not s.get("action_id") and s.get("gorev_durumu") == "FAILED_FINAL":
            yeni, hata = "HATA", "Öneri yazılamadı: %s" % (s.get("last_error") or "")[:300]
        if s.get("action_id") and not s.get("oneri_id") and not kuru:
            psql("UPDATE core.linkedin_gonderi SET oneri_id = :'a'::bigint, guncelleme_at = now()"
                 " WHERE gonderi_id = :'id'::bigint;", {"a": s["action_id"], "id": gid})
        if not yeni:
            continue
        olaylar.append("gonderi_id=%s %s" % (gid, yeni))
        if kuru:
            continue
        psql("""UPDATE core.linkedin_gonderi
                   SET durum = :'d', hata = NULLIF(:'h', ''),
                       onay_at = CASE WHEN :'d' = 'ONAYLANDI'
                                      THEN COALESCE(NULLIF(:'z', '')::timestamptz, now()) END,
                       guncelleme_at = now()
                 WHERE gonderi_id = :'id'::bigint AND durum = 'ONAY_BEKLIYOR';""",
             {"d": yeni, "h": hata or "", "z": s.get("decided_at") or "", "id": gid})
    return olaylar


# ------------------------------------------------------------- 3) token uyarısı
def token_bitis(hesap: str = "SAHSI") -> dt.date | None:
    deger = os.environ.get(BITIS_AD[hesap], "").strip()
    try:
        return dt.date.fromisoformat(deger[:10]) if deger else None
    except ValueError:
        return None


def token_uyarisi(bitis: dt.date | None, bugun: dt.date, durum: dict, gonder=None,
                  hesap: str = "SAHSI") -> str | None:
    """Bitime <= 7 gün kala, o hesap ve o bitiş tarihi için TEK uyarı."""
    anahtar = "uyari_bitis" if hesap == "SAHSI" else "uyari_bitis_" + hesap.lower()
    if not bitis or (bitis - bugun).days > UYARI_GUN:
        return None
    if durum.get(anahtar) == bitis.isoformat():
        return None
    kalan = (bitis - bugun).days
    ek = " --hesap SIRKET" if hesap == "SIRKET" else ""
    metin = ("LinkedIn erişim izni (%s) %s tarihinde bitiyor (%d gün). Yenilemek için sunucuda: "
             "venv/bin/python scripts/linkedin-oauth.py url%s  -> tarayıcıda izin ver -> "
             "scripts/linkedin-oauth.py kod <KOD>%s. Yenilenmezse postlar ONAYLANDI'da bekler."
             % (lu.HESAP_ADI[hesap], bitis.strftime("%d.%m.%Y"), kalan, ek, ek))
    (gonder or _uyari_gonder)(metin, bitis, hesap)
    durum[anahtar] = bitis.isoformat()
    return metin


def _uyari_gonder(metin: str, bitis: dt.date, hesap: str = "SAHSI") -> None:
    try:
        from jarvis import haberci
        print("token uyarısı push: %s" % haberci.push_gonder("LinkedIn izni bitiyor", metin, "linkedin-token"))
    except Exception as hata:  # noqa: BLE001 - push yoksa onay kuyruğu yine gider
        print("token uyarısı push gönderilemedi: %s" % str(hata)[:120])
    # Onay kuyruğu -> wa-onay.py -> sahibin WhatsApp'ı.
    try:
        slug = "linkedin-token-%s-%s" % (hesap.lower(), bitis.isoformat())
        yol = DURUM.parent / "agency" / "pending" / ("%s.json" % slug)
        yol.parent.mkdir(parents=True, exist_ok=True)
        yol.write_text(json.dumps({
            "product": "LinkedIn (Özer Yıldız)", "concept_name": "LinkedIn izni bitiyor",
            "kaynak": "linkedin-yayinla",
            "payload": {"subject_ref": "linkedin-token:%s:%s" % (hesap.lower(), bitis.isoformat()),
                        "reason": "LinkedIn izni bitiyor\n" + metin}},
            ensure_ascii=False, indent=1), encoding="utf-8")
        os.environ.setdefault("JARVIS_MEMORY_TRANSPORT", "local-docker")
        from jarvis.operator import OperatorSession
        OperatorSession(host=None).create_task("HUMAN_REVIEW_REQUEST", slug)
        print("token uyarısı onay kuyruğuna yazıldı (WhatsApp'a wa-onay gönderir)")
    except Exception as hata:  # noqa: BLE001
        print("token uyarısı kuyruğa yazılamadı: %s" % str(hata)[:120])


# ------------------------------------------------------------------ 4) yayın
def slot_zamani(gun: str, slot: str) -> dt.datetime:
    s, d = lu.SLOT_SAATI[slot]
    return dt.datetime.combine(dt.date.fromisoformat(gun), dt.time(s, d))


def belirsizleri_kapat(kuru: bool) -> list[str]:
    """Önceki koşu yayın sırasında öldüyse: post gitmiş olabilir, tekrar denenmez."""
    satir = psql("""SELECT row_to_json(t) FROM (SELECT gonderi_id FROM core.linkedin_gonderi
       WHERE durum = 'ONAYLANDI' AND linkedin_urn IS NULL AND yayin_deneme_at IS NOT NULL) t;""")
    if satir and not kuru:
        psql("""UPDATE core.linkedin_gonderi SET durum = 'HATA', guncelleme_at = now(),
                  hata = 'Yayın sırasında kesildi; LinkedIn profilinden kontrol edin. Yayınlanmadıysa'
                         || ' yayin_deneme_at temizlenip durum ONAYLANDI yapılabilir.'
                WHERE durum = 'ONAYLANDI' AND linkedin_urn IS NULL AND yayin_deneme_at IS NOT NULL;""")
    return ["gonderi_id=%s belirsiz -> HATA" % s["gonderi_id"] for s in satir]


def yayin_adayi(simdi: dt.datetime, hesap: str = "SAHSI") -> tuple[dict | None, list[str]]:
    """(yayınlanacak post, bayatlayanlar). Sıra: en eski slot önce. Hesap başına."""
    son = psql("""SELECT row_to_json(t) FROM (SELECT max(yayin_at)::text AS son
                  FROM core.linkedin_gonderi WHERE durum = 'YAYINLANDI' AND hesap = :'h') t;""",
               {"h": hesap})
    son_yayin = (son[0] or {}).get("son") if son else None
    adaylar = psql("""SELECT row_to_json(t) FROM (
      SELECT gonderi_id, gun::text, slot, hesap, metin, denetim, konu, gorsel_dosya
        FROM core.linkedin_gonderi
       WHERE durum = 'ONAYLANDI' AND linkedin_urn IS NULL AND yayin_deneme_at IS NULL
         AND hesap = :'h'
         -- 10.12.2026 sahip: "logo içeren görsel ürettirip paylaş". Görsel hazır
         -- olana (ya da linkedin-gorsel-uret.py vazgeçene) kadar post bekler.
         AND (gorsel_dosya IS NOT NULL OR coalesce(gorsel_rapor->>'vazgec', '') <> '')
       ORDER BY gun, CASE slot WHEN 'SABAH' THEN 0 WHEN 'OGLEN' THEN 1 ELSE 2 END) t;""",
                   {"h": hesap})
    bayat, secilen = [], None
    for a in adaylar:
        z = slot_zamani(a["gun"], a["slot"])
        if simdi > z + dt.timedelta(hours=BAYAT_SAAT):
            bayat.append(a["gonderi_id"])
        elif simdi >= z and secilen is None:
            secilen = a
    if secilen and son_yayin:
        son_dt = dt.datetime.fromisoformat(son_yayin).astimezone().replace(tzinfo=None)
        if simdi - son_dt < dt.timedelta(hours=ARALIK_SAAT):
            secilen = None
    return secilen, bayat


def _istek(yontem: str, yol: str, token: str, govde: dict | None = None, surum: str = "") -> tuple:
    basliklar = {"Authorization": "Bearer " + token, "X-Restli-Protocol-Version": "2.0.0"}
    if surum:
        basliklar["LinkedIn-Version"] = surum
    veri = None
    if govde is not None:
        veri = json.dumps(govde, ensure_ascii=False).encode("utf-8")
        basliklar["Content-Type"] = "application/json"
    istek = urllib.request.Request(API + yol, data=veri, headers=basliklar, method=yontem)
    try:
        with urllib.request.urlopen(istek, timeout=30) as c:
            return c.status, dict(c.headers), c.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as h:
        return h.code, dict(h.headers or {}), h.read().decode("utf-8", "replace")


def kisi_urn(token: str) -> str:
    urn = os.environ.get("LINKEDIN_PERSON_URN", "").strip()
    if urn:
        return urn
    kod, _, govde = _istek("GET", "/v2/userinfo", token)
    if kod != 200:
        raise RuntimeError("userinfo HTTP %s" % kod)
    sub = json.loads(govde).get("sub")
    if not sub:
        raise RuntimeError("userinfo 'sub' yok")
    return "urn:li:person:%s" % sub


def yazar_urn(hesap: str, token: str) -> str:
    if hesap == "SIRKET":
        urn = os.environ.get("LINKEDIN_ORG_URN", "").strip()
        if not urn.startswith("urn:li:organization:"):
            raise RuntimeError("LINKEDIN_ORG_URN yok ya da urn:li:organization:<id> biçiminde değil")
        return urn
    return kisi_urn(token)


def post_govdesi(yazar: str, metin: str, gorsel_urn: str = "", alt_metin: str = "",
                 etiket: str = "") -> dict:
    govde = {"author": yazar, "commentary": lu.etiketli_little_text(metin, etiket), "visibility": "PUBLIC",
             "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                              "thirdPartyDistributionChannels": []},
             "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
    if gorsel_urn:
        govde["content"] = {"media": {"id": gorsel_urn, "altText": (alt_metin or "L'CARLIÉ")[:120]}}
    return govde


GORSEL_DIZIN = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "linkedin-gorsel"


def gorsel_yukle(yazar: str, token: str, dosya: pathlib.Path, istek=None) -> str:
    """Images API: initializeUpload -> PUT. Görsel urn'ü döner; düşerse RuntimeError."""
    istek = istek or _istek
    kod, _, govde = istek("POST", "/rest/images?action=initializeUpload", token,
                          {"initializeUploadRequest": {"owner": yazar}}, api_surumu())
    if kod != 200:
        raise RuntimeError("görsel yükleme başlatılamadı HTTP %s" % kod)
    deger = json.loads(govde).get("value") or {}
    adres, urn = deger.get("uploadUrl"), deger.get("image")
    if not (adres and urn):
        raise RuntimeError("görsel yükleme yanıtı eksik")
    yukle = urllib.request.Request(adres, data=dosya.read_bytes(), method="PUT",
                                   headers={"Authorization": "Bearer " + token,
                                            "Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(yukle, timeout=60) as c:
            if c.status not in (200, 201):
                raise RuntimeError("görsel yüklenemedi HTTP %s" % c.status)
    except urllib.error.HTTPError as h:
        raise RuntimeError("görsel yüklenemedi HTTP %s" % h.code) from None
    return urn


def yayinla(aday: dict, token: str, istek=None) -> str:
    """Bir postu gönderir; sonuç satırı döner. Sahiplenme + sonuç yazımı burada."""
    gid = aday["gonderi_id"]
    hesap = aday.get("hesap") or "SAHSI"
    engel = lu.yayin_oncesi_engel(aday["metin"])
    if aday.get("denetim") != "TEMIZ" or engel:
        psql("UPDATE core.linkedin_gonderi SET durum = 'HATA', hata = :'h', guncelleme_at = now()"
             " WHERE gonderi_id = :'id'::bigint;",
             {"id": gid, "h": "Yayın öncesi kapı: %s" % ", ".join(engel or ["denetim TEMIZ değil"])})
        return "gonderi_id=%s yayın öncesi kapıya takıldı -> HATA" % gid
    sahip = psql("""WITH u AS (UPDATE core.linkedin_gonderi
        SET yayin_deneme_at = now(), yayin_deneme_sayisi = yayin_deneme_sayisi + 1, guncelleme_at = now()
        WHERE gonderi_id = :'id'::bigint AND durum = 'ONAYLANDI' AND linkedin_urn IS NULL
          AND yayin_deneme_at IS NULL RETURNING yayin_deneme_sayisi)
        SELECT row_to_json(u) FROM u;""", {"id": gid})
    if not sahip:
        return "gonderi_id=%s başka koşu sahiplendi" % gid
    deneme = int(sahip[0]["yayin_deneme_sayisi"])
    istek = istek or _istek
    try:
        yazar = yazar_urn(hesap, token)
        gorsel = GORSEL_DIZIN / aday["gorsel_dosya"] if aday.get("gorsel_dosya") else None
        gorsel_urn = gorsel_yukle(yazar, token, gorsel, istek if istek is not _istek else None) \
            if gorsel and gorsel.is_file() else ""
        kod, basliklar, govde = istek("POST", "/rest/posts", token,
                                      post_govdesi(yazar, aday["metin"], gorsel_urn,
                                                   aday.get("konu") or "",
                                                   lu.capraz_etiket(hesap, os.environ.get(
                                                       "LINKEDIN_PERSON_URN", ""))), api_surumu())
    except (urllib.error.URLError, TimeoutError, OSError) as hata:
        kod, basliklar, govde = None, {}, "ağ hatası: %s" % type(hata).__name__
    except RuntimeError as hata:
        # userinfo düştü: POST hiç yapılmadı, güvenle tekrar denenebilir.
        kod, basliklar, govde = 401, {}, str(hata)
    if kod == 201:
        urn = {k.lower(): v for k, v in basliklar.items()}.get("x-restli-id") or "x-restli-id-yok:%s" % gid
        psql("""UPDATE core.linkedin_gonderi SET durum = 'YAYINLANDI', linkedin_urn = :'u',
                  yayin_at = now(), hata = NULL, guncelleme_at = now()
                WHERE gonderi_id = :'id'::bigint;""", {"id": gid, "u": urn})
        try:
            from jarvis import haberci
            haberci.push_gonder("LinkedIn postu yayında", aday["metin"][:140], "linkedin-yayin")
        except Exception:  # noqa: BLE001 - bildirim yayının parçası değil
            pass
        return "gonderi_id=%s YAYINLANDI %s" % (gid, urn)
    ozet = (govde or "")[:300].replace("\n", " ")
    if kod in KESIN_RED and "duplicate" not in ozet.lower():
        # LinkedIn kaydetmedi: sahiplenme geri alınır, sonraki koşu yeniden dener.
        son = deneme >= EN_FAZLA_DENEME
        psql("""UPDATE core.linkedin_gonderi SET yayin_deneme_at = NULL,
                  durum = CASE WHEN :'son' = '1' THEN 'HATA' ELSE durum END,
                  hata = :'h', guncelleme_at = now() WHERE gonderi_id = :'id'::bigint;""",
             {"id": gid, "son": "1" if son else "0", "h": "LinkedIn HTTP %s: %s" % (kod, ozet)})
        return "gonderi_id=%s reddedildi HTTP %s (deneme %d%s)" % (
            gid, kod, deneme, ", HATA" if son else "")
    psql("""UPDATE core.linkedin_gonderi SET durum = 'HATA', guncelleme_at = now(), hata = :'h'
            WHERE gonderi_id = :'id'::bigint;""",
         {"id": gid, "h": "Belirsiz sonuç (HTTP %s: %s). LinkedIn profilinden kontrol edin; "
                          "tekrar gönderilmedi." % (kod, ozet)})
    return "gonderi_id=%s belirsiz sonuç HTTP %s -> HATA" % (gid, kod)


# ------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kuru", action="store_true", help="yazmadan, göndermeden durumu göster")
    a = ap.parse_args(argv)
    simdi = dt.datetime.now()

    for olay in onaylari_esle(a.kuru):
        print(olay)

    durum = durum_oku()
    kapandi = False
    for hesap in lu.HESAPLAR:
        token = os.environ.get(TOKEN_AD[hesap], "").strip()
        if not token:
            print("TOKEN_YOK (%s): %s boş ya da /etc/lcarlie/linkedin.env yok; onaylı postlar "
                  "ONAYLANDI'da bekliyor" % (hesap, TOKEN_AD[hesap]))
            continue
        if not kapandi:
            for olay in belirsizleri_kapat(a.kuru):
                print(olay)
            kapandi = True
        bitis = token_bitis(hesap)
        if not a.kuru and token_uyarisi(bitis, simdi.date(), durum, hesap=hesap):
            durum_yaz(durum)
        if bitis and bitis < simdi.date():
            print("TOKEN_SURESI_DOLDU (%s, %s): yayın yapılmadı" % (hesap, bitis.isoformat()))
            continue
        aday, bayat = yayin_adayi(simdi, hesap)
        if bayat and not a.kuru:
            psql("UPDATE core.linkedin_gonderi SET durum = 'HATA', guncelleme_at = now(),"
                 " hata = 'Bayat: slot saatinden %d saat sonra hâlâ yayınlanmamıştı' "
                 " WHERE gonderi_id = ANY(string_to_array(:'ids', ',')::bigint[]);" % BAYAT_SAAT,
                 {"ids": ",".join(str(b) for b in bayat)})
        for b in bayat:
            print("gonderi_id=%s bayat -> HATA" % b)
        if not aday:
            print("%s: yayınlanacak post yok" % hesap)
            continue
        if a.kuru:
            print("KURU (%s): gonderi_id=%s yayınlanırdı (LinkedIn-Version %s)\n%s" % (
                hesap, aday["gonderi_id"], api_surumu(), json.dumps(
                    post_govdesi("urn:li:<yazar>", aday["metin"]), ensure_ascii=False)[:600]))
            continue
        print(yayinla(aday, token))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
