# -*- coding: utf-8 -*-
"""LinkedIn günlük post hattı: kapılar, eksen dönüşümü, tekil slot, yayın.

🔴 BU TESTLER LINKEDIN'E ÇIKMAZ ve model çağırmaz. Yayın isteği ve psql
taklit edilir; yalnız tekil-slot testi gerçek veritabanında, ROLLBACK'li bir
işlemde koşar (tablo yoksa atlanır).
"""
import datetime as dt
import importlib.util
import io
import os
import pathlib
import subprocess
import unittest
import json
import tempfile
from contextlib import redirect_stdout
from unittest.mock import patch

from jarvis import linkedin_ustasi as lu

KOK = pathlib.Path(__file__).resolve().parents[1]


def _yukle(ad, dosya):
    sp = importlib.util.spec_from_file_location(ad, str(KOK / "scripts" / dosya))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


YAYIN = _yukle("linkedin_yayinla", "linkedin-yayinla.py")
WA = _yukle("wa_onay_li", "wa-onay.py")

KANIT = ("[SERTIFIKA] Şirketin 7 yönetim sistemi belgesi var: ISO 9001:2015, TS EN ISO 22716:2013 (GMP). "
         "Veriliş 30.09.2026.")

TEMIZ_GOVDE = """Bir kozmetik markası kurarken en uzun süren iş, masadaki dosyalar oldu.

Yedi yönetim sistemi belgesinin her biri bize aynı şeyi öğretti: kayıt tutmak bir alışkanlık meselesi.

Kalite, çevre, iş güvenliği, bilgi güvenliği ve müşteri memnuniyeti başlıklarında her adımı yazıya dökmeye başladık.

Sabah ilk iş olarak dünün kayıtlarına bakıyorum. Hangi parti hangi gün paketlendi, hangi soru kime yönlendirildi, hepsi tek ekranda.

Bu düzen ekibe de rahatlık getirdi. Herkes bir sonraki adımın ne olduğunu biliyor ve karar anında aynı belgeye bakıyoruz.

Yeni katılan bir arkadaşımız ilk haftasında bütün akışı bu kayıtlardan öğrendi. Sorularını belgeye bakarak kendisi yanıtladı, biz de yalnız ayrıntıları konuştuk.

Belgeler bir başlangıç noktası. Asıl iş, onları her gün yaşayan bir düzene çevirmek ve bunu ekipçe sürdürmek.

Siz kendi işinizde kayıt düzenini ekibe nasıl benimsettiniz?"""
TEMIZ_ETIKET = ["#dermokozmetik", "#girişimcilik", "#kalite"]


def olc(govde=TEMIZ_GOVDE, etiket=TEMIZ_ETIKET, eksen="KURUCU", kanit=KANIT):
    return lu.olc(govde, govde, etiket, eksen, kanit)


