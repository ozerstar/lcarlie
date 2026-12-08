-- 08.12.2026: tarayici kuyrugu -- bekleyen kisiye oncelik + olu islerin temizligi.
--
-- 1) ONCELIK. Kuyruk duz FIFO'ydu (ORDER BY is_id). Iki isci isleri tek tek
--    aliyor; 25 dk surebilen bir blog yazisi ya da gorsel isi, birinin cevap
--    bekledigi kisa model-zinciri sorusunu onunde tutuyordu (olculdu: gemini
--    16 sn calisti ama 63 sn kuyrukta bekledi). Cevabi beklenen isler
--    (model-zinciri, web-arama) once alinir; toplu isler kendi aralarinda
--    yine FIFO.
--
-- 2) TEMIZLIK. Kirasi dolmus CALISIYOR is yalniz deneme < en_cok_deneme ise
--    yeniden aliniyordu. Deneme hakki bitmis olanlar hic kapatilmiyor,
--    haftalarca "calisiyor" gorunuyordu (84: 09.11'den, 414: 26.11'den).
--    Artik her is alisinda HATA'ya cekilir; hata metni sebebi soyler.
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

  -- Olu isler: kira dolmus, deneme hakki bitmis -> kimse almayacak, kapat.
  UPDATE core.tarayici_isi t
     SET durum = 'HATA',
         hata = left(coalesce(t.hata || ' | ', '') ||
                     'kira doldu ve deneme hakki bitti (' || t.deneme || '/' ||
                     t.en_cok_deneme || '); kuyruk temizledi', 1000),
         guncellendi = clock_timestamp()
   WHERE t.durum = 'CALISIYOR'
     AND t.kira_sonu < clock_timestamp()
     AND t.deneme >= t.en_cok_deneme;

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
     ORDER BY CASE WHEN t.isteyen IN ('model-zinciri', 'web-arama') THEN 0 ELSE 1 END,
              t.is_id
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
