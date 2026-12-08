-- 09.12.2026 sahip: "gorselleri rastgele kafaya gore uretmesinler; ne icin
-- uretildigi ve tarihi Jarvis'te yazsin."
--
-- Olculen: 1 ayda 463 chatgpt_image isi (tasarim-departmani 386, blog 69,
-- panel 7). Onay ekraninda her biri yalniz "ChatGPT gorseli · is #N" ve ham
-- Ingilizce istemle gorunuyordu; ne icin, kim icin uretildigi yoktu.
--
-- Artik gorsel isi AMACSIZ kuyruga GIREMEZ. Kural veritabaninda: eski
-- 5 argumanli ekleme yolu gorsel isini reddeder, yeni 6 argumanli yol
-- en az 8 karakterlik amac ister. Amac panelde gorselin basligi olur.
BEGIN;

ALTER TABLE core.tarayici_isi ADD COLUMN IF NOT EXISTS amac text;

CREATE OR REPLACE FUNCTION core.tarayici_isi_ekle(p_isteyen text, p_hedef text, p_istem text, p_idempotency_key text, p_girdi_dosyalari jsonb, p_amac text)
 RETURNS bigint
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'core', 'pg_temp'
AS $function$
DECLARE
  v_is_id bigint;
BEGIN
  IF p_idempotency_key IS NULL OR btrim(p_idempotency_key) = '' THEN
    RAISE EXCEPTION 'idempotency_key zorunlu';
  END IF;
  IF p_girdi_dosyalari IS NULL OR jsonb_typeof(p_girdi_dosyalari) <> 'array' THEN
    RAISE EXCEPTION 'girdi_dosyalari bir JSON dizisi olmali';
  END IF;
  IF p_hedef = 'chatgpt_image' AND length(btrim(coalesce(p_amac, ''))) < 8 THEN
    RAISE EXCEPTION 'gorsel isi amacsiz eklenemez: ne icin uretildigini yaz (en az 8 karakter)';
  END IF;

  SELECT is_id INTO v_is_id FROM core.tarayici_isi
   WHERE idempotency_key = p_idempotency_key;
  IF v_is_id IS NOT NULL THEN
    RETURN v_is_id;
  END IF;

  INSERT INTO core.tarayici_isi (isteyen, hedef, istem, girdi_dosyalari, idempotency_key, amac)
  VALUES (btrim(p_isteyen), p_hedef, p_istem, p_girdi_dosyalari, btrim(p_idempotency_key),
          nullif(left(btrim(coalesce(p_amac, '')), 300), ''))
  RETURNING is_id INTO v_is_id;
  RETURN v_is_id;
END $function$;

-- Eski yol: metin isleri icin aynen calisir, gorsel isini reddeder.
CREATE OR REPLACE FUNCTION core.tarayici_isi_ekle(p_isteyen text, p_hedef text, p_istem text, p_idempotency_key text, p_girdi_dosyalari jsonb DEFAULT '[]'::jsonb)
 RETURNS bigint
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'core', 'pg_temp'
AS $function$
BEGIN
  IF p_hedef = 'chatgpt_image' THEN
    RAISE EXCEPTION 'gorsel isi amacsiz eklenemez: amac argumanli tarayici_isi_ekle kullan';
  END IF;
  RETURN core.tarayici_isi_ekle(p_isteyen, p_hedef, p_istem, p_idempotency_key,
                                coalesce(p_girdi_dosyalari, '[]'::jsonb), NULL::text);
END $function$;

-- Okuma: dongu ve panel amaci buradan alir (ai_reader tabloyu dogrudan okuyamaz).
CREATE OR REPLACE FUNCTION core.tarayici_isi_amac(p_is_id bigint)
 RETURNS text
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'core', 'pg_temp'
AS $function$
  SELECT amac FROM core.tarayici_isi WHERE is_id = p_is_id;
$function$;

ALTER FUNCTION core.tarayici_isi_ekle(text, text, text, text, jsonb, text) OWNER TO function_owner;
ALTER FUNCTION core.tarayici_isi_ekle(text, text, text, text, jsonb) OWNER TO function_owner;
ALTER FUNCTION core.tarayici_isi_amac(bigint) OWNER TO function_owner;
REVOKE ALL ON FUNCTION core.tarayici_isi_ekle(text, text, text, text, jsonb, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION core.tarayici_isi_amac(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.tarayici_isi_ekle(text, text, text, text, jsonb, text) TO ai_writer, jarvis_web;
GRANT EXECUTE ON FUNCTION core.tarayici_isi_amac(bigint) TO ai_reader, ai_writer, jarvis_web;

-- Gecmis isler: amac bilinmiyor; isteyenden turetilmis kaba bir etiket
-- yazilir ki panelde bos gorunmesin ("(eski kayit)" ile isaretli).
UPDATE core.tarayici_isi
   SET amac = CASE
       WHEN isteyen = 'blog-hatti' THEN 'Blog yazısı görseli (eski kayıt)'
       WHEN isteyen = 'tasarim-departmani' THEN 'Reklam / Instagram görseli (eski kayıt)'
       WHEN isteyen LIKE 'panel:%' THEN 'Panelden istek (eski kayıt)'
       WHEN isteyen LIKE 'test:%' THEN 'Kurulum testi: görsel hattı uçtan uca deneme'
       ELSE 'Amaç kaydedilmemiş (eski kayıt)' END
 WHERE hedef = 'chatgpt_image' AND amac IS NULL;

COMMIT;
