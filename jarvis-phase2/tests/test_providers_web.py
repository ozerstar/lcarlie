"""Tarayıcı (ChatGPT/Claude web) sağlayıcıları: zincir sırası, cevap ayıklama, susmama."""
import os
import unittest
from unittest import mock

from jarvis import providers as p
from jarvis import tarayici


def _sahte(sonuc_metin="x", durum="BITTI", yas=5.0, sirada=0):
    return mock.patch.multiple(
        tarayici,
        nabiz=lambda: {"durum": "TAZE", "yas_s": yas},
        sayim=lambda: {"sayilar": {"BEKLIYOR": sirada}},
        enqueue_browser_task=lambda *a, **k: {"is_id": 7},
        isi_sonucu=lambda i: {"durum": durum, "sonuc_metin": sonuc_metin, "hata": "h"},
        _psql=lambda *a, **k: [],
    )


class WebSaglayici(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"JARVIS_WEB_YOKLAMA_S": "0", "JARVIS_WEB_MODEL": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_zincirin_basi_web(self):
        self.assertEqual(p.KADEME["hizli"][:2], ("chatgpt_web", "claude_web"))
        self.assertEqual(p.KADEME["muhakeme"][:2], ("claude_web", "chatgpt_web"))
        self.assertNotEqual(p.KADEME["hizli"][0], "gemini")

    def test_cevap_isaretler_arasindan_okunur(self):
        ham = "Claude yanıt verdi:\n%s\n{\"a\": 1}\n%s\nşimdi" % (p.WEB_BAS, p.WEB_SON)
        with _sahte(ham):
            r = p.generate([{"role": "user", "content": "soru"}], env={}, kademe="hizli")
        self.assertEqual(r["text"], '{"a": 1}')
        self.assertIn(r["provider"], ("chatgpt_web", "claude_web", "gemini_web"))  # 08.12: web sırası paylaştırılıyor

    def test_yarim_cevap_kabul_edilmez(self):
        with _sahte("%s\nyarım" % p.WEB_BAS):
            with self.assertRaises(p.NoProvider):
                p.generate([{"role": "user", "content": "soru"}], env={}, kademe="hizli")

    def test_pc_kapaliyken_api_yedegine_iner(self):
        with _sahte(yas=99999), mock.patch.object(p, "_openai_style", lambda *a, **k: ("yedek", "stop", 1, 1)):
            r = p.generate([{"role": "user", "content": "soru"}], env={"OPENROUTER_API_KEY": "k" * 10}, kademe="hizli")
        self.assertEqual((r["text"], r["provider"]), ("yedek", "openrouter"))

    def test_canli_surecte_web_atlanir(self):
        os.environ["JARVIS_WEB_MODEL"] = "0"
        with _sahte("%s\nweb\n%s" % (p.WEB_BAS, p.WEB_SON)), \
                mock.patch.object(p, "_openai_style", lambda *a, **k: ("api", "stop", 1, 1)):
            r = p.generate([{"role": "user", "content": "soru"}], env={"OPENROUTER_API_KEY": "k" * 10}, kademe="hizli")
        self.assertEqual(r["provider"], "openrouter")

    def test_uzun_istem_claude_webe_gitmez(self):
        with _sahte():
            with self.assertRaises(p.WebKullanilamaz):
                p._tarayici_web("claude_chat", [{"role": "user", "content": "a" * 8000}], 100)

    def test_sistem_ve_bicim_talimati_isteme_girer(self):
        i = p._web_istem([{"role": "system", "content": "kural"}, {"role": "user", "content": "soru"}])
        self.assertTrue(i.startswith("[YENI_SOHBET] "))
        self.assertIn("kural", i)
        self.assertIn(p.WEB_SON, i)


if __name__ == "__main__":
    unittest.main()
