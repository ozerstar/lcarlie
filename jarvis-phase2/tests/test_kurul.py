"""Kurul komutu ayrıştırma: yalnız açık çağrı kurulu toplar."""
import unittest

from jarvis import kurul_tartisma as kt


class KurulTetik(unittest.TestCase):
    def test_acik_cagri_yakalanir(self):
        self.assertEqual(kt.tetik("kurul: Meta bütçesini Trendyol'a kaydıralım mı?"),
                         "Meta bütçesini Trendyol'a kaydıralım mı?")
        self.assertEqual(kt.tetik("Tartışın: 11.11 kampanyası uzatılsın mı"),
                         "11.11 kampanyası uzatılsın mı")
        self.assertTrue(kt.tetik("/kurul yeni ürün fiyatı 1200 mü 1400 mü olmalı"))

    def test_siradan_mesaj_kurul_degildir(self):
        for m in ("kurul ne zaman toplanıyor", "meta reklamları ne oldu",
                  "yönetim kurulu toplantısı yarın", "kurul sonucu", "kurul: kısa"):
            self.assertIsNone(kt.tetik(m), m)

    def test_sonuc_sorusu(self):
        self.assertTrue(kt.sonuc_sorusu_mu("kurul sonucu"))
        self.assertTrue(kt.sonuc_sorusu_mu("Kurul ne dedi?"))
        self.assertFalse(kt.sonuc_sorusu_mu("kurul: sonuç nedir diye tartışın lütfen"))


if __name__ == "__main__":
    unittest.main()
