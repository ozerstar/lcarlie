#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LinkedIn OAuth 2.0 (authorization code) yardımcısı: sahibin şahsi hesabı.

KULLANIM (sunucuda, root):
  1) LinkedIn Developer'da uygulama: ürünler "Sign In with LinkedIn using
     OpenID Connect" + "Share on LinkedIn". Yetkili yönlendirme adresine
     LINKEDIN_REDIRECT_URI'yi ekle (varsayılan aşağıda).
  2) İstemci bilgisini /etc/lcarlie/linkedin-app.env'e yaz (0600):
       LINKEDIN_CLIENT_ID=...
       LINKEDIN_CLIENT_SECRET=...
       LINKEDIN_REDIRECT_URI=https://jarvis.lcarlie.shop/linkedin/callback
  3) venv/bin/python scripts/linkedin-oauth.py url
       -> çıkan adresi tarayıcıda aç, izin ver. Yönlendirilen sayfa açılmasa
          da adres çubuğunda ?code=...&state=... olur; KOD'u kopyala.
  4) venv/bin/python scripts/linkedin-oauth.py kod <KOD>
       -> token alınır, /v2/userinfo ile kişi urn'ü bulunur,
          /etc/lcarlie/linkedin.env (0600) yazılır.
  Yerel makinede: `yerel` alt komutu http://localhost:8765/callback'te kodu
  kendisi yakalar (o adres de uygulamada kayıtlı olmalı) ve --cikti ile
  verilen dosyaya yazar; dosya sonra sunucuya elle taşınır.
  `durum`: token var mı, ne zaman bitiyor (token YAZDIRILMAZ).
  ŞİRKET SAYFASI: aynı adımlar `--hesap SIRKET` ile (ör. `linkedin-oauth.py
  --hesap SIRKET url`). Uygulamaya "Community Management API" ürünü
  onaylatılmış olmalı; izni veren kişi sayfanın YÖNETİCİSİ olmalı. Yazılan:
  LINKEDIN_ORG_ACCESS_TOKEN, LINKEDIN_ORG_URN (tek sayfa yönetiliyorsa
  otomatik bulunur), LINKEDIN_ORG_TOKEN_BITIS. Şahsi anahtarlar korunur.

🔴 Token ve istemci sırrı ASLA yazdırılmaz, loglanmaz, depoya girmez.
🔴 Yalnız paylaşım izinleri istenir (w_member_social; şirket için
   w_organization_social). Bağlantı, mesaj, kazıma izni İSTENMEZ.
