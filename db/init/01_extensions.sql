-- Initialise pgvector extension.
-- This file is automatically executed by the postgres container on first start
-- (mounted into /docker-entrypoint-initdb.d/).

CREATE EXTENSION IF NOT EXISTS vector;
