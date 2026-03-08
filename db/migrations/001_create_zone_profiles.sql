-- Migration 001: City Zone Profiles
-- Pre-seeded baseline facts for each city zone.

CREATE TABLE IF NOT EXISTS city_zone_profiles (
    zone_id                     VARCHAR(64) PRIMARY KEY,
    zone_name                   VARCHAR(128) NOT NULL,
    population                  INTEGER NOT NULL DEFAULT 0,
    area_sq_km                  DECIMAL(8,2) NOT NULL DEFAULT 0,
    revenue_annual_m            DECIMAL(10,2) NOT NULL DEFAULT 0,
    revenue_tier                VARCHAR(16) NOT NULL CHECK (revenue_tier IN ('low','medium','high')),
    infrastructure_age_years    INTEGER NOT NULL DEFAULT 0,
    primary_infrastructure_type VARCHAR(64) NOT NULL DEFAULT 'mixed',
    disaster_frequency_per_year DECIMAL(5,2) NOT NULL DEFAULT 0,
    disaster_types              JSONB NOT NULL DEFAULT '[]',
    peak_disaster_months        JSONB NOT NULL DEFAULT '[]',
    worst_historical_disaster   TEXT NOT NULL DEFAULT '',
    critical_facilities         JSONB NOT NULL DEFAULT '[]',
    num_hospitals               INTEGER NOT NULL DEFAULT 0,
    num_schools                 INTEGER NOT NULL DEFAULT 0,
    num_emergency_stations      INTEGER NOT NULL DEFAULT 0,
    vulnerability_index         DECIMAL(5,4) NOT NULL DEFAULT 0,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_zone_profiles_revenue_tier
    ON city_zone_profiles (revenue_tier);

CREATE INDEX IF NOT EXISTS idx_zone_profiles_vulnerability
    ON city_zone_profiles (vulnerability_index DESC);

COMMENT ON TABLE city_zone_profiles IS
    'Pre-seeded baseline facts for each city zone. Written at startup; read by all domain agents.';
