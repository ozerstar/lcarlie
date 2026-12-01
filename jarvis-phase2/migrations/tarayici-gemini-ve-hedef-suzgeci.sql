-- 01.12.2026: Gemini web (sahip aboneliği, sunucu Chrome'u) kuyruğa hedef olarak
-- eklenir ve işçiler yalnız yapabildikleri hedefleri alır.
--
-- Neden süzgeç: iki işçi (pc1-chrome, sunucu-chrome) aynı kuyruktan iş alıyor.
-- Gemini girişi yalnız sunucu Chrome'unda var; gemini_chat işini PC-1 alırsa
-- "handler yok" / giriş yok diye HATA'ya düşerdi. Yetenek listesi
-- core.ai_orchestrator_config'te JSON olarak durur:
--   tarayici_worker_hedefleri = {"pc1-chrome": ["chatgpt_image", ...]}
-- Listede OLMAYAN işçi her hedefi alır (eski davranış).
BEGIN;

ALTER TABLE core.tarayici_isi DROP CONSTRAINT tarayici_isi_hedef_check;
ALTER TABLE core.tarayici_isi ADD CONSTRAINT tarayici_isi_hedef_check
  CHECK (hedef = ANY (ARRAY['chatgpt_image'::text, 'chatgpt_chat'::text,
                            'claude_chat'::text, 'gemini_chat'::text]));

INSERT INTO core.ai_orchestrator_config (config_key, config_value, description)
VALUES ('tarayici_worker_hedefleri',
        '{"pc1-chrome": ["chatgpt_image", "chatgpt_chat", "claude_chat"]}',
        'Tarayici iscilerinin alabildigi hedefler; listede olmayan isci hepsini alir (01.12.2026)')
ON CONFLICT (config_key) DO NOTHING;

CREATE OR REPLACE FUNCTION core.tarayici_isi_al(p_worker text, p_kira_s integer DEFAULT 420)
 RETURNS TABLE(is_id bigint, hedef text, istem text, girdi_dosyalari jsonb, kira_jetonu uuid, deneme integer)
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'core', 'pg_temp'
AS $function$
DECLARE
  v_acik boolean;
  v_hedefler text[];
BEGIN
  SELECT config_value::boolean INTO v_acik
    FROM core.ai_orchestrator_config WHERE config_key = 'tarayici_worker_enabled';
  IF NOT COALESCE(v_acik, false) THEN
    RETURN;   -- kapali: hic is verilmez, hata da yukselmez
  END IF;
  IF p_worker IS NULL OR btrim(p_worker) = '' THEN
    RAISE EXCEPTION 'worker adi zorunlu';
  END IF;
  IF p_kira_s IS NULL OR p_kira_s < 60 OR p_kira_s > 1800 THEN
    RAISE EXCEPTION 'kira suresi 60-1800 sn araliginda olmali';
  END IF;

  -- 01.12.2026: işçinin yetenek listesi (yoksa NULL = her hedef).
  SELECT ARRAY(SELECT jsonb_array_elements_text(config_value::jsonb -> btrim(p_worker)))
    INTO v_hedefler
    FROM core.ai_orchestrator_config
   WHERE config_key = 'tarayici_worker_hedefleri'
     AND config_value::jsonb ? btrim(p_worker);

  RETURN QUERY
  WITH aday AS (
    SELECT t.is_id FROM core.tarayici_isi t
     WHERE (t.durum = 'BEKLIYOR'
            OR (t.durum = 'CALISIYOR' AND t.kira_sonu < clock_timestamp()))
       AND t.deneme < t.en_cok_deneme
       AND (v_hedefler IS NULL OR t.hedef = ANY (v_hedefler))
     ORDER BY t.is_id
     FOR UPDATE SKIP LOCKED LIMIT 1
  ), alinan AS (
    UPDATE core.tarayici_isi t
       SET durum = 'CALISIYOR',
           kiralayan = btrim(p_worker),
           kira_zamani = clock_timestamp(),
           kira_sonu = clock_timestamp() + make_interval(secs => p_kira_s),
           kira_jetonu = gen_random_uuid(),
           deneme = t.deneme + 1,
           hata = NULL,
           guncellendi = clock_timestamp()
      FROM aday a WHERE t.is_id = a.is_id
    RETURNING t.is_id, t.hedef, t.istem, t.girdi_dosyalari, t.kira_jetonu, t.deneme
  ) SELECT * FROM alinan;
END $function$;

COMMIT;
