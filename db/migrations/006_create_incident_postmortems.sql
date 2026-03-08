-- Migration 006: Incident Postmortems (pgvector)
-- Lessons learned from deadlocked or failed negotiations.
-- Written conditionally by postmortem_node.

CREATE TABLE IF NOT EXISTS incident_postmortems (
    postmortem_id       VARCHAR(64) PRIMARY KEY,
    incident_id         VARCHAR(64) NOT NULL,
    timestamp           TIMESTAMPTZ NOT NULL,
    failure_mode        VARCHAR(32) NOT NULL
        CHECK (failure_mode IN ('deadlock','timeout','invalid_bids','system_error')),
    root_cause_analysis TEXT NOT NULL,
    recommendations     JSONB NOT NULL DEFAULT '[]',
    agents_involved     JSONB NOT NULL DEFAULT '[]',
    zones_involved      JSONB NOT NULL DEFAULT '[]',
    embedding           vector(1536),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_postmortems_failure_mode
    ON incident_postmortems (failure_mode);

CREATE INDEX IF NOT EXISTS idx_postmortems_embedding
    ON incident_postmortems USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- Agent reputation tracking (win/loss record per agent)
CREATE TABLE IF NOT EXISTS agent_reputation (
    agent_id            VARCHAR(64) PRIMARY KEY,
    total_wins          INTEGER NOT NULL DEFAULT 0,
    total_losses        INTEGER NOT NULL DEFAULT 0,
    total_compromises   INTEGER NOT NULL DEFAULT 0,
    win_rate            DECIMAL(5,4) GENERATED ALWAYS AS (
        CASE WHEN (total_wins + total_losses) > 0
             THEN total_wins::DECIMAL / (total_wins + total_losses)
             ELSE 0
        END
    ) STORED,
    last_updated        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE incident_postmortems IS
    'Lessons learned from failed negotiations. Written by postmortem_node on escalated/failed runs.';
COMMENT ON TABLE agent_reputation IS
    'Cumulative win/loss record per domain agent. Updated by reputation_updater_node.';
