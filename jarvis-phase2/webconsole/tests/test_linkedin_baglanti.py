import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import linkedin_baglanti as lb  # noqa: E402


class LinkedinBaglantiTests(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        yama = patch.object(lb, "DIZIN", Path(gecici.name) / "linkedin-baglanti")
        yama.start()
        self.addCleanup(yama.stop)

    def test_sir_kaydedilir_durumda_donmez(self):
        lb.istemci_kaydet("77i7hul7e03sja", "gizli-sir-123456")
        d = lb.durum()
        self.assertTrue(d["sahsi"]["sir_var"])
        self.assertFalse(d["sirket"]["sir_var"])
        self.assertNotIn("gizli-sir-123456", json.dumps(d))
        self.assertEqual(os.stat(lb.DIZIN / "app.env").st_mode & 0o777, 0o600)

    def test_baslat_sirsiz_reddedilir_ve_adres_kapsamli(self):
        with self.assertRaises(lb.LinkedinHatasi):
            lb.baslat("SAHSI")
        lb.istemci_kaydet("77i7hul7e03sja", "gizli-sir-123456")
        self.assertIn("w_member_social", lb.baslat("SAHSI"))

    def test_callback_state_tek_kullanimlik_ve_suresi_var(self):
        lb.istemci_kaydet("77i7hul7e03sja", "gizli-sir-123456")
        lb.baslat("SAHSI")
        kayit = json.loads((lb.DIZIN / "oauth-state.json").read_text())
        with self.assertRaises(lb.LinkedinHatasi):
            lb.callback("kod", "yanlis")
        with self.assertRaises(lb.LinkedinHatasi):   # ilk denemede silindi
            lb.callback("kod", kayit["state"])
        lb.baslat("SAHSI")
        kayit = json.loads((lb.DIZIN / "oauth-state.json").read_text())
        kayit["zaman"] = time.time() - 3600
        (lb.DIZIN / "oauth-state.json").write_text(json.dumps(kayit))
        with self.assertRaises(lb.LinkedinHatasi):
            lb.callback("kod", kayit["state"])

    def test_sirket_ayri_uygulama_dosyasi(self):
        lb.istemci_kaydet("77clxs2u7uh7ly", "sirket-sir-123456", "SIRKET")
        self.assertTrue((lb.DIZIN / "app-sirket.env").exists())
        self.assertFalse((lb.DIZIN / "app.env").exists())
        self.assertIn("client_id=77clxs2u7uh7ly", lb.baslat("SIRKET"))
        with self.assertRaises(lb.LinkedinHatasi):
            lb.baslat("SAHSI")
