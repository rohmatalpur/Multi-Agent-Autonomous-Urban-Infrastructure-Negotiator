-- Migration 005: Human Override Decisions (pgvector)
-- Stores operator decisions for deadlocked negotiations.
-- Used as few-shot precedents by the mediator.

CREATE TABLE IF NOT EXISTS human_override_decisions (
    override_id                 VARCHAR(64) PRIMARY KEY,
    incident_id                 VARCHAR(64) NOT NULL,
    timestamp                   TIMESTAMPTZ NOT NULL,
    escalation_brief            TEXT NOT NULL,
    operator_decision           TEXT NOT NULL,
    operator_rationale          TEXT NOT NULL DEFAULT '',
    resources_reallocated       JSONB NOT NULL DEFAULT '{}',
    outcome_fairness_rating     VARCHAR(16)
        CHECK (outcome_fairness_rating IN ('fair','pragmatic','contested')),
    embedding                   vector(1536),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_human_overrides_incident
    ON human_override_decisions (incident_id);

-- HNSW index for fast semantic lookup
CREATE INDEX IF NOT EXISTS idx_human_overrides_embedding
    ON human_override_decisions USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

COMMENT ON TABLE human_override_decisions IS
    'Operator override decisions. Embedded for semantic few-shot retrieval by the mediator.';
