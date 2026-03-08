"""
Tool registry — maps agent IDs to their tool lists.

Domain agents bind sensor/API tools for live situation analysis.
The mediator binds policy/equity/availability tools for bid scoring.

LTM retrieval tools (memory/tools.py) are added to every domain agent
so they can look up past outcomes, deprivation history, and zone profiles.
"""
from langchain_core.tools import BaseTool

from tools.ltm_tools import (
    check_zone_profile,
    get_disaster_calendar_risk,
    get_human_override_precedents,
    get_zone_deprivation_history,
    retrieve_similar_outcomes,
)
from tools.emergency_tools import emergency_dispatch, get_hospital_capacity
from tools.mediator_tools import (
    get_city_policy,
    get_resource_availability,
    query_zone_equity_index,
)
from tools.power_tools import (
    forecast_demand,
    get_substation_status,
    query_power_grid_load,
    query_power_grid_outages,
)
from tools.traffic_tools import (
    gis_query,
    get_signal_status,
    query_road_closures,
    query_traffic_sensor,
)
from tools.weather_tools import (
    get_historical_weather,
    get_weather,
    get_weather_forecast,
    query_flood_sensors,
)

# ── LTM base tools shared by all domain agents ────────────────────────────────
_LTM_BASE: list[BaseTool] = [
    retrieve_similar_outcomes,
    get_zone_deprivation_history,
    check_zone_profile,
    get_disaster_calendar_risk,
]

# ── Per-agent tool sets ────────────────────────────────────────────────────────
AGENT_TOOLS: dict[str, list[BaseTool]] = {
    "power_grid": _LTM_BASE + [
        query_power_grid_load,
        query_power_grid_outages,
        get_substation_status,
        forecast_demand,
    ],
    "traffic": _LTM_BASE + [
        query_traffic_sensor,
        get_signal_status,
        query_road_closures,
        gis_query,
    ],
    "emergency": _LTM_BASE + [
        get_human_override_precedents,  # emergency-only LTM tool
        emergency_dispatch,
        get_hospital_capacity,
    ],
    "events_mgmt": _LTM_BASE + [
        query_traffic_sensor,    # crowd/venue access requires traffic data
        gis_query,
        query_road_closures,
    ],
    "weather": _LTM_BASE + [
        get_weather,
        get_weather_forecast,
        query_flood_sensors,
        get_historical_weather,
    ],
}

# ── Mediator tool set ─────────────────────────────────────────────────────────
MEDIATOR_TOOLS_LIST: list[BaseTool] = [
    get_city_policy,
    query_zone_equity_index,
    get_resource_availability,
    retrieve_similar_outcomes,       # mediator still uses LTM outcomes
    get_human_override_precedents,   # mediator still uses past overrides
    get_zone_deprivation_history,    # mediator can double-check deprivation
]
