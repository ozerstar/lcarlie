"""İş üretici yönlendiricisi: yerel model YOK, sıra Chrome web modelleri.

01.12.2026 sahip: "yerel modeli kaldır, GPT üzerinden ilerlesin." Sıra
ChatGPT web -> Claude web -> Gemini web -> OpenRouter; ücretli API yalnız
IS_URETICI_UCRETLI=true ise ve hepsi düşerse.
"""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import yerel_model  # noqa: E402


def _saglayici(ad, cevap=None, hata=None, web=True):
    def cagir(key, model, mesajlar, butce):
        if hata:
            raise RuntimeError(hata)
        return cevap, "stop", None, None
    return SimpleNamespace(name=ad, web=web, env_key="" if web else ad.upper() + "_KEY",
                           default_model=ad + "-model", call=cagir)


class SahteSaglayicilar:
    def __init__(self, *saglayicilar):
        self.PROVIDERS = list(saglayicilar)
        self.cagri = None

    def load_env(self):
        return {"OPENROUTER_KEY": "x"}

    def mask(self, s):
        return s

    def _record_usage(self, *a, **kw):
        pass

    def generate(self, mesajlar, **kw):
        self.cagri = kw
        return {"text": "{}", "provider": "ucretli-zincir"}


def calistir(prov, ucretli="false"):
    with patch.dict(os.environ, {"IS_URETICI_UCRETLI": ucretli}):
        return yerel_model.yonlendirici(prov)([{"role": "user", "content": "x"}],
                                              is_anahtari="rakip-sentez")


class WebSirasiTesti(unittest.TestCase):
    def test_chatgpt_web_once_cevap_verir(self):
        prov = SahteSaglayicilar(_saglayici("chatgpt_web", "gpt"), _saglayici("claude_web", "claude"))
        self.assertEqual(calistir(prov)["provider"], "chatgpt_web")

    def test_dusen_web_sonrakine_gecer_gemini_ucuncu(self):
        prov = SahteSaglayicilar(_saglayici("chatgpt_web", hata="kuyruk dolu"),
                                 _saglayici("claude_web", hata="sinir"),
                                 _saglayici("gemini_web", "gemini"))
        sonuc = calistir(prov)
        self.assertEqual(sonuc["provider"], "gemini_web")
        self.assertEqual(sonuc["text"], "gemini")

    def test_hepsi_duserse_ucretli_kapaliyken_api_ye_gitmez(self):
        prov = SahteSaglayicilar(_saglayici("chatgpt_web", hata="x"), _saglayici("gemini_web", hata="y"))
        with self.assertRaises(RuntimeError):
            calistir(prov, "false")
        self.assertIsNone(prov.cagri)

    def test_hepsi_duserse_ucretli_aciksa_hizli_kademeye_gider(self):
        prov = SahteSaglayicilar(_saglayici("chatgpt_web", hata="x"))
        sonuc = calistir(prov, "true")
        self.assertEqual(sonuc["provider"], "ucretli-zincir")
        self.assertEqual(prov.cagri["kademe"], "hizli")

    def test_yerel_model_sirada_yok(self):
        prov = SahteSaglayicilar(_saglayici("chatgpt_web", "gpt"))
        with patch.object(yerel_model, "_llama", side_effect=AssertionError("yerel model çağrıldı")):
            self.assertEqual(calistir(prov)["provider"], "chatgpt_web")


if __name__ == "__main__":
    unittest.main()
