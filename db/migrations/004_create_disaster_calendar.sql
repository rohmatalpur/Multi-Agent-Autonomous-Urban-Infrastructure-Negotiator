-- Migration 004: Disaster Calendar
-- Monthly disaster risk data per zone. Written by admin or weather pipeline.

CREATE TABLE IF NOT EXISTS disaster_calendar (
    zone_id                 VARCHAR(64) NOT NULL REFERENCES city_zone_profiles(zone_id),
    month                   INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    year                    INTEGER NOT NULL,
    avg_flood_events        DECIMAL(4,2) NOT NULL DEFAULT 0,
    avg_storm_events        DECIMAL(4,2) NOT NULL DEFAULT 0,
    avg_heatwave_days       DECIMAL(4,2) NOT NULL DEFAULT 0,
    avg_power_outage_hours  DECIMAL(6,2) NOT NULL DEFAULT 0,
    is_peak_flood_month     BOOLEAN NOT NULL DEFAULT FALSE,
    is_peak_storm_month     BOOLEAN NOT NULL DEFAULT FALSE,
    is_peak_heatwave_month  BOOLEAN NOT NULL DEFAULT FALSE,
    overall_risk_level      VARCHAR(16) NOT NULL
        CHECK (overall_risk_level IN ('low','medium','high','critical')),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (zone_id, month, year)
);

CREATE INDEX IF NOT EXISTS idx_disaster_calendar_risk
    ON disaster_calendar (zone_id, month, overall_risk_level);

COMMENT ON TABLE disaster_calendar IS
    'Monthly disaster risk data per zone. Sets is_peak_disaster_month flag in agent bids.';
