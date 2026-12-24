DROP INDEX institutions_kind_idx;
ALTER TABLE institutions
    DROP COLUMN about,
    DROP COLUMN city,
    DROP COLUMN kind;
