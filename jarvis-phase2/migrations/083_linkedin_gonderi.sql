-- LINKEDIN GÜNLÜK POST HATTI (01.12.2026)
--
-- Sahip: kendi ŞAHSİ LinkedIn hesabı için günde 2 post (sabah ~08:30,
-- akşam ~18:30); şirket sayfası için günde 1 (öğlen ~12:30, varsayılan
-- kapalı). Eksenler dönüşümlü: KURUCU / MARKA / B2B. Yayından önce
-- WhatsApp onayı; onaylanan post resmî LinkedIn API'si ile yayınlanır.
--
-- 🔴 (gun, slot, hesap) TEKİL: zamanlayıcı iki kez koşarsa aynı slota ikinci
--    post yazılmaz. hesap = SAHSI (Özer Yıldız) | SIRKET (L'CARLIÉ şirket
--    sayfası; sahip ek isteği 01.12.2026, öğlen 12:30, varsayılan KAPALI).
-- 🔴 linkedin_urn TEKİL ve YAYINLANDI ancak urn ile: yayın betiği urn'ü dolu
--    satırı bir daha göndermez (tekrar yayına karşı).
-- 🔴 BULGULU post onaya da yayına da gidemez (şema düzeyinde).
--
-- Geri alma: migrations/rollback/083_linkedin_gonderi_ROLLBACK.sql

BEGIN;

CREATE TABLE IF NOT EXISTS core.linkedin_gonderi (
  gonderi_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  gun             date NOT NULL,
  slot            text NOT NULL,
  hesap           text NOT NULL DEFAULT 'SAHSI',
  eksen           text NOT NULL,
  konu            text NOT NULL,
  urun_slug       text,
  metin           text NOT NULL,
  karakter        integer,
  hashtagler      text[] NOT NULL DEFAULT '{}',
  kanit           text,
  denetim         text NOT NULL,
  denetim_notu    text,
  bicim_notu      text,
  uzman_karari    text,
  uzman_notu      text,
  durum           text NOT NULL DEFAULT 'TASLAK',
  onay_modu       text NOT NULL DEFAULT 'whatsapp',
  gorev_id        bigint,
  oneri_id        bigint,
  linkedin_urn    text,
  hata            text,
  modeller        text,
  yayin_deneme_sayisi smallint NOT NULL DEFAULT 0,
  uretim_at       timestamptz NOT NULL DEFAULT now(),
  onay_at         timestamptz,
  yayin_deneme_at timestamptz,
  yayin_at        timestamptz,
  guncelleme_at   timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT linkedin_gonderi_gun_slot_hesap_uq UNIQUE (gun, slot, hesap),
  CONSTRAINT linkedin_slot_ck CHECK (slot IN ('SABAH', 'OGLEN', 'AKSAM')),
  CONSTRAINT linkedin_hesap_ck CHECK (hesap IN ('SAHSI', 'SIRKET')),
  CONSTRAINT linkedin_eksen_ck CHECK (eksen IN ('KURUCU', 'MARKA', 'B2B')),
  CONSTRAINT linkedin_denetim_ck CHECK (denetim IN ('TEMIZ', 'BULGULU')),
  CONSTRAINT linkedin_durum_ck CHECK (durum IN
    ('TASLAK', 'ONAY_BEKLIYOR', 'ONAYLANDI', 'REDDEDILDI', 'YAYINLANDI', 'HATA')),
  CONSTRAINT linkedin_onay_modu_ck CHECK (onay_modu IN ('whatsapp', 'otomatik')),
  CONSTRAINT linkedin_uzman_ck CHECK (uzman_karari IS NULL
    OR uzman_karari IN ('GECER', 'DUZELT', 'INCELENMEDI')),
  CONSTRAINT linkedin_temiz_ck CHECK (denetim = 'TEMIZ'
    OR durum IN ('TASLAK', 'REDDEDILDI', 'HATA')),
  CONSTRAINT linkedin_yayin_ck CHECK (durum <> 'YAYINLANDI'
    OR (linkedin_urn IS NOT NULL AND yayin_at IS NOT NULL)),
  CONSTRAINT linkedin_metin_ck CHECK (length(metin) BETWEEN 1 AND 3000)
);

-- İlk sürümü (hesapsız) uygulanmış veritabanı için yükseltme: idempotent.
ALTER TABLE core.linkedin_gonderi ADD COLUMN IF NOT EXISTS hesap text NOT NULL DEFAULT 'SAHSI';
ALTER TABLE core.linkedin_gonderi DROP CONSTRAINT IF EXISTS linkedin_gonderi_gun_slot_uq;
ALTER TABLE core.linkedin_gonderi DROP CONSTRAINT IF EXISTS linkedin_gonderi_gun_slot_hesap_uq;
ALTER TABLE core.linkedin_gonderi ADD CONSTRAINT linkedin_gonderi_gun_slot_hesap_uq UNIQUE (gun, slot, hesap);
ALTER TABLE core.linkedin_gonderi DROP CONSTRAINT IF EXISTS linkedin_slot_ck;
ALTER TABLE core.linkedin_gonderi ADD CONSTRAINT linkedin_slot_ck CHECK (slot IN ('SABAH', 'OGLEN', 'AKSAM'));
ALTER TABLE core.linkedin_gonderi DROP CONSTRAINT IF EXISTS linkedin_hesap_ck;
ALTER TABLE core.linkedin_gonderi ADD CONSTRAINT linkedin_hesap_ck CHECK (hesap IN ('SAHSI', 'SIRKET'));

CREATE UNIQUE INDEX IF NOT EXISTS linkedin_gonderi_urn_uq
  ON core.linkedin_gonderi (linkedin_urn) WHERE linkedin_urn IS NOT NULL;
CREATE INDEX IF NOT EXISTS linkedin_gonderi_durum_ix
  ON core.linkedin_gonderi (durum, gun);

-- Model kademesi: metin sahibin adıyla herkese açık yayına gidiyor.
INSERT INTO core.model_kademe (is_anahtari, kademe, gerekce, risk, atayan) VALUES
  ('linkedin_gunluk', 'muhakeme',
   'Sahibin şahsi LinkedIn postu: onaydan sonra sahibin adıyla herkese açık yayınlanıyor.',
   'MUSTERIYE', 'sahip-01.12.2026')
ON CONFLICT (is_anahtari) DO NOTHING;

-- Company Memory (ai_reader) yalnız KARAR sütunlarını okur. Metin, kanıt,
-- notlar ve hata BİLEREK kapalı.
GRANT SELECT (gonderi_id, gun, slot, hesap, eksen, konu, urun_slug, denetim,
              uzman_karari, durum, onay_modu, oneri_id, linkedin_urn,
              uretim_at, onay_at, yayin_at)
  ON core.linkedin_gonderi TO ai_reader;

COMMIT;
