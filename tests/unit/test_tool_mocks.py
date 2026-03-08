"""
test_tool_mocks.py — Unit tests for all AUIN sensor/API tools.

Tests each tool in isolation with MOCK_MODE=True (default in dev).
Verifies:
  - Tool returns expected keys
  - No exceptions raised in mock mode
  - Error handler wraps exceptions gracefully
  - All AGENT_TOOLS and MEDIATOR_TOOLS_LIST entries are callable
"""
import os

import pytest

# Ensure mock mode is active for all tests
os.environ["AUIN_MOCK_TOOLS"] = "1"


# ── Weather tools ─────────────────────────────────────────────────────────────

class TestWeatherTools:
    def test_get_weather_returns_expected_keys(self):
        from tools.weather_tools import get_weather
        result = get_weather.invoke({"zone_id": "zone_alpha"})
        assert isinstance(result, dict)
        assert "temperature_c" in result
        assert "condition" in result
        assert "precipitation_mm" in result
        assert result["zone_id"] == "zone_alpha"

    def test_get_weather_forecast(self):
        from tools.weather_tools import get_weather_forecast
        result = get_weather_forecast.invoke({"zone_id": "zone_beta", "hours_ahead": 3})
        assert "forecast_hours" in result
        assert len(result["forecast_hours"]) == 3
        assert all("flood_risk" in h for h in result["forecast_hours"])

    def test_query_flood_sensors(self):
        from tools.weather_tools import query_flood_sensors
        result = query_flood_sensors.invoke({"zone_id": "zone_gamma"})
        assert "sensors" in result
        assert "alert_level" in result
        assert len(result["sensors"]) > 0

    def test_get_historical_weather(self):
        from tools.weather_tools import get_historical_weather
        result = get_historical_weather.invoke({"zone_id": "zone_alpha", "days_back": 30})
        assert "avg_precipitation_mm" in result
        assert "storm_events_count" in result


# ── Traffic tools ─────────────────────────────────────────────────────────────

class TestTrafficTools:
    def test_query_traffic_sensor(self):
        from tools.traffic_tools import query_traffic_sensor
        result = query_traffic_sensor.invoke({"sensor_id": "intersection_A7"})
        assert "congestion_level" in result
        assert "vehicle_count_per_min" in result
        assert result["sensor_id"] == "intersection_A7"

    def test_get_signal_status(self):
        from tools.traffic_tools import get_signal_status
        result = get_signal_status.invoke({"intersection_id": "intersection_A1"})
        assert "current_phase" in result
        assert "cycle_time_sec" in result
        assert isinstance(result["is_preempted"], bool)

    def test_query_road_closures(self):
        from tools.traffic_tools import query_road_closures
        result = query_road_closures.invoke({"zone_id": "zone_beta"})
        assert "active_closures" in result
        assert "total_closures" in result

    def test_gis_query(self):
        from tools.traffic_tools import gis_query
        result = gis_query.invoke({"zone_id": "zone_delta", "query_type": "congestion_hotspots"})
        assert "results" in result
        assert result["query_type"] == "congestion_hotspots"


# ── Power tools ───────────────────────────────────────────────────────────────

class TestPowerTools:
    def test_query_power_grid_load(self):
        from tools.power_tools import query_power_grid_load
        result = query_power_grid_load.invoke({"zone_id": "zone_alpha"})
        assert "current_load_mw" in result
        assert "capacity_mw" in result
        assert "load_level" in result
        assert 0.0 <= result["load_pct"] <= 100.0

    def test_query_power_grid_outages(self):
        from tools.power_tools import query_power_grid_outages
        result = query_power_grid_outages.invoke({"zone_id": "zone_alpha"})
        assert "active_outages" in result
        assert "total_customers_affected" in result

    def test_get_substation_status(self):
        from tools.power_tools import get_substation_status
        result = get_substation_status.invoke({"substation_id": "substation_alpha"})
        assert "status" in result
        assert result["status"] in ("online", "degraded", "offline")
        assert "alarms" in result

    def test_forecast_demand(self):
        from tools.power_tools import forecast_demand
        result = forecast_demand.invoke({"zone_id": "zone_alpha", "hours_ahead": 4})
        assert "hourly_forecast" in result
        assert len(result["hourly_forecast"]) == 4
        assert all("risk_level" in h for h in result["hourly_forecast"])


# ── Emergency tools ───────────────────────────────────────────────────────────

