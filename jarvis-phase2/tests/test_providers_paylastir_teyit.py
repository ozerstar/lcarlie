"""08.12.2026: web sağlayıcılarına paylaştırma + kontrollü işlerde çapraz teyit."""
import os
import unittest
from unittest import mock

from jarvis import providers as p


def _ad(sira):
    return [x.name for x in sira]


class Paylastirma(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"JARVIS_WEB_MODEL": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("JARVIS_SUREC_SAGLAYICILARI", None)
        os.environ.pop("JARVIS_WEB_PAYLASTIR", None)

    def test_kisa_istem_uc_siteye_de_dagilir(self):
        sira = p._kademe_sirasi("hizli")
        ilkler = {p._web_paylastir(sira, [{"role": "user", "content": "kısa"}])[0].name
                  for _ in range(200)}
        self.assertEqual(ilkler, {"chatgpt_web", "claude_web", "gemini_web"})

    def test_api_saglayicilarinin_yeri_ve_sirasi_degismez(self):
        sira = p._kademe_sirasi("muhakeme")
        yeni = p._web_paylastir(sira, [{"role": "user", "content": "kısa"}])
        self.assertEqual(sorted(_ad(yeni[:3])), sorted(_ad(sira[:3])))
        self.assertEqual(_ad(yeni[3:]), _ad(sira[3:]))

    def test_uzun_istemde_claude_sona_kalir(self):
        uzun = [{"role": "user", "content": "x" * 9000}]
        for _ in range(50):
            yeni = p._web_paylastir(p._kademe_sirasi("hizli"), uzun)
            self.assertEqual(yeni[2].name, "claude_web")

    def test_sabitlenmis_surecte_sira_korunur(self):
        os.environ["JARVIS_SUREC_SAGLAYICILARI"] = "claude_web,chatgpt_web,gemini_web"
        self.addCleanup(os.environ.pop, "JARVIS_SUREC_SAGLAYICILARI", None)
        sira = p._kademe_sirasi("hizli")
        for _ in range(30):
            self.assertEqual(_ad(p._web_paylastir(sira, [{"role": "user", "content": "k"}])),
                             ["claude_web", "chatgpt_web", "gemini_web"])


def _sahte_zincir(denetim_cevabi):
    """Her çağrıda sıranın ilk sağlayıcısı cevap verir; çağrılar kaydedilir."""
    cagrilar = []

    def zincir(messages, max_tokens, cfg, kademe, is_anahtari, sira):
        ilk = sira[0].name
        denetim = messages and messages[0].get("content") == p.TEYIT_SISTEM
        cagrilar.append(("denetim" if denetim else "uretim", ilk, _ad(sira)))
        metin = denetim_cevabi if denetim else "cevap-%s" % ilk
        return {"text": metin, "provider": ilk, "model": ilk}
    return zincir, cagrilar


class Teyit(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"JARVIS_WEB_MODEL": "1", "JARVIS_WEB_PAYLASTIR": "0"})
        self.env.start()
        self.addCleanup(self.env.stop)
        for k in ("JARVIS_SUREC_SAGLAYICILARI", "JARVIS_TEYIT"):
            os.environ.pop(k, None)

    def test_muhakemede_baska_aile_denetler_ve_onaylar(self):
        z, c = _sahte_zincir('{"onay": true, "sorunlar": []}')
        with mock.patch.object(p, "_zincir", z):
            r = p.generate([{"role": "user", "content": "soru"}], env={}, kademe="muhakeme")
        self.assertEqual(r["text"], "cevap-claude_web")
        self.assertEqual(r["teyit"]["durum"], "ONAYLANDI")
        self.assertEqual(r["teyit"]["denetci"], "chatgpt_web")
        # denetçi sırasında üreticinin ailesi yok
        self.assertNotIn("claude", c[1][2])
        self.assertNotIn("claude_web", c[1][2])

    def test_ret_gelirse_ucuncu_aile_duzeltir(self):
        z, c = _sahte_zincir('{"onay": false, "sorunlar": ["rakam uydurulmuş"]}')
        with mock.patch.object(p, "_zincir", z):
            r = p.generate([{"role": "user", "content": "soru"}], env={}, kademe="muhakeme")
        self.assertEqual(r["teyit"]["durum"], "DUZELTILDI")
        self.assertEqual(r["teyit"]["sorunlar"], ["rakam uydurulmuş"])
        self.assertEqual(r["provider"], "gemini_web")       # ne claude ne gpt
        self.assertEqual([x[0] for x in c], ["uretim", "denetim", "uretim"])

    def test_okunamayan_denetim_cevabi_bozmaz(self):
        z, _ = _sahte_zincir("bilmiyorum")
        with mock.patch.object(p, "_zincir", z):
            r = p.generate([{"role": "user", "content": "soru"}], env={}, kademe="muhakeme")
        self.assertEqual(r["text"], "cevap-claude_web")
        self.assertEqual(r["teyit"]["durum"], "DENETIM_OKUNAMADI")

    def test_denetci_yoksa_cevap_yine_doner(self):
        def zincir(messages, max_tokens, cfg, kademe, is_anahtari, sira):
            if messages[0].get("content") == p.TEYIT_SISTEM:
                raise p.NoProvider("yok")
            return {"text": "cevap", "provider": "claude_web", "model": "m"}
        with mock.patch.object(p, "_zincir", zincir):
            r = p.generate([{"role": "user", "content": "soru"}], env={}, kademe="muhakeme")
        self.assertEqual(r["teyit"]["durum"], "DENETCI_YOK")

    def test_hizli_kademede_teyit_yok(self):
        z, c = _sahte_zincir('{"onay": true}')
        with mock.patch.object(p, "_zincir", z):
            r = p.generate([{"role": "user", "content": "soru"}], env={}, kademe="hizli")
        self.assertNotIn("teyit", r)
        self.assertEqual(len(c), 1)

    def test_canli_surecte_ve_panel_sohbetinde_teyit_yok(self):
        os.environ["JARVIS_WEB_MODEL"] = "0"
        self.assertFalse(p._teyit_varsayilan("muhakeme"))
        os.environ["JARVIS_WEB_MODEL"] = "1"
        os.environ["JARVIS_SUREC_SAGLAYICILARI"] = "claude_web"
        self.addCleanup(os.environ.pop, "JARVIS_SUREC_SAGLAYICILARI", None)
        self.assertFalse(p._teyit_varsayilan("muhakeme"))

    def test_teyit_elle_acilip_kapanir(self):
        os.environ["JARVIS_TEYIT"] = "1"
        self.addCleanup(os.environ.pop, "JARVIS_TEYIT", None)
        self.assertTrue(p._teyit_varsayilan("hizli"))
        os.environ["JARVIS_TEYIT"] = "0"
        self.assertFalse(p._teyit_varsayilan("muhakeme"))


if __name__ == "__main__":
    unittest.main()
