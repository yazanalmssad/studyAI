-- Die Originaltexte und Vektoren bleiben für die vollständige RAG-Suche erhalten.
ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS learning_text text;
