-- 01.12.2026: red team işleri artık Chrome üzerindeki ChatGPT/Gemini/Claude ile
-- değerlendiriliyor (orchestrator/red-team-worker.js chromeIle). Bir görüş
-- 1-10 dk sürebiliyor (kuyruk sırası + cevap); 5 dakikalık kira dolup iş başka
-- koşuya geçiyor, sonuç "invalid lease" ile atılıyordu. Kira 30 dakikaya çıkar.
-- Geri alma: interval '30 minutes' -> '5 minutes'.
BEGIN;
CREATE OR REPLACE FUNCTION core.ai_rt_claim(p_worker text)
 RETURNS TABLE(job_id bigint, lease_token uuid, karar_id bigint)
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'core'
AS $function$BEGIN RETURN QUERY WITH c AS(SELECT j.job_id FROM core.ai_red_team_job j WHERE (j.state IN('OPEN','RETRY') OR(j.state='LEASED' AND j.lease_until<now())) AND j.attempt_count<6 ORDER BY j.job_id FOR UPDATE SKIP LOCKED LIMIT 1),u AS(UPDATE core.ai_red_team_job j SET state='LEASED',lease_owner=p_worker,lease_token=gen_random_uuid(),lease_until=now()+interval '30 minutes',attempt_count=j.attempt_count+1 FROM c WHERE j.job_id=c.job_id RETURNING j.job_id,j.lease_token,j.karar_id) SELECT * FROM u; END$function$;
COMMIT;