class Kapilar(unittest.TestCase):
    def test_temiz_post_gecer(self):
        o = olc()
        self.assertEqual(o["mevzuat_notu"], [], o)
        self.assertEqual(o["bicim_notu"], [], o)
        self.assertTrue(lu.kapidan_gecer(o))

    def _bulgulu(self, cumle, eksen="KURUCU"):
        govde = TEMIZ_GOVDE.replace("Bu düzen ekibe de rahatlık getirdi.", cumle)
        return olc(govde, eksen=eksen)

    def test_saglik_iddiasi(self):
        o = self._bulgulu("Kremimiz dolaşımı destekler ve ağrıyı keser.")
        self.assertEqual(o["denetim"], "BULGULU")

    def test_en_iyi(self):
        o = self._bulgulu("Türkiye'nin en iyi dermokozmetik markasıyız.")
        self.assertEqual(o["denetim"], "BULGULU")

    def test_once_sonra(self):
        o = self._bulgulu("Önce ve sonra fotoğraflarına bakın.")
        self.assertEqual(o["denetim"], "BULGULU")

    def test_rakip_kotuleme(self):
        o = self._bulgulu("Diğer markaların ürünleri bu titizlikte hazırlanmıyor.")
        self.assertTrue(any("Rakip" in n or "Olumsuz" in n for n in o["mevzuat_notu"]), o)

    def test_olumsuz_dil(self):
        o = self._bulgulu("Pahalı bir yazılıma gerek yok.")
        self.assertTrue(any("Olumsuz" in n for n in o["mevzuat_notu"]), o)

    def test_fiyat(self):
        o = self._bulgulu("Ürün şimdi 299 TL.")
        self.assertEqual(o["denetim"], "BULGULU")

    def test_kanitsiz_rakam(self):
        o = self._bulgulu("Siparişlerimiz 40 kat arttı.")
        self.assertTrue(any("Kanıtta olmayan rakam" in n for n in o["mevzuat_notu"]), o)

    def test_kanittaki_rakam_serbest(self):
        self.assertEqual(lu.kanitsiz_rakamlar("ISO 9001:2015 ve 7 belge", KANIT), [])

    def test_gmp_kurucuda_serbest_markada_bulgu(self):
        cumle = "Üretimimiz GMP kapsamında yürüyor."
        self.assertFalse(any("GMP" in n for n in self._bulgulu(cumle)["mevzuat_notu"]))
        self.assertTrue(any("GMP" in n for n in self._bulgulu(cumle, "MARKA")["mevzuat_notu"]))

    def test_yz_kaliplari(self):
        for cumle in ("Kalite bir belge değil, bir alışkanlıktır.",
                      "Asıl iş raftaki şişe değil masadaki dosyaydı.",
                      "Günümüzde her şey hızla değişiyor.",
                      "Hadi gelin bu işe birlikte bakalım."):
            o = self._bulgulu(cumle)
            self.assertTrue(any("Yapay zekâ kokusu" in n for n in o["bicim_notu"]), cumle)

    def test_link_ve_soru_ve_emoji(self):
        o = self._bulgulu("Ayrıntı www.lcarlie.com adresinde, neden mi? 😀😀😀")
        notlar = " ".join(o["bicim_notu"])
        self.assertIn("link", notlar)
        self.assertIn("soru", notlar)
        self.assertIn("emoji", notlar)

    def test_hashtag_sayisi_ve_govdede_hashtag(self):
        o = olc(etiket=["#a", "#b"])
        self.assertTrue(any("hashtag" in n for n in o["bicim_notu"]))
        o = self._bulgulu("Bu düzen #kalite işidir.")
        self.assertTrue(any("Gövdede hashtag" in n for n in o["bicim_notu"]))

    def test_uzunluk(self):
        o = olc(govde="Kısa bir giriş.\n\nİkinci.\n\nÜçüncü.\n\nNe dersiniz?")
        self.assertTrue(any("Uzunluk" in n for n in o["bicim_notu"]))

    def test_zayif_acilis(self):
        o = olc(govde="Merhaba LinkedIn ailesi.\n\n" + TEMIZ_GOVDE)
        self.assertTrue(any("Zayıf açılış" in n for n in o["bicim_notu"]))

    def test_konu_tekrari(self):
        self.assertIsNotNone(lu.konu_tekrari("Yönetim sistemi belgeleriyle yaşamak",
                                             ["Yönetim sistemi belgeleriyle her gün yaşamak"]))
        self.assertIsNone(lu.konu_tekrari("Pazaryerinde ilk sipariş", ["Yönetim sistemi belgeleri"]))

    def test_yayin_oncesi_engel(self):
        self.assertTrue(lu.yayin_oncesi_engel("Bu krem akneyi tedavi eder."))
        self.assertTrue(lu.yayin_oncesi_engel("Detay: https://x.com"))
        self.assertEqual(lu.yayin_oncesi_engel(lu.birlestir(TEMIZ_GOVDE, TEMIZ_ETIKET)), [])

    def test_little_text(self):
        self.assertEqual(lu.little_text("L'CARLIÉ (Ankara) #girişim"),
                         "L'CARLIÉ \\(Ankara\\) {hashtag|\\#|girişim}")


class EksenDonusumu(unittest.TestCase):
    def test_bos_gecmis_kurucu(self):
        self.assertEqual(lu.eksen_sec([]), "KURUCU")

    def test_sira(self):
        self.assertEqual(lu.eksen_sec(["KURUCU"]), "MARKA")
        self.assertEqual(lu.eksen_sec(["MARKA", "KURUCU"]), "B2B")
        self.assertEqual(lu.eksen_sec(["B2B", "MARKA", "KURUCU"]), "KURUCU")

    def test_alti_slotta_her_eksen_iki_kez(self):
        gecmis = []
        for _ in range(6):
            gecmis.insert(0, lu.eksen_sec(gecmis))
        self.assertEqual(sorted(gecmis), sorted(list(lu.EKSENLER) * 2))
        self.assertTrue(all(a != b for a, b in zip(gecmis, gecmis[1:], strict=False)))

    def test_elle_zorlanan_eksenden_sonra_toparlar(self):
        # B2B elle iki kez üst üste yazılmış: sıradaki en uzun süredir yazılmayan.
        self.assertEqual(lu.eksen_sec(["B2B", "B2B", "MARKA", "KURUCU"]), "KURUCU")


