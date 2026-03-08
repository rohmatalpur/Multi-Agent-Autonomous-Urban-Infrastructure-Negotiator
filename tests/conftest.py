"""
Pytest configuration and shared fixtures for AUIN test suite.
"""
import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from state.models import AgentBid, CityEvent, ResourceLease


@pytest.fixture
def sample_city_event() -> CityEvent:
    return CityEvent(
        event_id="evt_001",
        event_type="weather",
        severity="high",
        affected_zones=["zone_alpha", "zone_epsilon"],
        timestamp=datetime.now(timezone.utc).isoformat(),
        raw_description="Thunderstorm Category 2 hitting zone_alpha",
    )


@pytest.fixture
def sample_zone_profile() -> dict:
    return {
        "zone_id": "zone_alpha",
        "zone_name": "Riverside District",
        "population": 85000,
        "revenue_annual_m": 42.5,
        "revenue_tier": "low",
        "infrastructure_age_years": 38,
        "disaster_frequency_per_year": 4.2,
        "critical_facilities": ["Riverside General Hospital"],
        "num_hospitals": 1,
        "num_schools": 4,
        "num_emergency_stations": 2,
        "vulnerability_index": 0.67,
    }


@pytest.fixture
def sample_zone_history() -> dict:
    return {
        "zone_id": "zone_alpha",
        # v3 field names
        "total_grants_last_90d": 1,
        "total_denials_last_90d": 5,
        "last_granted_ts": "backup_feeds",
        "days_since_last_grant": 25.0,
        "denial_streak": 3,
        "grant_streak": 0,
        "last_denied_ts": "never",
        "avg_grant_duration_min": 90.0,
        "deprivation_score": 0.62,
        # legacy aliases kept for DB compat
        "grants_last_90_days": 1,
        "denials_last_90_days": 5,
        "last_resource_granted": "backup_feeds",
        "consecutive_denials": 3,
    }


@pytest.fixture
def sample_agent_bid(sample_zone_profile, sample_zone_history) -> AgentBid:
    return AgentBid(
        agent_id="power_grid",
        city_zone_id="zone_alpha",
        incident_id="inc_001",
        bid_round=1,
        resources_requested=["backup_feeds"],
        duration_minutes=120,
        can_partial=True,
        fallback_resources=["substations"],
        live_data_summary="Grid load at 89%. Substation alpha degraded. Storm surge forecast.",
        priority_score=0.72,
        urgency_level="critical",
        justification="Thunderstorm outage risk. Hospital on backup power.",
        impact_if_denied="Hospital loses power within 4 hours.",
        last_granted_ts="backup_feeds",
        days_since_last_grant=25.0,
        denial_streak=3,
        total_denials_last_90d=5,
        total_grants_last_90d=1,
        deprivation_score=0.62,
        zone_population=85000,
        zone_revenue_tier="low",
        zone_revenue_annual_m=42.5,
        infrastructure_age_years=38,
        disaster_frequency_per_year=4.2,
        disaster_types=["flood", "storm", "power_outage"],
        peak_disaster_months=[6, 7, 8, 9],
        is_peak_disaster_month=True,
        critical_facilities=["Riverside General Hospital"],
        zone_vulnerability_index=0.67,
    )


@pytest.fixture
def mock_ltm_store():
    """Mock LTMStore to avoid database calls in unit tests."""
    with patch("memory.ltm_store.LTMStore") as mock_cls:
        mock_instance = MagicMock()
        mock_instance.get_zone_profile.return_value = {
            "zone_id": "zone_alpha",
            "population": 85000,
            "revenue_tier": "low",
            "vulnerability_index": 0.67,
        }
        mock_instance.get_zone_history.return_value = {
            "zone_id": "zone_alpha",
            "deprivation_score": 0.62,
            # v3 field names
            "denial_streak": 3,
            "total_grants_last_90d": 1,
            "total_denials_last_90d": 5,
            "last_granted_ts": "backup_feeds",
            "days_since_last_grant": 25.0,
            # legacy aliases
            "consecutive_denials": 3,
            "grants_last_90_days": 1,
            "denials_last_90_days": 5,
            "last_resource_granted": "backup_feeds",
        }
        mock_instance.get_disaster_calendar.return_value = {
            "overall_risk_level": "high",
            "is_peak_storm_month": True,
        }
        mock_instance.retrieve_past_outcomes.return_value = []
        mock_cls.return_value = mock_instance
        yield mock_instance
