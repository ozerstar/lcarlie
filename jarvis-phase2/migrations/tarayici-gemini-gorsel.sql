-- 16.12.2026 sahip: "Görsel üretirken Gemini'yi de kullan, bir sürü güzel özellik gelmiş."
-- gemini_image hedefi: Gemini web "Görüntü oluştur" aracı, yalnız sunucu-chrome
-- (Gemini girişi orada). pc1-chrome'un yetenek listesine EKLENMEZ.
-- Görsel işi amaçsız kuyruğa giremez kuralı gemini_image için de geçerli.
BEGIN;

ALTER TABLE core.tarayici_isi DROP CONSTRAINT tarayici_isi_hedef_check;
ALTER TABLE core.tarayici_isi ADD CONSTRAINT tarayici_isi_hedef_check
  CHECK (hedef = ANY (ARRAY['chatgpt_image'::text, 'chatgpt_chat'::text,
                            'claude_chat'::text, 'gemini_chat'::text, 'gemini_image'::text]));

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
  IF p_hedef IN ('chatgpt_image', 'gemini_image') AND length(btrim(coalesce(p_amac, ''))) < 8 THEN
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
END $function$
;

COMMIT;
