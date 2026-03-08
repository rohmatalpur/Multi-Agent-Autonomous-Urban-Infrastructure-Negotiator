"""
Weather agent sensor tools.

In MOCK_MODE (default in dev) returns realistic synthetic data.
In production set AUIN_MOCK_TOOLS=0 and implement the real API calls.
"""
from langchain_core.tools import tool

from tools.base import MOCK_MODE, tool_error_handler


@tool
@tool_error_handler
def get_weather(zone_id: str) -> dict:
    """
    Get current weather conditions for a city zone.

    Args:
        zone_id: City zone identifier (e.g. 'zone_alpha').

    Returns:
        Dict with temperature_c, humidity_pct, wind_speed_kph,
        precipitation_mm, condition, visibility_km.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "temperature_c": 12.3,
            "humidity_pct": 78,
            "wind_speed_kph": 42.0,
            "precipitation_mm": 18.5,
            "condition": "heavy_rain",
            "visibility_km": 3.2,
            "source": "mock",
        }
    # Production: call weather API here
    raise NotImplementedError("Live weather API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def get_weather_forecast(zone_id: str, hours_ahead: int = 6) -> dict:
    """
    Get weather forecast for a city zone over the next N hours.

    Args:
        zone_id: City zone identifier.
        hours_ahead: Forecast window in hours (default 6).

    Returns:
        Dict with forecast_hours list, each hour having condition,
        precipitation_mm, wind_speed_kph, flood_risk.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "hours_ahead": hours_ahead,
            "forecast_hours": [
                {
                    "hour": h,
                    "condition": "heavy_rain" if h < 3 else "moderate_rain",
                    "precipitation_mm": max(0.0, 22.0 - h * 3.5),
                    "wind_speed_kph": max(20.0, 48.0 - h * 4.0),
                    "flood_risk": "high" if h < 2 else "medium",
                }
                for h in range(1, hours_ahead + 1)
            ],
            "source": "mock",
        }
    raise NotImplementedError("Live forecast API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def query_flood_sensors(zone_id: str) -> dict:
    """
    Query flood sensor readings for a city zone.

    Args:
        zone_id: City zone identifier.

    Returns:
        Dict with sensor_id, water_level_cm, threshold_cm,
        is_above_threshold, trend (rising/stable/falling).
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "sensors": [
                {
                    "sensor_id": f"flood_sensor_{zone_id}_1",
                    "water_level_cm": 145,
                    "threshold_cm": 120,
                    "is_above_threshold": True,
                    "trend": "rising",
                },
                {
                    "sensor_id": f"flood_sensor_{zone_id}_2",
                    "water_level_cm": 98,
                    "threshold_cm": 120,
                    "is_above_threshold": False,
                    "trend": "stable",
                },
            ],
            "alert_level": "warning",
            "source": "mock",
        }
    raise NotImplementedError("Live flood sensor API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def get_historical_weather(zone_id: str, days_back: int = 30) -> dict:
    """
    Get historical weather statistics for a city zone.

    Args:
        zone_id: City zone identifier.
        days_back: Number of days of history to retrieve (default 30).

    Returns:
        Dict with avg_precipitation_mm, max_precipitation_mm,
        storm_events_count, flood_events_count.
    """
    if MOCK_MODE:
        return {
            "zone_id": zone_id,
            "days_back": days_back,
            "avg_precipitation_mm": 12.4,
            "max_precipitation_mm": 67.2,
            "storm_events_count": 4,
            "flood_events_count": 1,
            "avg_wind_speed_kph": 28.5,
            "source": "mock",
        }
    raise NotImplementedError("Live historical weather API not configured. Set AUIN_MOCK_TOOLS=1.")
