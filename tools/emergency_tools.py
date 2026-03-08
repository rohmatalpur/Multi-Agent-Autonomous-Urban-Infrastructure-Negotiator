"""
Emergency agent operational tools.

In MOCK_MODE (default in dev) returns realistic synthetic data.
In production set AUIN_MOCK_TOOLS=0 and implement real CAD/hospital API calls.
"""
from langchain_core.tools import tool

from tools.base import MOCK_MODE, tool_error_handler


@tool
@tool_error_handler
def emergency_dispatch(zone_id: str, incident_type: str) -> dict:
    """
    Query active emergency dispatch status for a zone and incident type.

    Args:
        zone_id: City zone identifier.
        incident_type: Type of incident — 'fire', 'medical', 'accident',
                       'flood', 'structural', 'hazmat'.

    Returns:
        Dict with units_available, units_dispatched, response_time_min,
        nearest_unit_distance_km, mutual_aid_available.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "incident_type": incident_type,
            "units_available": 3,
            "units_dispatched": 2,
            "response_time_min": 4.5,
            "nearest_unit_distance_km": 1.8,
            "mutual_aid_available": True,
            "staging_area": f"staging_{zone_id}_primary",
            "source": "mock",
        }
    raise NotImplementedError("Live CAD system not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def get_hospital_capacity(zone_id: str) -> dict:
    """
    Get current hospital bed capacity and ER status for hospitals in a zone.

    Args:
        zone_id: City zone identifier.

    Returns:
        Dict with hospitals list, each having hospital_id, total_beds,
        available_beds, er_status (normal/surge/divert), icu_available.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "hospitals": [
                {
                    "hospital_id": f"hospital_{zone_id}_general",
                    "hospital_name": f"General Hospital ({zone_id})",
                    "total_beds": 320,
                    "available_beds": 42,
                    "er_status": "surge",
                    "icu_available": 3,
                    "trauma_center": True,
                },
            ],
            "zone_capacity_pct": 86.9,
            "mass_casualty_ready": False,
            "source": "mock",
        }
    raise NotImplementedError("Live hospital capacity API not configured. Set AUIN_MOCK_TOOLS=1.")
