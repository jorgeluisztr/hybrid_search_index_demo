CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS articles (
    id UUID PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    body TEXT NOT NULL,
    category TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    author TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    published BOOLEAN NOT NULL DEFAULT TRUE,
    published_at TIMESTAMPTZ NOT NULL,
    search_vector tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', COALESCE(title, '')), 'A') ||
        setweight(to_tsvector('english', COALESCE(summary, '')), 'B') ||
        setweight(to_tsvector('english', COALESCE(body, '')), 'C')
    ) STORED
);

CREATE INDEX IF NOT EXISTS articles_search_vector_idx
    ON articles
    USING GIN (search_vector);

CREATE INDEX IF NOT EXISTS articles_category_idx
    ON articles (category);

CREATE INDEX IF NOT EXISTS articles_difficulty_idx
    ON articles (difficulty);

CREATE INDEX IF NOT EXISTS articles_published_at_idx
    ON articles (published_at DESC);
