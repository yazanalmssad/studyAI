-- Vor dem ersten Start der erweiterten Verarbeitung ausführen.
BEGIN;

ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS content_type varchar(20) NOT NULL DEFAULT 'unknown';

-- PostgreSQL unterstützt bei ADD CONSTRAINT kein IF NOT EXISTS.
DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'document_chunks'::regclass
          AND conname = 'ck_document_chunks_content_type'
    ) THEN
        ALTER TABLE document_chunks
            ADD CONSTRAINT ck_document_chunks_content_type
            CHECK (content_type IN ('educational', 'organizational', 'mixed', 'unknown'));
    END IF;
END;
$migration$;

COMMIT;
