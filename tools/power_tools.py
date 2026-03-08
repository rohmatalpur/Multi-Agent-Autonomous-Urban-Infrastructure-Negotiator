"""
Power grid agent sensor tools.

In MOCK_MODE (default in dev) returns realistic synthetic data.
In production set AUIN_MOCK_TOOLS=0 and implement the real SCADA/API calls.
"""
from langchain_core.tools import tool

from tools.base import MOCK_MODE, tool_error_handler


@tool
@tool_error_handler
def query_power_grid_load(zone_id: str) -> dict:
    """
    Query current power grid load for a city zone.

    Args:
        zone_id: City zone identifier.

    Returns:
        Dict with current_load_mw, capacity_mw, load_pct,
        load_level (normal/elevated/critical/overload).
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "current_load_mw": 142.7,
            "capacity_mw": 160.0,
            "load_pct": 89.2,
            "load_level": "critical",
            "demand_trend": "rising",
            "source": "mock",
        }
    raise NotImplementedError("Live power grid SCADA not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def query_power_grid_outages(zone_id: str) -> dict:
    """
    Query active power outages in a city zone.

    Args:
        zone_id: City zone identifier.

    Returns:
        Dict with active_outages list, total_customers_affected,
        estimated_restoration_time.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "active_outages": [
                {
                    "outage_id": f"outage_{zone_id}_001",
                    "cause": "storm_damage",
                    "customers_affected": 1240,
                    "start_time": "2026-02-25T09:45:00Z",
                    "estimated_restoration": "2026-02-25T14:00:00Z",
                    "crew_dispatched": True,
                }
            ],
            "total_customers_affected": 1240,
            "source": "mock",
        }
    raise NotImplementedError("Live outage management API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def get_substation_status(substation_id: str) -> dict:
    """
    Get the operational status of a power substation.

    Args:
        substation_id: Substation identifier (e.g. 'substation_alpha').

    Returns:
        Dict with status (online/degraded/offline), load_pct,
        alarms list, last_maintenance_date.
    """
    if MOCK_MODE:
        return {
            "substation_id": substation_id,
            "status": "degraded",
            "load_pct": 91.5,
            "alarms": ["overcurrent_protection_active", "cooling_fan_fault"],
            "last_maintenance_date": "2025-11-15",
            "automatic_protection_engaged": True,
            "source": "mock",
        }
    raise NotImplementedError("Live substation API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def forecast_demand(zone_id: str, hours_ahead: int = 4) -> dict:
    """
    Forecast power demand for a city zone over the next N hours.

    Args:
        zone_id: City zone identifier.
        hours_ahead: Forecast window in hours (default 4).

    Returns:
        Dict with hourly_forecast list, each having hour, demand_mw,
        risk_level (normal/elevated/critical).
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "hours_ahead": hours_ahead,
            "hourly_forecast": [
                {
                    "hour": h,
                    "demand_mw": 145.0 + h * 2.5,
                    "risk_level": "critical" if (145.0 + h * 2.5) > 155 else "elevated",
                }
                for h in range(1, hours_ahead + 1)
            ],
            "peak_demand_mw": 145.0 + hours_ahead * 2.5,
            "source": "mock",
        }
    raise NotImplementedError("Live demand forecast API not configured. Set AUIN_MOCK_TOOLS=1.")