class TestEmergencyTools:
    def test_emergency_dispatch(self):
        from tools.emergency_tools import emergency_dispatch
        result = emergency_dispatch.invoke({"zone_id": "zone_gamma", "incident_type": "fire"})
        assert "units_available" in result
        assert "response_time_min" in result
        assert "mutual_aid_available" in result

    def test_get_hospital_capacity(self):
        from tools.emergency_tools import get_hospital_capacity
        result = get_hospital_capacity.invoke({"zone_id": "zone_gamma"})
        assert "hospitals" in result
        assert "zone_capacity_pct" in result
        assert len(result["hospitals"]) > 0
        assert "er_status" in result["hospitals"][0]


# ── Mediator tools ────────────────────────────────────────────────────────────

class TestMediatorTools:
    def test_get_city_policy_equity_ordinance(self):
        from tools.mediator_tools import get_city_policy
        result = get_city_policy.invoke({"policy_type": "equity_ordinance"})
        assert "policy_id" in result
        assert result["policy_id"] == "ORD-2021-017"
        assert "policy_text" in result

    def test_get_city_policy_emergency_priority(self):
        from tools.mediator_tools import get_city_policy
        result = get_city_policy.invoke({"policy_type": "emergency_priority"})
        assert result["priority_tier"] == 1

    def test_get_city_policy_unknown(self):
        from tools.mediator_tools import get_city_policy
        result = get_city_policy.invoke({"policy_type": "nonexistent_policy"})
        assert result["policy_id"] == "unknown"

    def test_query_zone_equity_index(self):
        from tools.mediator_tools import query_zone_equity_index
        result = query_zone_equity_index.invoke({"zone_id": "zone_gamma"})
        assert "equity_score" in result
        assert 0.0 <= result["equity_score"] <= 1.0
        assert "equity_flag" in result

    def test_query_zone_equity_index_all_zones(self):
        from tools.mediator_tools import query_zone_equity_index
        zones = ["zone_alpha", "zone_beta", "zone_gamma", "zone_delta", "zone_epsilon"]
        for zone in zones:
            result = query_zone_equity_index.invoke({"zone_id": zone})
            assert result["zone_id"] == zone

    def test_get_resource_availability(self):
        from tools.mediator_tools import get_resource_availability
        result = get_resource_availability.invoke({"resource_id": "power_zone_4"})
        assert "is_available" in result
        assert "current_holder" in result
        assert result["resource_id"] == "power_zone_4"


# ── Tool error handler ────────────────────────────────────────────────────────

class TestToolErrorHandler:
    def test_error_handler_returns_error_dict(self):
        from tools.base import tool_error_handler

        @tool_error_handler
        def bad_tool(x: str) -> dict:
            raise ValueError("simulated failure")

        result = bad_tool(x="test")
        assert "error" in result
        assert result["status"] == "unavailable"
        assert result["tool"] == "bad_tool"

    def test_error_handler_passes_through_on_success(self):
        from tools.base import tool_error_handler

        @tool_error_handler
        def good_tool(x: str) -> dict:
            return {"value": x}

        result = good_tool(x="hello")
        assert result == {"value": "hello"}


# ── Registry completeness ─────────────────────────────────────────────────────

class TestToolRegistry:
    def test_all_agent_ids_have_tools(self):
        from tools.registry import AGENT_TOOLS
        expected_agents = {"power_grid", "traffic", "emergency", "events_mgmt", "weather"}
        assert set(AGENT_TOOLS.keys()) == expected_agents

    def test_each_agent_has_at_least_4_tools(self):
        from tools.registry import AGENT_TOOLS
        for agent_id, tools in AGENT_TOOLS.items():
            assert len(tools) >= 4, f"{agent_id} has only {len(tools)} tools"

    def test_mediator_tools_list_has_expected_tools(self):
        from tools.registry import MEDIATOR_TOOLS_LIST
        tool_names = {t.name for t in MEDIATOR_TOOLS_LIST}
        assert "get_city_policy" in tool_names
        assert "query_zone_equity_index" in tool_names
        assert "get_resource_availability" in tool_names

    def test_all_tools_are_callable(self):
        from tools.registry import AGENT_TOOLS, MEDIATOR_TOOLS_LIST
        all_tools = MEDIATOR_TOOLS_LIST[:]
        for tool_list in AGENT_TOOLS.values():
            all_tools.extend(tool_list)
        for tool in all_tools:
            assert callable(tool.invoke), f"Tool {tool.name} is not callable"
