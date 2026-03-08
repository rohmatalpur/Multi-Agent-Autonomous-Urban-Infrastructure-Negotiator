"""
Traffic agent sensor tools.

In MOCK_MODE (default in dev) returns realistic synthetic data.
In production set AUIN_MOCK_TOOLS=0 and implement the real sensor API calls.
"""
from langchain_core.tools import tool

from tools.base import MOCK_MODE, tool_error_handler


@tool
@tool_error_handler
def query_traffic_sensor(sensor_id: str) -> dict:
    """
    Query a traffic sensor for current flow and occupancy data.

    Args:
        sensor_id: Traffic sensor identifier (e.g. 'intersection_A7').

    Returns:
        Dict with vehicle_count_per_min, occupancy_pct, avg_speed_kph,
        congestion_level (free/moderate/heavy/gridlock).
    """
    if MOCK_MODE:
        return {
            "sensor_id": sensor_id,
            "vehicle_count_per_min": 47,
            "occupancy_pct": 82,
            "avg_speed_kph": 18.5,
            "congestion_level": "heavy",
            "incident_detected": True,
            "source": "mock",
        }
    raise NotImplementedError("Live traffic sensor API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def get_signal_status(intersection_id: str) -> dict:
    """
    Get the current signal timing and phase for a traffic intersection.

    Args:
        intersection_id: Intersection identifier (e.g. 'intersection_A7').

    Returns:
        Dict with current_phase, cycle_time_sec, green_time_sec,
        is_preempted (for emergency vehicles), queue_length_vehicles.
    """
    if MOCK_MODE:
        return {
            "intersection_id": intersection_id,
            "current_phase": "north_south_green",
            "cycle_time_sec": 90,
            "green_time_sec": 45,
            "is_preempted": False,
            "queue_length_vehicles": 23,
            "adaptive_mode": True,
            "source": "mock",
        }
    raise NotImplementedError("Live signal API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def query_road_closures(zone_id: str) -> dict:
    """
    Query active road closures and restrictions in a city zone.

    Args:
        zone_id: City zone identifier.

    Returns:
        Dict with closures list, each having road_id, reason,
        start_time, estimated_reopen, detour_available.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "active_closures": [
                {
                    "road_id": f"road_{zone_id}_main",
                    "reason": "accident",
                    "start_time": "2026-02-25T10:15:00Z",
                    "estimated_reopen": "2026-02-25T12:30:00Z",
                    "detour_available": True,
                    "lanes_affected": 2,
                }
            ],
            "total_closures": 1,
            "source": "mock",
        }
    raise NotImplementedError("Live road closure API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def gis_query(zone_id: str, query_type: str = "congestion_hotspots") -> dict:
    """
    Run a GIS spatial query for traffic or infrastructure data.

    Args:
        zone_id: City zone identifier.
        query_type: Type of query — 'congestion_hotspots', 'incident_locations',
                    'pedestrian_density', 'parking_availability'.

    Returns:
        Dict with query_type, results list of GIS features.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "query_type": query_type,
            "results": [
                {
                    "feature_id": f"{zone_id}_hotspot_1",
                    "location": {"lat": 37.7749, "lon": -122.4194},
                    "severity": "high",
                    "description": f"Mock {query_type} result for {zone_id}",
                }
            ],
            "count": 1,
            "source": "mock",
        }
    raise NotImplementedError("Live GIS API not configured. Set AUIN_MOCK_TOOLS=1.")