"""
from __future__ import annotations

import argparse
import datetime as dt
import http.server
import json
import os
import pathlib
import secrets
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

APP_ENV = pathlib.Path(os.environ.get("LINKEDIN_APP_ENV", "/etc/lcarlie/linkedin-app.env"))
TOKEN_ENV = pathlib.Path(os.environ.get("LINKEDIN_TOKEN_ENV", "/etc/lcarlie/linkedin.env"))
STATE = pathlib.Path(os.environ.get("JARVIS_STATE_DIR", "/opt/lcarlie/jarvis-phase2/state")) / "linkedin-oauth-state.json"
YETKI = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO = "https://api.linkedin.com/v2/userinfo"
# SAHSI: kendi adına paylaşım. SIRKET: Community Management API (sayfa
# yöneticisinin şirket adına paylaşımı); uygulamaya ayrıca onaylatılır.
KAPSAM = {"SAHSI": "openid profile w_member_social",
          "SIRKET": "r_organization_social w_organization_social rw_organization_admin"}
ACL = "https://api.linkedin.com/rest/organizationAcls"
VARSAYILAN_YONLENDIRME = "https://jarvis.lcarlie.shop/linkedin/callback"
YEREL_YONLENDIRME = "http://localhost:8765/callback"


def env_dosyasi_oku(yol: pathlib.Path) -> dict:
    deger = {}
    try:
        for satir in yol.read_text(encoding="utf-8").splitlines():
            satir = satir.strip()
            if satir and not satir.startswith("#") and "=" in satir:
                k, v = satir.split("=", 1)
                deger[k.strip()] = v.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return deger


def ayar(ad: str, varsayilan: str = "") -> str:
    return os.environ.get(ad) or env_dosyasi_oku(APP_ENV).get(ad) or varsayilan


def istemci() -> tuple[str, str]:
    cid, sir = ayar("LINKEDIN_CLIENT_ID"), ayar("LINKEDIN_CLIENT_SECRET")
    if not cid or not sir:
        raise SystemExit("DURDU: LINKEDIN_CLIENT_ID / LINKEDIN_CLIENT_SECRET yok (%s ya da ortam)" % APP_ENV)
    return cid, sir


def yetki_adresi(cid: str, yonlendirme: str, durum: str, kapsam: str = "") -> str:
    return YETKI + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": yonlendirme,
        "state": durum, "scope": kapsam or KAPSAM["SAHSI"]})


def kod_degistir(kod: str, yonlendirme: str) -> dict:
    cid, sir = istemci()
    veri = urllib.parse.urlencode({"grant_type": "authorization_code", "code": kod,
                                   "redirect_uri": yonlendirme, "client_id": cid,
                                   "client_secret": sir}).encode()
    istek = urllib.request.Request(TOKEN, data=veri, method="POST",
                                   headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(istek, timeout=30) as c:
            return json.loads(c.read().decode())
    except urllib.error.HTTPError as h:
        # Gövde hata kodunu taşır, sır taşımaz; yine de kısaltılır.
        govde = h.read().decode("utf-8", "replace")
        try:
            govde = json.loads(govde).get("error_description") or govde
        except ValueError:
            pass
        raise SystemExit("DURDU: token alınamadı HTTP %s: %s" % (h.code, str(govde)[:200])) from None


def kisi_urn(token: str) -> tuple[str, str]:
    istek = urllib.request.Request(USERINFO, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(istek, timeout=30) as c:
        v = json.loads(c.read().decode())
    return "urn:li:person:%s" % v["sub"], v.get("name") or ""


def yonetilen_sirketler(token: str) -> list[str]:
    """Tokenın YÖNETİCİ olduğu şirket sayfaları (Community Management API)."""
    istek = urllib.request.Request(
        ACL + "?q=roleAssignee&role=ADMINISTRATOR&state=APPROVED",
        headers={"Authorization": "Bearer " + token, "X-Restli-Protocol-Version": "2.0.0",
                 "LinkedIn-Version": os.environ.get("LINKEDIN_API_VERSION", "") or _surum()})
    try:
        with urllib.request.urlopen(istek, timeout=30) as c:
            v = json.loads(c.read().decode())
    except urllib.error.HTTPError as h:
        print("UYARI: şirket listesi okunamadı (HTTP %s); LINKEDIN_ORG_URN elle yazılmalı" % h.code)
        return []
    return sorted({e.get("organization") for e in v.get("elements") or [] if e.get("organization")})


def _surum() -> str:
    b = dt.date.today()
    ay = b.year * 12 + b.month - 1 - 2
    return "%04d%02d" % (ay // 12, ay % 12 + 1)


def token_yaz(yol: pathlib.Path, degerler: dict) -> None:
    """Var olan dosyayı KORUYARAK anahtarları günceller (şahsi ve şirket
    tokenları aynı dosyada yaşar; biri yenilenirken diğeri silinmez)."""
    mevcut = env_dosyasi_oku(yol)
    mevcut.update({k: v for k, v in degerler.items() if v})
    icerik = ("# LinkedIn erisim izinleri -- linkedin-oauth.py yazdi %s. SIR: paylasma, commitleme.\n"
              % dt.date.today().isoformat())
    icerik += "".join("%s=%s\n" % (k, mevcut[k]) for k in sorted(mevcut))
    yol.parent.mkdir(parents=True, exist_ok=True)
    eski = os.umask(0o077)
    try:
        fd, gecici = tempfile.mkstemp(prefix=".linkedin-", dir=yol.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(icerik)
        os.chmod(gecici, 0o600)
        os.replace(gecici, yol)
    finally:
        os.umask(eski)


def durum_kaydet(durum: str, yonlendirme: str, hesap: str) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"state": durum, "redirect_uri": yonlendirme, "hesap": hesap,
                                 "zaman": dt.datetime.now().isoformat()}), encoding="utf-8")
    os.chmod(STATE, 0o600)


def tamamla(kod: str, yonlendirme: str, cikti: pathlib.Path, hesap: str = "SAHSI") -> None:
    yanit = kod_degistir(kod, yonlendirme)
    token = yanit.get("access_token") or ""
    if not token:
        raise SystemExit("DURDU: yanıtta access_token yok")
    bitis = (dt.datetime.now() + dt.timedelta(seconds=int(yanit.get("expires_in") or 0))).date()
    kapsam = yanit.get("scope") or "?"
    if hesap == "SIRKET":
        sirketler = yonetilen_sirketler(token)
        org = ayar("LINKEDIN_ORG_URN") or (sirketler[0] if len(sirketler) == 1 else "")
        token_yaz(cikti, {"LINKEDIN_ORG_ACCESS_TOKEN": token, "LINKEDIN_ORG_URN": org,
                          "LINKEDIN_ORG_TOKEN_BITIS": bitis.isoformat()})
        print("TAMAM: %s güncellendi (0600). Şirket: %s. Yönetilen sayfalar: %s. Bitiş: %s. Kapsam: %s"
              % (cikti, org or "BELİRSİZ -- LINKEDIN_ORG_URN elle yazılmalı",
                 ", ".join(sirketler) or "-", bitis.isoformat(), kapsam))
        if "w_organization_social" not in kapsam:
            print("UYARI: kapsamda w_organization_social yok; uygulamaya Community Management API eklenmeli.")
        return
    urn, ad = kisi_urn(token)
    token_yaz(cikti, {"LINKEDIN_ACCESS_TOKEN": token, "LINKEDIN_PERSON_URN": urn,
                      "LINKEDIN_TOKEN_BITIS": bitis.isoformat()})
    print("TAMAM: %s güncellendi (0600). Kişi: %s (%s). Bitiş: %s. Kapsam: %s"
          % (cikti, ad or "?", urn, bitis.isoformat(), kapsam))
    if "w_member_social" not in kapsam:
        print("UYARI: kapsamda w_member_social yok; uygulamaya 'Share on LinkedIn' ürünü eklenmeli.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hesap", default="SAHSI", choices=("SAHSI", "SIRKET"),
                    help="SAHSI: Özer Yıldız profili; SIRKET: L'CARLIÉ şirket sayfası")
    alt = ap.add_subparsers(dest="komut", required=True)
    alt.add_parser("url")
    k = alt.add_parser("kod")
    k.add_argument("kod")
    k.add_argument("--state", default="", help="adres çubuğundaki state (doğrulama)")
    y = alt.add_parser("yerel")
    y.add_argument("--cikti", default="linkedin.env")
    alt.add_parser("durum")
    a = ap.parse_args()

    if a.komut == "durum":
        v = env_dosyasi_oku(TOKEN_ENV)
        print("ŞAHSİ  token: %s · kişi: %s · bitiş: %s" % (
            "VAR" if v.get("LINKEDIN_ACCESS_TOKEN") else "YOK",
            v.get("LINKEDIN_PERSON_URN") or "-", v.get("LINKEDIN_TOKEN_BITIS") or "-"))
        print("ŞİRKET token: %s · sayfa: %s · bitiş: %s" % (
            "VAR" if v.get("LINKEDIN_ORG_ACCESS_TOKEN") else "YOK",
            v.get("LINKEDIN_ORG_URN") or "-", v.get("LINKEDIN_ORG_TOKEN_BITIS") or "-"))
        return 0

    if a.komut == "url":
        cid, _ = istemci()
        yonlendirme = ayar("LINKEDIN_REDIRECT_URI", VARSAYILAN_YONLENDIRME)
        durum = secrets.token_urlsafe(16)
        durum_kaydet(durum, yonlendirme, a.hesap)
        print(yetki_adresi(cid, yonlendirme, durum, KAPSAM[a.hesap]))
        return 0

    if a.komut == "kod":
        try:
            kayit = json.loads(STATE.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            kayit = {}
        if a.state and kayit.get("state") and a.state != kayit["state"]:
            raise SystemExit("DURDU: state eşleşmedi (başka bir oturumun kodu olabilir)")
        if kayit.get("hesap") and kayit["hesap"] != a.hesap:
            raise SystemExit("DURDU: adres %s için üretilmişti, kod %s diye veriliyor"
                             % (kayit["hesap"], a.hesap))
        yonlendirme = kayit.get("redirect_uri") or ayar("LINKEDIN_REDIRECT_URI", VARSAYILAN_YONLENDIRME)
        tamamla(a.kod.strip(), yonlendirme, TOKEN_ENV, a.hesap)
        return 0

    # yerel
    cid, _ = istemci()
    durum = secrets.token_urlsafe(16)
    yakalanan: dict = {}

    class Yakala(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            yakalanan.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Tamam, bu pencereyi kapatabilirsiniz.".encode())

        def log_message(self, *args):  # istek satırı ?code= taşır, yazdırılmaz
            pass

    print("Tarayıcıda aç:\n" + yetki_adresi(cid, YEREL_YONLENDIRME, durum, KAPSAM[a.hesap]))
    sunucu = http.server.HTTPServer(("127.0.0.1", 8765), Yakala)
    while "code" not in yakalanan and "error" not in yakalanan:
        sunucu.handle_request()
    if yakalanan.get("state") != durum:
        raise SystemExit("DURDU: state eşleşmedi")
    if "error" in yakalanan:
        raise SystemExit("DURDU: LinkedIn izin vermedi: %s" % yakalanan.get("error"))
    tamamla(yakalanan["code"], YEREL_YONLENDIRME, pathlib.Path(a.cikti), a.hesap)
    return 0


if __name__ == "__main__":
    sys.exit(main())
