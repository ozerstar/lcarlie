"""09.12.2026 sahip: görsel amaçsız üretilmez; ne için üretildiği Jarvis'te yazar."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis import tarayici


class GorselAmacKapisi(unittest.TestCase):
    def test_amacsiz_gorsel_kuyruga_girmez(self):
        for amac in (None, "", "   ", "kisa"):
            with self.subTest(amac=amac):
                with mock.patch.object(tarayici, "_psql") as psql, \
                     self.assertRaises(tarayici.TarayiciHatasi):
                    tarayici.enqueue_browser_task(
                        "Mermer zemin üzerinde okaliptüs dalı, yumuşak ışık", "chatgpt_image", amac=amac)
                psql.assert_not_called()

    def test_amac_veritabanina_gider(self):
        with mock.patch.object(tarayici, "_psql", return_value=["42"]) as psql, \
             mock.patch("jarvis.gorsel_tercih.kacinilacaklar_metni", return_value=""):
            r = tarayici.enqueue_browser_task(
                "Mermer zemin üzerinde okaliptüs dalı, yumuşak ışık", "chatgpt_image",
                amac="  Blog yazısı kapak   görseli: Kış bakımı  ")
        self.assertEqual(r["is_id"], 42)
        self.assertIn(":'amac'", psql.call_args.args[0])
        self.assertEqual(psql.call_args.kwargs["degiskenler"]["amac"],
                         "Blog yazısı kapak görseli: Kış bakımı")

    def test_metin_isinde_amac_zorunlu_degil(self):
        with mock.patch.object(tarayici, "_psql", return_value=["7"]) as psql:
            tarayici.enqueue_browser_task("yeterince uzun bir soru metni", "claude_chat")
        self.assertEqual(psql.call_args.kwargs["degiskenler"]["amac"], "")


class OnayKartiAmaci(unittest.TestCase):
    def setUp(self):
        import sys
        kok = Path(__file__).resolve().parents[1] / "webconsole"
        if str(kok) not in sys.path:
            sys.path.insert(0, str(kok))
        import gorsel_onay
        self.go = gorsel_onay
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.dizin = Path(self._t.name)

    def _kayit(self, is_id, **ek):
        slug = "tarayici-%d" % is_id
        (self.dizin / ("%s-dosyalar" % slug)).mkdir()
        (self.dizin / ("%s-dosyalar" % slug) / "gorsel-1.png").write_bytes(b"x" * 10)
        (self.dizin / ("%s.json" % slug)).write_text(json.dumps(dict(
            {"is_id": is_id, "slug": slug, "hedef": "chatgpt_image", "dosyalar": ["gorsel-1.png"],
             "istem": "ham istem"}, **ek)), encoding="utf-8")

    def test_kartta_amac_isteyen_tarih_yazar(self):
        self._kayit(5, amac="Instagram gönderisi #12 · hydravie · ürün tanıtımı: Nem",
                    isteyen="tasarim-departmani", olusturuldu="2026-12-09T01:29:26+03:00")
        aday = next(iter(self.go._adaylar(self.dizin, self.dizin / "yok").values()))
        self.assertEqual(aday["baslik"], "Instagram gönderisi #12 · hydravie · ürün tanıtımı: Nem")
        self.assertEqual(aday["isteyen"], "Tasarım departmanı")
        self.assertEqual(aday["tarih"], "09.12.2026 01:29")
        self.assertEqual(aday["is_no"], 5)

    def test_eski_kayit_amacsiz_bos_gorunmez(self):
        self._kayit(6, isteyen="panel:ozer")
        aday = next(iter(self.go._adaylar(self.dizin, self.dizin / "yok").values()))
        self.assertIn("eski kayıt", aday["baslik"])
        self.assertEqual(aday["isteyen"], "Panelden ozer")
        self.assertRegex(aday["tarih"], r"^\d\d\.\d\d\.\d{4} \d\d:\d\d$")


if __name__ == "__main__":
    unittest.main()
