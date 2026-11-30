"""Mizan-27B -- Turk hukuku karar modeli, ekibin hukuk on taramasi.

Model indirilmez, kurulmaz: Hugging Face Space'in herkese acik `/karar`
ucu (gradio REST, iki adim: POST -> event_id, GET -> SSE) cagrilir.
Anahtar gerekmez. Sahip karari 28.11.2026; bkz. knowledge/14-hukuk-kaynaklari.

🔴 ON TARAMADIR, HUKUKI GORUS DEGIL. Kanit ozeti bu cumleyle baslar ve
   ekip cevabinda da oyle kalir. Lisans CC BY-NC 4.0: yalniz sirket ici;
   musteriye giden bir cevaba veya urune gomulmez.
🔴 KISISEL VERI GITMEZ. Olay metni 3. tarafa (Hugging Face) gider; e-posta,
   telefon, T.C. kimlik no ve IBAN gondermeden once silinir (KVKK).
🔴 KOTA. Girissiz ZeroGPU kotasi sunucu IP'si basina gunde birkac
   cagridir (30.11.2026 olculdu: 5. cagrida "exceeded your ZeroGPU runs
   limit"). HF_TOKEN ortam degiskeni varsa Bearer ile gider ve kota hesaba
   yazilir. Kota dolunca kanit "kota doldu" der; sonuc uydurulmaz.
🔴 OZEL SORU GONDERILMEZ. questions_json dolu gidince Space hazir 6 soruyu
   DEGIL yalniz ozel soruyu cevapliyor (olculdu); her ek cagri kotadan yer.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request

SPACE = "https://alicankiraz0-mizan-27b-turkish-legal-decision-model.hf.space/gradio_api"
SAYFA = "https://huggingface.co/spaces/AlicanKiraz0/Mizan-27B-Turkish-Legal-Decision-Model"
ZAMAN_ASIMI = 60

# Hukuk birimi: YAYIN (yayin_hukuk), TASARIM (tasarim_mevzuat),
# REGULATORY (iddia_envanteri). Diger birimlerde yalniz hukuki soruda calisir.
HUKUK_BIRIMLERI = ("REGULATORY",)
_HUKUKI = re.compile(
    r"\b(hukuk\w*|kanun\w*|mevzuat\w*|yasa\w*|yasal\w*|dava\w*|sözleşme\w*|kvkk\w*"
    r"|ihtar\w*|tazminat\w*|şikay\w*|şikây\w*|mahkeme\w*|hakem\w*|avukat\w*"
    r"|yönetmeli\w*|reklam kurulu\w*|ceza\w*|iade\w*|cayma\w*|ayıp\w*|tescil\w*"
    r"|marka ihlal\w*|telif\w*|iddia\w*)",
    re.IGNORECASE)

ETIKET = {
    "hukuk_alani": ("Hukuk alanı", {
        "is_hukuku": "iş hukuku", "kira": "kira", "borclar_sozlesme": "borçlar/sözleşme",
        "ticaret_sirketler": "ticaret/şirketler", "tuketici_eticaret": "tüketici/e-ticaret",
        "kvkk_bilisim": "KVKK/bilişim", "aile": "aile", "miras": "miras",
        "esya_gayrimenkul": "eşya/gayrimenkul", "ceza": "ceza", "idare_vergi": "idare/vergi",
        "icra_iflas": "icra-iflas", "usul": "usul", "diger": "diğer"}),
    "temel_mevzuat": ("Temel mevzuat", {
        "tbk": "TBK", "tmk": "TMK", "ttk": "TTK", "is_k": "İş Kanunu", "hmk": "HMK",
        "iik": "İİK", "tck_cmk": "TCK/CMK", "iyuk_idare": "İYUK/idare", "kvkk": "KVKK",
        "tkhk_etdhk": "6502 TKHK / 6563 ETDHK", "vergi": "vergi mevzuatı",
        "anayasa_aihs": "Anayasa/AİHS", "diger": "diğer"}),
    "yargi_yolu": ("Yargı yolu", {
        "adli_hukuk": "adli yargı (hukuk mahkemesi)",
        "is_mahkemesi_arabuluculuk": "iş mahkemesi/arabuluculuk",
        "ceza_sikayet": "savcılığa şikâyet", "idari_yargi": "idari yargı",
        "icra_takibi": "icra takibi",
        "idari_basvuru_kurul": "idari başvuru/kurul (hakem heyeti, kurul vb.)",
        "sozlesme_ici_cozum": "sözleşme içi çözüm"}),
    "talep_sonucu": ("Talep sonucu", {
        "yerinde": "yerinde", "kismen": "kısmen yerinde", "yerinde_degil": "yerinde değil"}),
}
_KARMASIKLIK = ("basit", "orta", "karmaşık")

_ONBELLEK: dict[str, tuple[float, dict]] = {}
_ONBELLEK_SURE = 6 * 3600


def anonimlestir(metin: str) -> str:
    """Olay metninden kisisel veriyi siler; Hugging Face'e bu metin gider."""
    m = metin or ""
    m = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[e-posta]", m)
    m = re.sub(r"\bTR\s?\d{2}(?:\s?\d{4}){5}\s?\d{0,2}\b", "[IBAN]", m, flags=re.I)
    m = re.sub(r"\b[1-9]\d{10}\b", "[kimlik no]", m)
    m = re.sub(r"(?:\+?90[\s-]?)?\(?0?5\d{2}\)?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}\b", "[telefon]", m)
    return " ".join(m.split())


