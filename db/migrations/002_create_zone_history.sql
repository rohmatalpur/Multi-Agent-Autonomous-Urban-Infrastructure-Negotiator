-- Migration 002: Zone Resource History (Fairness Ledger)
-- Rolling 90-day grant/denial record per zone. Powers the deprivation score.

CREATE TABLE IF NOT EXISTS zone_resource_history (
    zone_id                     VARCHAR(64) PRIMARY KEY REFERENCES city_zone_profiles(zone_id),
    last_updated                TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    total_grants_lifetime       INTEGER NOT NULL DEFAULT 0,
    total_denials_lifetime      INTEGER NOT NULL DEFAULT 0,
    grants_last_90_days         INTEGER NOT NULL DEFAULT 0,
    denials_last_90_days        INTEGER NOT NULL DEFAULT 0,
    last_resource_granted       VARCHAR(128) NOT NULL DEFAULT 'never',
    days_since_last_grant       DECIMAL(6,2) NOT NULL DEFAULT 0,
    consecutive_denials         INTEGER NOT NULL DEFAULT 0,
    deprivation_score           DECIMAL(5,4) NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_zone_history_deprivation
    ON zone_resource_history (deprivation_score DESC);

CREATE INDEX IF NOT EXISTS idx_zone_history_consecutive_denials
    ON zone_resource_history (consecutive_denials DESC);

COMMENT ON TABLE zone_resource_history IS
    'Rolling fairness ledger per city zone. Updated after every resolution by zone_ledger_updater_node.';
COMMENT ON COLUMN zone_resource_history.deprivation_score IS
    '0.0-1.0. Computed live: min(days/30,1)*0.40 + min(denials/10,1)*0.35 + (denials/total)*0.25';
