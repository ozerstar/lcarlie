-- 083_linkedin_gonderi geri alma. 🔴 Tablodaki postlar (yayınlananların
-- urn kaydı dahil) silinir; önce yedek alın:
--   docker exec lcarlie-postgres pg_dump -U n8n -d n8n -t core.linkedin_gonderi > linkedin_gonderi.sql
BEGIN;
DROP TABLE IF EXISTS core.linkedin_gonderi;
DELETE FROM core.model_kademe WHERE is_anahtari = 'linkedin_gunluk';
COMMIT;
