"""Live weather forecast and atmospheric intelligence tool for JARVIS."""

from __future__ import annotations
import httpx
from typing import Dict, Any, Optional
from tools.base_tool import BaseTool, ToolResult
from security.audit_logger import get_audit_logger


class WeatherTool(BaseTool):
    """Provides instant real-time live weather, temperature, humidity, and forecast worldwide."""

    name = "weather"
    description = "Retrieves live weather, current temperature, condition, humidity, and wind speed for any city or region."
    input_schema = {
        "type": "object",
        "properties": {
            "city": {
                "type": "string",
                "description": "City or location name (e.g., 'Delhi', 'Mumbai', 'New York', 'London', 'Bangalore')"
            }
        },
        "required": ["city"]
    }
    requires_confirmation = False

    # Standard WMO Weather Interpretation Codes (WW)
    WMO_CODES = {
        0: "Clear sky ☀️",
        1: "Mainly clear 🌤️",
        2: "Partly cloudy ⛅",
        3: "Overcast ☁️",
        45: "Fog 🌫️",
        48: "Depositing rime fog 🌫️",
        51: "Light drizzle 🌦️",
        53: "Moderate drizzle 🌧️",
        55: "Dense drizzle 🌧️",
        61: "Slight rain 🌧️",
        63: "Moderate rain 🌧️",
        65: "Heavy rain ⛈️",
        71: "Slight snowfall 🌨️",
        73: "Moderate snowfall 🌨️",
        75: "Heavy snowfall ❄️",
        77: "Snow grains ❄️",
        80: "Slight rain showers 🌦️",
        81: "Moderate rain showers 🌧️",
        82: "Violent rain showers ⛈️",
        85: "Slight snow showers 🌨️",
        86: "Heavy snow showers ❄️",
        95: "Thunderstorm ⚡",
        96: "Thunderstorm with slight hail ⛈️",
        99: "Thunderstorm with heavy hail ⛈️"
    }

    def __init__(self):
        super().__init__()
        self._audit = get_audit_logger()

    def execute(self, **kwargs) -> ToolResult:
        city = kwargs.get("city", "").strip()
        if not city:
            city = "Delhi"

        try:
            # 1. Geocoding coordinates via Open-Meteo
            geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1&language=en&format=json"
            with httpx.Client(timeout=6.0) as client:
                geo_resp = client.get(geo_url)
                if geo_resp.status_code != 200:
                    return self._fallback_wttr(city)

                geo_data = geo_resp.json()
                results = geo_data.get("results", [])
                if not results:
                    return self._fallback_wttr(city)

                location = results[0]
                lat = location.get("latitude")
                lon = location.get("longitude")
                loc_name = f"{location.get('name')}, {location.get('country', '')}".strip(", ")

                # 2. Live Weather Query
                weather_url = (
                    f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                    f"&current_weather=true&hourly=relativehumidity_2m&forecast_days=1"
                )
                weather_resp = client.get(weather_url)
                if weather_resp.status_code != 200:
                    return self._fallback_wttr(city)

                w_data = weather_resp.json()
                curr = w_data.get("current_weather", {})
                temp_c = curr.get("temperature", 0.0)
                temp_f = round((temp_c * 9/5) + 32, 1)
                wind_speed = curr.get("windspeed", 0.0)
                weathercode = curr.get("weathercode", 0)
                condition = self.WMO_CODES.get(weathercode, "Clear sky")

                # Extract approximate humidity
                hourly = w_data.get("hourly", {})
                humidities = hourly.get("relativehumidity_2m", [])
                humidity = humidities[0] if humidities else 50

                result_text = (
                    f"Current Weather Report for {loc_name}:\n"
                    f"• Temperature: {temp_c}°C ({temp_f}°F)\n"
                    f"• Condition: {condition}\n"
                    f"• Humidity: {humidity}%\n"
                    f"• Wind Speed: {wind_speed} km/h"
                )

                self._audit.info(f"Weather fetched successfully for {city}: {temp_c}°C, {condition}")
                return ToolResult(
                    success=True,
                    data=result_text,
                    metadata={
                        "city": loc_name,
                        "temperature_c": temp_c,
                        "temperature_f": temp_f,
                        "condition": condition,
                        "humidity": humidity,
                        "wind_speed": wind_speed
                    }
                )

        except Exception as e:
            self._audit.warning(f"Weather query exception for '{city}': {e}, attempting wttr fallback.")
            return self._fallback_wttr(city)

    def _fallback_wttr(self, city: str) -> ToolResult:
        """Secondary fallback using wttr.in format."""
        try:
            url = f"https://wttr.in/{city}?format=%l:+%c+%t,+Humidity:+%h,+Wind:+%w"
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(url)
                if resp.status_code == 200 and resp.text.strip():
                    return ToolResult(success=True, data=f"Weather report: {resp.text.strip()}")
        except Exception as e:
            self._audit.error(f"wttr fallback failed: {e}")

        return ToolResult(success=False, error=f"Could not retrieve weather information for '{city}' at this time.")
