-- Migration 007: Agent Reputation
-- Per-agent bid statistics updated after every negotiation resolution.
-- Recreates the table with the correct schema expected by the LTM writer agent.

DROP TABLE IF EXISTS agent_reputation;

CREATE TABLE agent_reputation (
    agent_id                VARCHAR(64) PRIMARY KEY,
    total_bids              INTEGER      NOT NULL DEFAULT 0,
    bids_granted            INTEGER      NOT NULL DEFAULT 0,
    bids_denied             INTEGER      NOT NULL DEFAULT 0,
    avg_composite_score     DECIMAL(6,4) NOT NULL DEFAULT 0.0,
    last_updated            TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE agent_reputation IS
    'Per-agent bid win/loss ledger. Updated after every resolution by the LTM writer agent.';
COMMENT ON COLUMN agent_reputation.avg_composite_score IS
    'Running average composite bid score (urgency 35% + deprivation 25% + vulnerability 25% + precedent 15%).';