def hukuki_mi(soru: str) -> bool:
    return bool(_HUKUKI.search(soru or ""))


def _istek(url: str, veri: bytes | None = None, sure: float = ZAMAN_ASIMI) -> bytes:
    basliklar = {"Content-Type": "application/json", "User-Agent": "lcarlie-jarvis/mizan"}
    if os.environ.get("HF_TOKEN"):
        basliklar["Authorization"] = "Bearer " + os.environ["HF_TOKEN"]
    req = urllib.request.Request(url, data=veri, headers=basliklar)
    with urllib.request.urlopen(req, timeout=sure) as cevap:
        return cevap.read()


def karar(olay: str, ozel: dict | None = None) -> dict:
    """Ham DecisionResponse. Hata olursa {'hata': ...} doner, istisna atmaz."""
    olay = anonimlestir(olay)[:4000]
    if len(olay) < 20:
        return {"hata": "Olay metni çok kısa."}
    sorular = json.dumps(ozel, ensure_ascii=False) if ozel else ""
    anahtar = olay + "\x00" + sorular
    simdi = time.time()
    if anahtar in _ONBELLEK and simdi - _ONBELLEK[anahtar][0] < _ONBELLEK_SURE:
        return _ONBELLEK[anahtar][1]
    try:
        govde = json.dumps({"data": [olay, sorular]}).encode()
        olay_id = json.loads(_istek(SPACE + "/call/karar", govde, 20))["event_id"]
        akis = _istek(f"{SPACE}/call/karar/{olay_id}").decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return {"hata": f"Mizan'a ulaşılamadı ({type(exc).__name__})."}
    olay_turu, sonuc, hata = "", None, ""
    for satir in akis.splitlines():
        if satir.startswith("event:"):
            olay_turu = satir[6:].strip()
        elif satir.startswith("data:"):
            try:
                veri = json.loads(satir[5:])
            except ValueError:
                continue
            if olay_turu == "complete" and isinstance(veri, list) and veri:
                sonuc = veri[0]
            elif olay_turu == "error":
                hata = str((veri or {}).get("error") if isinstance(veri, dict) else veri)
    if not isinstance(sonuc, dict) or not sonuc.get("answers"):
        if "ZeroGPU" in hata or "quota" in hata.lower():
            return {"hata": "Mizan günlük ücretsiz kotası doldu.", "kota": True}
        return {"hata": "Mizan sonuç vermedi."}
    _ONBELLEK[anahtar] = (simdi, sonuc)
    return sonuc


def ozet(sonuc: dict) -> str:
    """DecisionResponse -> tek satirlik Turkce ozet (kanit icin)."""
    if sonuc.get("hata"):
        return ""
    cevaplar = sonuc.get("answers") or {}
    parcalar = []
    for ad, (baslik, sozluk) in ETIKET.items():
        c = cevaplar.get(ad) or {}
        if c.get("choice"):
            parcalar.append(f"{baslik}: {sozluk.get(c['choice'], c['choice'])} "
                            f"(%{round(100 * float(c.get('confidence') or 0))})")
    sure = (cevaplar.get("sure_sorunu") or {}).get("noul")
    if sure is not None:
        parcalar.append(f"Süre/zamanaşımı sorunu olasılığı: %{round(100 * float(sure))}")
    olasilik = (cevaplar.get("karmasiklik") or {}).get("probabilities") or []
    if len(olasilik) == 3:
        parcalar.append("Karmaşıklık: " + _KARMASIKLIK[max(range(3), key=olasilik.__getitem__)])
    return "; ".join(parcalar)


def kanit(soru: str, kod: str = "") -> dict | None:
    """Ekip kanit yiginina girecek parca; calismazsa None."""
    if kod not in HUKUK_BIRIMLERI and not hukuki_mi(soru):
        return None
    sonuc = karar(soru)
    if sonuc.get("kota"):
        return {"ref": "mizan:kota",
                "summary": ("MİZAN-27B hukuk ön taraması bugün yapılamadı: ücretsiz "
                            "kota doldu. Hukuki soruyu mevzuat.gov.tr ile kendin teyit et.")}
    metin = ozet(sonuc)
    if not metin:
        return None
    return {"ref": "mizan:on-tarama",
            "summary": ("MİZAN-27B HUKUK ÖN TARAMASI (dış model, hukuki görüş değil; "
                        "doğruluğu bağımsız doğrulanmadı, sonuç mevzuat.gov.tr/Yargıtay "
                        "ile teyit edilir, kritik işte avukat şart): " + metin)}
