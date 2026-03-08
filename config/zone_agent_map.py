"""
Mapping of agent IDs to city zones, resources, and event type filters.
"""
from typing import Final

# Primary zone each agent governs
AGENT_ZONE_MAP: Final[dict[str, str]] = {
    "power_grid": "power_grid_zone",
    "traffic": "traffic_zone",
    "emergency": "emergency_zone",
    "events_mgmt": "events_zone",
    "weather": "weather_zone",
}

# All domain agent IDs in execution priority order
DOMAIN_AGENTS: Final[list[str]] = [
    "power_grid",
    "traffic",
    "emergency",
    "events_mgmt",
    "weather",
]

# Orchestrator runner node name for each agent
AGENT_RUNNER_NODE_MAP: Final[dict[str, str]] = {
    "power_grid": "run_power_grid",
    "traffic": "run_traffic",
    "emergency": "run_emergency",
    "events_mgmt": "run_events_mgmt",
    "weather": "run_weather",
}

# Resources each agent is allowed to request (RBAC permission categories)
AGENT_ALLOWED_RESOURCES: Final[dict[str, list[str]]] = {
    "power_grid": ["power_zones", "substations", "backup_feeds"],
    "traffic": ["intersections", "signal_groups", "ramp_meters"],
    "emergency": ["ALL"],
    "events_mgmt": ["crowd_zones", "parking_feeds", "event_power"],
    "weather": ["drainage_pumps", "flood_barriers", "backup_routing"],
}

# Concrete physical resource IDs each agent may request in bids.
# Shared resources (appearing in 2+ agents' lists) cause real conflicts
# when multiple agents bid simultaneously.
AGENT_RESOURCE_IDS: Final[dict[str, list[str]]] = {
    "power_grid": [
        "substation_1", "substation_2", "substation_3",
        "backup_feed_4", "backup_feed_5",           # SHARED with emergency
    ],
    "traffic": [
        "intersection_A7", "intersection_B3",
        "ramp_meter_B2",
        "signal_group_A7",                          # SHARED with events_mgmt
        "traffic_management_01",                    # SHARED with events_mgmt + emergency
        "backup_power_02",                          # SHARED with events_mgmt + emergency
    ],
    "emergency": [
        "ambulance_01", "ambulance_02", "medical_team_01",
        "backup_feed_5",                            # SHARED with power_grid
        "backup_feed_4",                            # SHARED with power_grid
        "backup_power_02",                          # SHARED with traffic + events_mgmt
        "substation_3",                             # SHARED with power_grid
        "flood_barrier_05",                         # SHARED with weather
        "flood_barrier_03",                         # SHARED with weather
        "drainage_pump_03",                         # SHARED with weather
        "traffic_management_01",                    # SHARED with traffic + events_mgmt
    ],
    "events_mgmt": [
        "crowd_zone_D1", "parking_feed_D2",
        "signal_group_A7",                          # SHARED with traffic
        "traffic_management_01",                    # SHARED with traffic + emergency
        "backup_power_02",                          # SHARED with traffic + emergency
    ],
    "weather": [
        "drainage_pump_01", "drainage_pump_02",
        "drainage_pump_03",                         # SHARED with emergency
        "flood_barrier_03",                         # SHARED with emergency
        "flood_barrier_04",
        "flood_barrier_05",                         # SHARED with emergency
        "backup_routing_01",
    ],
}

# Event types each agent responds to
AGENT_EVENT_TYPES: Final[dict[str, list[str]]] = {
    "power_grid": ["outage", "surge", "weather", "maintenance"],
    "traffic":    ["accident", "gathering", "weather", "maintenance"],
    "emergency":  ["accident", "outage", "weather", "gathering"],
    "events_mgmt": ["gathering"],
    "weather":    ["weather", "maintenance"],
}


def filter_events_for_agent(parsed_events: list[dict], agent_id: str) -> list[dict]:
    """Return events relevant to the given agent. Critical events go to all agents."""
    relevant_types = AGENT_EVENT_TYPES.get(agent_id, [])
    return [
        e
        for e in parsed_events
        if e.get("event_type") in relevant_types
        or e.get("severity") in ("high", "critical")
    ]
