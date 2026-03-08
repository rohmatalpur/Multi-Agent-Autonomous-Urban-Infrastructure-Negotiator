-- Migration 003: Negotiation Outcomes (pgvector semantic memory)
-- Stores every resolved negotiation with an embedded outcome_summary
-- for semantic similarity retrieval.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS negotiation_outcomes (
    outcome_id                          VARCHAR(64) PRIMARY KEY,
    incident_id                         VARCHAR(64) NOT NULL,
    timestamp                           TIMESTAMPTZ NOT NULL,
    events_summary                      TEXT NOT NULL,
    zones_involved                      JSONB NOT NULL DEFAULT '[]',
    agents_involved                     JSONB NOT NULL DEFAULT '[]',
    resources_contested                 JSONB NOT NULL DEFAULT '[]',
    winner_by_resource                  JSONB NOT NULL DEFAULT '{}',
    denied_agents                       JSONB NOT NULL DEFAULT '[]',
    rounds_taken                        INTEGER NOT NULL DEFAULT 1,
    was_escalated                       BOOLEAN NOT NULL DEFAULT FALSE,
    operator_overrode                   BOOLEAN NOT NULL DEFAULT FALSE,
    deprivation_scores_at_resolution    JSONB NOT NULL DEFAULT '{}',
    fairness_outcome                    VARCHAR(32) NOT NULL
        CHECK (fairness_outcome IN ('equitable','performance_prioritized','escalated')),
    outcome_summary                     TEXT NOT NULL,
    embedding                           vector(1536),
    created_at                          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_negotiation_outcomes_incident
    ON negotiation_outcomes (incident_id);

CREATE INDEX IF NOT EXISTS idx_negotiation_outcomes_escalated
    ON negotiation_outcomes (was_escalated);

-- HNSW index for fast approximate nearest-neighbor search
CREATE INDEX IF NOT EXISTS idx_negotiation_outcomes_embedding
    ON negotiation_outcomes USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

COMMENT ON TABLE negotiation_outcomes IS
    'Historical negotiation resolutions. outcome_summary is embedded for semantic retrieval.';
