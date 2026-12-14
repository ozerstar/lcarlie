"""LinkedIn bağlantısı: panelden istemci sırrı + OAuth (sahip tıklar, sır sohbete girmez).

10.12.2026 sahip: "adam akıllı yayın yapsanıza ... Chrome'da sen yap". Yayıncı
(scripts/linkedin-yayinla.py) 10 dakikada bir koşuyor ama hiç token yoktu.
Uygulama LinkedIn Developer'da açıldı; istemci sırrını sahip /linkedin.html'de
kendisi girer, "Bağlan" ile LinkedIn izin ekranına gider, dönüşte token buraya
yazılır. Yayıncı birimi bu dosyayı da EnvironmentFile olarak okur.

🔴 Sır ve token hiçbir yanıtta, logda dönmez; dosyalar 0600.
🔴 Kod değişimi scripts/linkedin-oauth.py'deki tek uygulamayla yapılır.
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import secrets
import time

KOK = pathlib.Path(__file__).resolve().parent.parent
DIZIN = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", str(KOK / "state"))) / "linkedin-baglanti"
YONLENDIRME = "https://jarvis.lcarlie.shop/linkedin/callback"
ORG_URN = "urn:li:organization:145525509"   # L'CARLIÉ şirket sayfası
DURUM_OMRU_S = 900


class LinkedinHatasi(Exception):
    pass


def _app_dosyasi(hesap: str) -> pathlib.Path:
    # LinkedIn şirket izni (Community Management API) uygulamada TEK ürün olmak
    # zorunda; şirket sayfası ayrı uygulamayla (L'CARLIE Jarvis Sayfa) bağlanır.
    return DIZIN / ("app-sirket.env" if hesap == "SIRKET" else "app.env")


def _oauth(hesap: str = "SAHSI"):
    spec = importlib.util.spec_from_file_location("linkedin_oauth_panel", str(KOK / "scripts" / "linkedin-oauth.py"))
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    modul.APP_ENV = _app_dosyasi(hesap)
    modul.TOKEN_ENV = DIZIN / "linkedin.env"
    modul.STATE = DIZIN / "oauth-state.json"
    return modul


def _yaz(yol: pathlib.Path, icerik: str) -> None:
    DIZIN.mkdir(parents=True, exist_ok=True)
    os.chmod(DIZIN, 0o700)
    gecici = yol.with_suffix(".tmp")
    eski = os.umask(0o077)
    try:
        gecici.write_text(icerik, encoding="utf-8")
        os.chmod(gecici, 0o600)
        os.replace(gecici, yol)
    finally:
        os.umask(eski)


def durum() -> dict:
    o = _oauth()
    tok = o.env_dosyasi_oku(o.TOKEN_ENV)
    cikti = {}
    for hesap, anahtar, bitis in (("SAHSI", "LINKEDIN_ACCESS_TOKEN", "LINKEDIN_TOKEN_BITIS"),
                                  ("SIRKET", "LINKEDIN_ORG_ACCESS_TOKEN", "LINKEDIN_ORG_TOKEN_BITIS")):
        app = o.env_dosyasi_oku(_app_dosyasi(hesap))
        cikti[hesap.lower()] = {"istemci_id": app.get("LINKEDIN_CLIENT_ID", ""),
                                "sir_var": bool(app.get("LINKEDIN_CLIENT_SECRET")),
                                "bagli": bool(tok.get(anahtar)), "bitis": tok.get(bitis, "")}
    return cikti


def istemci_kaydet(istemci_id: str, sir: str, hesap: str = "SAHSI") -> None:
    if hesap not in ("SAHSI", "SIRKET"):
        raise LinkedinHatasi("Hesap SAHSI ya da SIRKET olmalı.")
    istemci_id, sir = (istemci_id or "").strip(), (sir or "").strip()
    if not (6 <= len(istemci_id) <= 64 and istemci_id.isalnum()):
        raise LinkedinHatasi("Client ID geçersiz görünüyor.")
    o = _oauth(hesap)
    mevcut = o.env_dosyasi_oku(o.APP_ENV)
    if not sir:
        sir = mevcut.get("LINKEDIN_CLIENT_SECRET", "")
    # 14.12.2026: ekrandaki gizli (••••) değer yapıştırılınca LinkedIn 401 dönüyordu.
    if not (16 <= len(sir) <= 200) or any(c.isspace() for c in sir) or not sir.isascii():
        raise LinkedinHatasi("Client Secret eksik görünüyor: LinkedIn'de göz simgesine basıp "
                             "yanındaki kopyala simgesiyle tamamını kopyalayın.")
    _yaz(o.APP_ENV, "# LinkedIn uygulamasi (panelden, %s). SIR: paylasma.\n"
                    "LINKEDIN_CLIENT_ID=%s\nLINKEDIN_CLIENT_SECRET=%s\nLINKEDIN_REDIRECT_URI=%s\n"
                    "LINKEDIN_ORG_URN=%s\n" % (time.strftime("%Y-%m-%d"), istemci_id, sir, YONLENDIRME, ORG_URN))


def baslat(hesap: str) -> str:
    if hesap not in ("SAHSI", "SIRKET"):
        raise LinkedinHatasi("Hesap SAHSI ya da SIRKET olmalı.")
    o = _oauth(hesap)
    app = o.env_dosyasi_oku(o.APP_ENV)
    if not (app.get("LINKEDIN_CLIENT_ID") and app.get("LINKEDIN_CLIENT_SECRET")):
        raise LinkedinHatasi("Önce Client ID ve Client Secret kaydedilmeli.")
    anahtar = secrets.token_urlsafe(24)
    _yaz(o.STATE, json.dumps({"state": anahtar, "hesap": hesap, "zaman": time.time()}))
    return o.yetki_adresi(app["LINKEDIN_CLIENT_ID"], YONLENDIRME, anahtar, o.KAPSAM[hesap])


def callback(kod: str, anahtar: str) -> str:
    o = _oauth()
    try:
        kayit = json.loads(o.STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LinkedinHatasi("Bağlantı oturumu bulunamadı; yeniden başlatın.") from None
    o.STATE.unlink(missing_ok=True)   # tek kullanımlık
    o = _oauth(kayit.get("hesap", "SAHSI"))
    if not kod or not anahtar or not secrets.compare_digest(anahtar, kayit.get("state", "")):
        raise LinkedinHatasi("Doğrulama tutmadı; yeniden başlatın.")
    if time.time() - float(kayit.get("zaman", 0)) > DURUM_OMRU_S:
        raise LinkedinHatasi("Bağlantı süresi doldu; yeniden başlatın.")
    try:
        o.tamamla(kod, YONLENDIRME, o.TOKEN_ENV, kayit["hesap"])
    except SystemExit as hata:    # betik hata durumunda SystemExit fırlatır; sır taşımaz
        raise LinkedinHatasi(str(hata)[:200]) from None
    os.chmod(o.TOKEN_ENV, 0o600)
    return kayit["hesap"]
