-- Seed data for city zone profiles and initial resource history
-- Run after all migrations are applied.

-- ============================================================
-- City Zone Profiles
-- ============================================================

INSERT INTO city_zone_profiles (
    zone_id, zone_name, population, area_sq_km, revenue_annual_m,
    revenue_tier, infrastructure_age_years, primary_infrastructure_type,
    disaster_frequency_per_year, disaster_types, peak_disaster_months,
    worst_historical_disaster, critical_facilities, num_hospitals,
    num_schools, num_emergency_stations, vulnerability_index
) VALUES
(
    'zone_alpha', 'Riverside District', 85000, 12.4, 42.5,
    'low', 38, 'residential',
    4.2, '["flood","storm","power_outage"]', '[6,7,8,9]',
    '2019 Category 3 flood — 12,000 displaced',
    '["Riverside General Hospital","Fire Station 7","Primary School A"]',
    1, 4, 2, 0.6700
),
(
    'zone_beta', 'Central Transit Corridor', 120000, 18.9, 198.0,
    'medium', 22, 'mixed',
    1.8, '["accident","storm"]', '[7,8]',
    '2021 multi-vehicle pileup — 8 fatalities',
    '["Central Station","Bus Depot 3"]',
    0, 6, 3, 0.2700
),
(
    'zone_gamma', 'Northgate Emergency Hub', 65000, 9.1, 88.0,
    'medium', 15, 'mixed',
    2.5, '["accident","weather","outage"]', '[11,12,1]',
    '2020 winter storm — 3-day blackout',
    '["Northgate Medical Center","Emergency Coordination Center","Fire HQ","Police Precinct 1"]',
    2, 3, 5, 0.4450
),
(
    'zone_delta', 'Westside Entertainment District', 45000, 6.7, 425.0,
    'high', 8, 'commercial',
    0.8, '["gathering_surge"]', '[6,7,8,12]',
    '2022 stadium evacuation — 3 injuries',
    '["City Arena (60k capacity)","Convention Center"]',
    0, 1, 1, 0.0500
),
(
    'zone_epsilon', 'Coastal Industrial Port', 72000, 22.3, 155.0,
    'medium', 31, 'industrial',
    3.7, '["flood","storm","surge"]', '[9,10,11]',
    '2018 coastal storm surge — port closure 5 days',
    '["Port Authority","Industrial Water Treatment","Coastal Clinic"]',
    1, 2, 2, 0.5675
)
ON CONFLICT (zone_id) DO NOTHING;


-- ============================================================
-- Initial Zone Resource Histories (all start neutral)
-- ============================================================

INSERT INTO zone_resource_history (
    zone_id, last_updated, total_grants_lifetime, total_denials_lifetime,
    grants_last_90_days, denials_last_90_days, last_resource_granted,
    days_since_last_grant, consecutive_denials, deprivation_score
) VALUES
('zone_alpha',   NOW(), 0, 0, 0, 0, 'never', 30.0, 0, 0.0),
('zone_beta',    NOW(), 0, 0, 0, 0, 'never', 30.0, 0, 0.0),
('zone_gamma',   NOW(), 0, 0, 0, 0, 'never', 30.0, 0, 0.0),
('zone_delta',   NOW(), 0, 0, 0, 0, 'never', 30.0, 0, 0.0),
('zone_epsilon', NOW(), 0, 0, 0, 0, 'never', 30.0, 0, 0.0)
ON CONFLICT (zone_id) DO NOTHING;


-- ============================================================
-- Initial Agent Reputation Records
-- ============================================================

INSERT INTO agent_reputation (agent_id, total_wins, total_losses, total_compromises)
VALUES
('power_grid',  0, 0, 0),
('traffic',     0, 0, 0),
('emergency',   0, 0, 0),
('events_mgmt', 0, 0, 0),
('weather',     0, 0, 0)
ON CONFLICT (agent_id) DO NOTHING;


-- ============================================================
-- Disaster Calendar — Sample data (current year)
-- ============================================================

INSERT INTO disaster_calendar (
    zone_id, month, year,
    avg_flood_events, avg_storm_events, avg_heatwave_days, avg_power_outage_hours,
    is_peak_flood_month, is_peak_storm_month, is_peak_heatwave_month, overall_risk_level
) VALUES
-- zone_alpha: flood-prone summer months
('zone_alpha', 6, 2025, 1.5, 0.8, 0.0, 4.0, true, true, false, 'high'),
('zone_alpha', 7, 2025, 2.1, 1.2, 0.5, 6.0, true, true, false, 'critical'),
('zone_alpha', 8, 2025, 1.8, 0.9, 2.0, 5.0, true, false, true,  'high'),
('zone_alpha', 9, 2025, 1.2, 0.7, 1.0, 3.0, true, false, false, 'medium'),
-- zone_epsilon: storm surge in autumn
('zone_epsilon', 9,  2025, 0.8, 1.5, 0.0, 3.0, false, true, false, 'high'),
('zone_epsilon', 10, 2025, 1.0, 2.0, 0.0, 4.0, true,  true, false, 'critical'),
('zone_epsilon', 11, 2025, 0.5, 1.8, 0.0, 2.0, false, true, false, 'high')
ON CONFLICT (zone_id, month, year) DO NOTHING;
