DROP INDEX opportunities_open_idx;
DROP TABLE opportunity_requirements;
ALTER TABLE opportunities DROP CONSTRAINT opportunities_public_status_published;
ALTER TABLE opportunities DROP COLUMN published_at;
