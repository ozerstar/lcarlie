"""Mail robotu gurultu kurallari: onemli mail elenmemeli, bulten elenmeli."""
import importlib.util
from pathlib import Path

_yol = Path(__file__).resolve().parents[1] / "scripts" / "eposta-analiz.py"
_sp = importlib.util.spec_from_file_location("eposta_analiz", _yol)
ea = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(ea)


def test_bulten_ve_geri_donen_elenir():
    assert ea.gurultu_mu("no-reply@info.n11.com", "Mağaza Günlük Satış Durumu")
    assert ea.gurultu_mu("posta@i.n11.com", "Erken Ödeme Ayrıcalığıyla Nakit Akışınızı Hızlandırın!")
    assert ea.gurultu_mu("mailer-daemon@yandex.ru", "Undelivered Mail Returned to Sender")


def test_onemli_mail_elenmez():
    assert ea.gurultu_mu("posta@i.n11.com", "Ürün Güvenliği Taksonomi Belgesi Hakkında") is None
    assert ea.gurultu_mu("bilgi@enews.beymen.com", "Beymen Partner Başvuru Sonucu!") is None
    assert ea.gurultu_mu("support@atonstore.com", "Re: L’CARLIÉ | UAE enquiry") is None
    assert ea.gurultu_mu("noreply@business-updates.facebook.com", "Reklamınız reddedildi") is None


def test_robot_uyarisi_ayrilir():
    assert ea.robot_mu("info@lcarlie.com.tr", "Meta reklam uyarısı · 23.11 00:12")
    assert ea.robot_mu("info@lcarlie.com.tr", "Sunucu faturası ödenmedi: Keyubu #1")
    assert not ea.robot_mu("info@lcarlie.com.tr", "Re: Entegrasyon API")
