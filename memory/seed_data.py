"""
Seed data for city zone profiles and initial resource history.
Run via: python scripts/seed_database.py

Five pre-configured zones representing diverse urban demographics:
  power_grid_zone   — low-revenue, high-disaster, aging infrastructure (worst off)
  traffic_zone    — medium revenue, moderate risk, major transit hub
  emergency_zone   — emergency services hub, mixed revenue
  events_zone   — high-revenue, entertainment district, low disaster risk
  weather_zone — coastal zone, high flood/storm risk, mixed revenue
"""
from memory.deprivation import compute_vulnerability_index
from memory.schemas import CityZoneProfile

CITY_ZONE_PROFILES: list[CityZoneProfile] = [
    CityZoneProfile(
        zone_id="power_grid_zone",
        zone_name="Riverside District",
        population=85_000,
        area_sq_km=12.4,
        revenue_annual_M=42.5,
        revenue_tier="low",
        infrastructure_age_years=38,
        primary_infrastructure_type="residential",
        disaster_frequency_per_year=4.2,
        disaster_types=["flood", "storm", "power_outage"],
        peak_disaster_months=[6, 7, 8, 9],
        worst_historical_disaster="2019 Category 3 flood — 12,000 displaced",
        critical_facilities=["Riverside General Hospital", "Fire Station 7", "Primary School A"],
        num_hospitals=1,
        num_schools=4,
        num_emergency_stations=2,
        vulnerability_index=compute_vulnerability_index(
            4.2, 38, ["Riverside General Hospital", "Fire Station 7", "Primary School A"], "low"
        ),
    ),
    CityZoneProfile(
        zone_id="traffic_zone",
        zone_name="Central Transit Corridor",
        population=120_000,
        area_sq_km=18.9,
        revenue_annual_M=198.0,
        revenue_tier="medium",
        infrastructure_age_years=22,
        primary_infrastructure_type="mixed",
        disaster_frequency_per_year=1.8,
        disaster_types=["accident", "storm"],
        peak_disaster_months=[7, 8],
        worst_historical_disaster="2021 multi-vehicle pileup — 8 fatalities",
        critical_facilities=["Central Station", "Bus Depot 3"],
        num_hospitals=0,
        num_schools=6,
        num_emergency_stations=3,
        vulnerability_index=compute_vulnerability_index(
            1.8, 22, ["Central Station", "Bus Depot 3"], "medium"
        ),
    ),
    CityZoneProfile(
        zone_id="emergency_zone",
        zone_name="Northgate Emergency Hub",
        population=65_000,
        area_sq_km=9.1,
        revenue_annual_M=88.0,
        revenue_tier="medium",
        infrastructure_age_years=15,
        primary_infrastructure_type="mixed",
        disaster_frequency_per_year=2.5,
        disaster_types=["accident", "weather", "outage"],
        peak_disaster_months=[11, 12, 1],
        worst_historical_disaster="2020 winter storm — 3-day blackout",
        critical_facilities=[
            "Northgate Medical Center",
            "Emergency Coordination Center",
            "Fire HQ",
            "Police Precinct 1",
        ],
        num_hospitals=2,
        num_schools=3,
        num_emergency_stations=5,
        vulnerability_index=compute_vulnerability_index(
            2.5, 15,
            ["Northgate Medical Center", "Emergency Coordination Center", "Fire HQ", "Police Precinct 1"],
            "medium",
        ),
    ),
    CityZoneProfile(
        zone_id="events_zone",
        zone_name="Westside Entertainment District",
        population=45_000,
        area_sq_km=6.7,
        revenue_annual_M=425.0,
        revenue_tier="high",
        infrastructure_age_years=8,
        primary_infrastructure_type="commercial",
        disaster_frequency_per_year=0.8,
        disaster_types=["gathering_surge"],
        peak_disaster_months=[6, 7, 8, 12],
        worst_historical_disaster="2022 stadium evacuation — 3 injuries",
        critical_facilities=["City Arena (60k capacity)", "Convention Center"],
        num_hospitals=0,
        num_schools=1,
        num_emergency_stations=1,
        vulnerability_index=compute_vulnerability_index(
            0.8, 8, ["City Arena (60k capacity)", "Convention Center"], "high"
        ),
    ),
    CityZoneProfile(
        zone_id="weather_zone",
        zone_name="Coastal Industrial Port",
        population=72_000,
        area_sq_km=22.3,
        revenue_annual_M=155.0,
        revenue_tier="medium",
        infrastructure_age_years=31,
        primary_infrastructure_type="industrial",
        disaster_frequency_per_year=3.7,
        disaster_types=["flood", "storm", "surge"],
        peak_disaster_months=[9, 10, 11],
        worst_historical_disaster="2018 coastal storm surge — port closure 5 days",
        critical_facilities=["Port Authority", "Industrial Water Treatment", "Coastal Clinic"],
        num_hospitals=1,
        num_schools=2,
        num_emergency_stations=2,
        vulnerability_index=compute_vulnerability_index(
            3.7, 31, ["Port Authority", "Industrial Water Treatment", "Coastal Clinic"], "medium"
        ),
    ),
]

# Initial zone resource history (all zones start neutral)
INITIAL_ZONE_HISTORIES = [
    {
        "zone_id": profile["zone_id"],
        "total_grants_lifetime": 0,
        "total_denials_lifetime": 0,
        "grants_last_90_days": 0,
        "denials_last_90_days": 0,
        "last_resource_granted": "never",
        "days_since_last_grant": 30.0,
        "consecutive_denials": 0,
        "deprivation_score": 0.0,
    }
    for profile in CITY_ZONE_PROFILES
]