class TekilSlot(unittest.TestCase):
    def test_semada_gun_slot_tekil(self):
        sql = (KOK / "migrations" / "083_linkedin_gonderi.sql").read_text(encoding="utf-8")
        self.assertIn("UNIQUE (gun, slot, hesap)", sql)

    def test_veritabani_ikinci_satiri_reddeder(self):
        var = subprocess.run(
            ["docker", "exec", "lcarlie-postgres", "psql", "-X", "-At", "-U", "n8n", "-d", "n8n",
             "-c", "SELECT to_regclass('core.linkedin_gonderi') IS NOT NULL"],
            capture_output=True, text=True, check=False) if _docker() else None
        if not var or var.stdout.strip() != "t":
            self.skipTest("core.linkedin_gonderi yok (migration uygulanmamış)")
        ekle = ("INSERT INTO core.linkedin_gonderi (gun, slot, eksen, konu, metin, denetim)"
                " VALUES ('1999-01-01', 'SABAH', 'KURUCU', 'test', 'test', 'TEMIZ');")
        p = subprocess.run(
            ["docker", "exec", "-i", "lcarlie-postgres", "psql", "-X", "-At", "-U", "n8n", "-d", "n8n"],
            input="\\set ON_ERROR_STOP on\nBEGIN;\n%s\n%s\nROLLBACK;\n" % (ekle, ekle),
            capture_output=True, text=True, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("linkedin_gonderi_gun_slot_hesap_uq", p.stderr)
        # Aynı gün + slot, FARKLI hesap: kabul edilir.
        sirket = ekle.replace("(gun, slot,", "(gun, slot, hesap,").replace("'SABAH',", "'SABAH', 'SIRKET',")
        p = subprocess.run(
            ["docker", "exec", "-i", "lcarlie-postgres", "psql", "-X", "-At", "-U", "n8n", "-d", "n8n"],
            input="\\set ON_ERROR_STOP on\nBEGIN;\n%s\n%s\nROLLBACK;\n" % (ekle, sirket),
            capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_uretici_dolu_slotu_atlar(self):
        uret = _yukle("linkedin_uret", "linkedin-gunluk-uret.py")
        cagrilar = []
        with patch.object(uret, "psql", side_effect=lambda sql, d=None: cagrilar.append(sql) or [{"n": 1}]), \
                patch.object(uret.ig, "_cagir", side_effect=AssertionError("model çağrılmamalı")), \
                patch("sys.argv", ["x", "--slot", "SABAH", "--gun", "2026-12-02"]):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(uret.main(), 0)
        self.assertIn("zaten var", out.getvalue())
        self.assertEqual(len(cagrilar), 1)

    def test_sirket_varsayilan_kapali(self):
        uret = _yukle("linkedin_uret3", "linkedin-gunluk-uret.py")
        with patch.object(uret, "psql", side_effect=AssertionError("DB'ye dokunulmamalı")), \
                patch.dict(os.environ, {"LINKEDIN_SIRKET_AKTIF": "false"}), \
                patch("sys.argv", ["x", "--slot", "OGLEN", "--gun", "2026-12-02"]):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(uret.main(), 0)
        self.assertIn("SIRKET_KAPALI", out.getvalue())

    def test_slot_hesabi(self):
        self.assertEqual(lu.slot_hesabi("OGLEN"), "SIRKET")
        self.assertEqual(lu.slot_hesabi("SABAH"), "SAHSI")
        self.assertEqual(lu.slot_hesabi("AKSAM"), "SIRKET")

    def test_ayni_gun_iki_hesap_ayni_konu_olmaz(self):
        # 14 günlük eşiği (0,5) aşmayan ama aynı günü dolduracak yakın konu
        bugun = ["Yönetim sistemi belgeleriyle günlük kayıt düzeni"]
        konu = "Belgelerle kayıt düzeni ve ekip"
        self.assertIsNone(lu.konu_tekrari(konu, bugun))
        self.assertIsNotNone(lu.konu_tekrari(konu, bugun, lu.AYNI_GUN_ESIK))

    def test_sirket_kurucu_sesini_yakalar(self):
        self.assertTrue(lu.tekil_birinci_sahis("Masanın öbür tarafında ben olsam aynı şeyi isterdim."))
        self.assertTrue(lu.tekil_birinci_sahis("Her sabah kayıtlara bakıyorum."))
        self.assertEqual(lu.tekil_birinci_sahis(TEMIZ_GOVDE.replace("bakıyorum", "bakıyoruz")), [])

    def test_sirket_istemi_biz_dili(self):
        uret = _yukle("linkedin_uret4", "linkedin-gunluk-uret.py")
        sirket = uret.yazar_sistemi("KURUCU", "SIRKET")
        sahsi = uret.yazar_sistemi("KURUCU", "SAHSI")
        self.assertIn("ŞİRKET SAYFASI", sirket)
        self.assertIn("Kurucu anlatısı YOK", sirket)
        self.assertNotIn("ŞİRKET SAYFASI", sahsi)

    def test_oneri_gerekcesi_sinirda(self):
        uret = _yukle("linkedin_uret2", "linkedin-gunluk-uret.py")
        satir = {"gun": "2026-12-02", "slot": "AKSAM", "eksen": "B2B", "konu": "k" * 90,
                 "metin": "x" * 1700, "denetim": "TEMIZ", "ukarar": "GECER"}
        g = uret.oneri_gerekcesi(satir)
        self.assertLessEqual(len(g), 2000)
        konu, ozet = WA.ozetle({"payload": {"subject_ref": "linkedin:5", "reason": g}})
        self.assertTrue(konu.startswith("LinkedIn Şahsi · Akşam 18:30"))
        self.assertLessEqual(len(ozet), 600)
        self.assertNotIn("Dayanak", ozet)


def _docker():
    return subprocess.run(["which", "docker"], capture_output=True, check=False).returncode == 0


class Yayin(unittest.TestCase):
    def test_token_yokken_temiz_cikar(self):
        ortam = {k: v for k, v in os.environ.items() if not k.startswith("LINKEDIN_")}
        with patch.dict(os.environ, ortam, clear=True), \
                patch.object(YAYIN, "psql", return_value=[]) as p, \
                patch.object(YAYIN, "_istek", side_effect=AssertionError("ağa çıkılmamalı")):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(YAYIN.main([]), 0)
        self.assertIn("TOKEN_YOK (SAHSI)", out.getvalue())
        self.assertIn("TOKEN_YOK (SIRKET)", out.getvalue())
        self.assertEqual(p.call_count, 1)   # yalnız onay eşlemesi okundu

    def test_sirket_yazari_org_urn_ister(self):
        with patch.dict(os.environ, {"LINKEDIN_ORG_URN": ""}):
            with self.assertRaises(RuntimeError):
                YAYIN.yazar_urn("SIRKET", "t")
        with patch.dict(os.environ, {"LINKEDIN_ORG_URN": "urn:li:organization:42"}):
            self.assertEqual(YAYIN.yazar_urn("SIRKET", "t"), "urn:li:organization:42")

    def test_sirket_postu_org_adina_gider(self):
        giden = {}

        def istek(yontem, yol, token, govde=None, surum=""):
            giden.update(govde or {}, token=token)
            return 201, {"x-restli-id": "urn:li:share:9"}, ""
        aday = {"gonderi_id": 11, "hesap": "SIRKET", "denetim": "TEMIZ",
                "metin": lu.birlestir(TEMIZ_GOVDE, TEMIZ_ETIKET)}
        with patch.object(YAYIN, "psql", side_effect=lambda sql, d=None:
                          [{"yayin_deneme_sayisi": 1}] if "RETURNING" in sql else []), \
                patch.dict(os.environ, {"LINKEDIN_ORG_URN": "urn:li:organization:42"}):
            self.assertIn("YAYINLANDI", YAYIN.yayinla(aday, "org-token", istek=istek))
        self.assertEqual(giden["author"], "urn:li:organization:42")
        self.assertEqual(giden["token"], "org-token")

    def test_basarili_yayin_urn_yazar(self):
        yazilan = []

        def sahte_psql(sql, d=None):
            yazilan.append((sql, d))
            if "RETURNING yayin_deneme_sayisi" in sql:
                return [{"yayin_deneme_sayisi": 1}]
            return []
        aday = {"gonderi_id": 7, "metin": lu.birlestir(TEMIZ_GOVDE, TEMIZ_ETIKET), "denetim": "TEMIZ"}
        istek = lambda *a, **k: (201, {"x-restli-id": "urn:li:share:123"}, "")  # noqa: E731
        with patch.object(YAYIN, "psql", side_effect=sahte_psql), \
                patch.dict(os.environ, {"LINKEDIN_PERSON_URN": "urn:li:person:abc"}):
            sonuc = YAYIN.yayinla(aday, "t", istek=istek)
        self.assertIn("YAYINLANDI urn:li:share:123", sonuc)
        self.assertTrue(any(d and d.get("u") == "urn:li:share:123" for _, d in yazilan))

    def test_sahiplenilemeyen_post_gonderilmez(self):
        aday = {"gonderi_id": 7, "metin": lu.birlestir(TEMIZ_GOVDE, TEMIZ_ETIKET), "denetim": "TEMIZ"}
        istek = lambda *a, **k: self.fail("sahiplenilmeyen post gönderildi")  # noqa: E731
        with patch.object(YAYIN, "psql", return_value=[]):
            self.assertIn("başka koşu", YAYIN.yayinla(aday, "t", istek=istek))

    def test_belirsiz_sonuc_tekrar_denenmez(self):
        yazilan = []

        def sahte_psql(sql, d=None):
            yazilan.append(sql)
            return [{"yayin_deneme_sayisi": 1}] if "RETURNING" in sql else []
        aday = {"gonderi_id": 8, "metin": lu.birlestir(TEMIZ_GOVDE, TEMIZ_ETIKET), "denetim": "TEMIZ"}
        with patch.object(YAYIN, "psql", side_effect=sahte_psql), \
                patch.dict(os.environ, {"LINKEDIN_PERSON_URN": "urn:li:person:abc"}):
            sonuc = YAYIN.yayinla(aday, "t", istek=lambda *a, **k: (502, {}, "bad gateway"))
        self.assertIn("HATA", sonuc)
        self.assertFalse(any("yayin_deneme_at = NULL" in s for s in yazilan))

    def test_kesin_red_sahiplenmeyi_geri_alir(self):
        yazilan = []

        def sahte_psql(sql, d=None):
            yazilan.append(sql)
            return [{"yayin_deneme_sayisi": 1}] if "RETURNING" in sql else []
        aday = {"gonderi_id": 9, "metin": lu.birlestir(TEMIZ_GOVDE, TEMIZ_ETIKET), "denetim": "TEMIZ"}
        with patch.object(YAYIN, "psql", side_effect=sahte_psql), \
                patch.dict(os.environ, {"LINKEDIN_PERSON_URN": "urn:li:person:abc"}):
            sonuc = YAYIN.yayinla(aday, "t", istek=lambda *a, **k: (401, {}, "expired"))
        self.assertIn("HTTP 401", sonuc)
        self.assertTrue(any("yayin_deneme_at = NULL" in s for s in yazilan))

    def test_bulgulu_metin_yayina_gitmez(self):
        aday = {"gonderi_id": 10, "metin": "Bu krem akneyi tedavi eder.", "denetim": "TEMIZ"}
        with patch.object(YAYIN, "psql", return_value=[]):
            sonuc = YAYIN.yayinla(aday, "t", istek=lambda *a, **k: self.fail("gönderildi"))
        self.assertIn("kapıya takıldı", sonuc)

    def test_token_uyarisi_tek_sefer(self):
        giden = []
        durum = {}
        bugun = dt.date(2026, 12, 1)
        self.assertIsNone(YAYIN.token_uyarisi(dt.date(2027, 1, 20), bugun, durum, lambda m, b, h=None: giden.append(m)))
        self.assertIsNotNone(YAYIN.token_uyarisi(dt.date(2026, 12, 6), bugun, durum, lambda m, b, h=None: giden.append(m)))
        self.assertIsNone(YAYIN.token_uyarisi(dt.date(2026, 12, 6), bugun, durum, lambda m, b, h=None: giden.append(m)))
        self.assertEqual(len(giden), 1)

    def test_api_surumu(self):
        with patch.dict(os.environ, {"LINKEDIN_API_VERSION": ""}):
            self.assertEqual(YAYIN.api_surumu(dt.date(2026, 12, 1)), "202610")
            self.assertEqual(YAYIN.api_surumu(dt.date(2027, 1, 15)), "202611")

    def test_gorselli_post_govdesi_ve_yukleme(self):
        g = YAYIN.post_govdesi("urn:li:person:x", "Merhaba", "urn:li:image:1", "konu")
        self.assertEqual(g["content"]["media"]["id"], "urn:li:image:1")
        self.assertNotIn("content", YAYIN.post_govdesi("urn:li:person:x", "Merhaba"))
        dizin = tempfile.TemporaryDirectory()
        self.addCleanup(dizin.cleanup)
        gecici = pathlib.Path(dizin.name) / "g.jpg"
        gecici.write_bytes(b"jpg")
        istek = lambda *a, **k: (200, {}, json.dumps({"value": {"uploadUrl": "https://x/y", "image": "urn:li:image:9"}}))  # noqa: E731
        class Yanit:
            status = 201
            def __enter__(self): return self
            def __exit__(self, *a): return False
        with patch("urllib.request.urlopen", return_value=Yanit()):
            self.assertEqual(YAYIN.gorsel_yukle("urn:li:person:x", "t", gecici, istek), "urn:li:image:9")
        with self.assertRaises(RuntimeError):
            YAYIN.gorsel_yukle("urn:li:person:x", "t", gecici, lambda *a, **k: (403, {}, ""))

    def test_capraz_etiket(self):
        self.assertEqual(lu.capraz_etiket("SAHSI"), "@[L’CARLIÉ](urn:li:organization:145525509)")
        self.assertEqual(lu.capraz_etiket("SIRKET"), "")
        self.assertIn("urn:li:person:abc", lu.capraz_etiket("SIRKET", "urn:li:person:abc"))
        c = YAYIN.post_govdesi("urn:li:person:x", "Gövde (bir).\n\n#dermokozmetik #girişimcilik",
                               etiket=lu.capraz_etiket("SAHSI"))["commentary"]
        self.assertIn("\\(bir\\)", c)                       # gövde kaçışlı
        self.assertIn("\n\n@[L’CARLIÉ](urn:li:organization:145525509)\n\n{hashtag|", c)

    def test_post_govdesi(self):
        g = YAYIN.post_govdesi("urn:li:person:x", "Merhaba (dünya)")
        self.assertEqual(g["visibility"], "PUBLIC")
        self.assertEqual(g["lifecycleState"], "PUBLISHED")
        self.assertEqual(g["commentary"], "Merhaba \\(dünya\\)")

    def test_slot_zamani_ve_bayat(self):
        aday = [{"gonderi_id": 1, "gun": "2026-12-01", "slot": "SABAH", "metin": "x", "denetim": "TEMIZ"},
                {"gonderi_id": 2, "gun": "2026-12-02", "slot": "AKSAM", "metin": "x", "denetim": "TEMIZ"}]
        cevap = iter([[{"son": None}], aday[1:]])
        with patch.object(YAYIN, "psql", side_effect=lambda *a, **k: next(cevap)):
            secilen, bayat = YAYIN.yayin_adayi(dt.datetime(2026, 12, 2, 18, 0))
        self.assertIsNone(secilen)      # AKSAM 18:30'dan önce yayınlanmaz
        self.assertEqual(bayat, [])
        cevap = iter([[{"son": "2026-12-02 17:00:00+03"}], aday[1:]])
        with patch.object(YAYIN, "psql", side_effect=lambda *a, **k: next(cevap)):
            secilen, _ = YAYIN.yayin_adayi(dt.datetime(2026, 12, 2, 18, 40))
        self.assertIsNone(secilen)      # son yayından 3 saat geçmeden ikincisi yok
        cevap = iter([[{"son": None}], aday])
        with patch.object(YAYIN, "psql", side_effect=lambda *a, **k: next(cevap)):
            secilen, bayat = YAYIN.yayin_adayi(dt.datetime(2026, 12, 2, 21, 0))
        self.assertEqual(bayat, [1])    # 36 saati geçen SABAH postu
        self.assertEqual(secilen["gonderi_id"], 2)


if __name__ == "__main__":
    unittest.main()
