"""Unit tests for newly added JARVIS capabilities: Weather, Media Control, Timers, and Smart Sessions."""

import unittest
from unittest.mock import patch, MagicMock
from tools.weather_tool import WeatherTool
from tools.media_tool import MediaTool
from tools.timer_tool import TimerTool, TimerManager
from memory.conversation_store import ConversationStore
from core.assistant import JarvisAssistant
from core.planner import TaskPlanner


class TestNewCapabilities(unittest.TestCase):
    """Tests for Weather, Media, Timer tools and smart session features."""

    def setUp(self):
        self.assistant = JarvisAssistant()

    def test_weather_tool_structure_and_mock(self):
        """Verifies WeatherTool correctly parses coordinates and weather data."""
        tool = WeatherTool()
        with patch("httpx.Client.get") as mock_get:
            # Mock geocoding response
            geo_mock = MagicMock()
            geo_mock.status_code = 200
            geo_mock.json.return_value = {
                "results": [{"latitude": 28.61, "longitude": 77.23, "name": "Delhi", "country": "India"}]
            }

            # Mock forecast response
            weather_mock = MagicMock()
            weather_mock.status_code = 200
            weather_mock.json.return_value = {
                "current_weather": {"temperature": 25.4, "windspeed": 8.5, "weathercode": 0},
                "hourly": {"relativehumidity_2m": [45]}
            }

            mock_get.side_effect = [geo_mock, weather_mock]

            res = tool.execute(city="Delhi")
            self.assertTrue(res.success)
            self.assertIn("Delhi, India", res.data)
            self.assertIn("25.4°C", res.data)
            self.assertIn("Clear sky", res.data)
            self.assertEqual(res.metadata["humidity"], 45)

    def test_media_tool_actions(self):
        """Verifies MediaTool dispatches valid virtual keypresses without error."""
        tool = MediaTool()
        with patch.object(tool, "_press_key") as mock_press:
            res_up = tool.execute(action="volume_up", steps=2)
            self.assertTrue(res_up.success)
            self.assertEqual(mock_press.call_count, 2)

            res_mute = tool.execute(action="mute")
            self.assertTrue(res_mute.success)

            res_play = tool.execute(action="play_pause")
            self.assertTrue(res_play.success)

    def test_timer_tool_lifecycle(self):
        """Verifies TimerTool can create, list, and cancel a countdown timer."""
        tool = TimerTool()
        # Set a 60 second timer
        res_set = tool.execute(action="set", duration_seconds=60, label="Pasta")
        self.assertTrue(res_set.success)
        tid = res_set.metadata.get("timer_id")
        self.assertIsNotNone(tid)

        # List active timers
        res_list = tool.execute(action="list")
        self.assertTrue(res_list.success)
        self.assertIn("Pasta", res_list.data)

        # Cancel timer
        res_cancel = tool.execute(action="cancel", timer_id=tid)
        self.assertTrue(res_cancel.success)

    def test_planner_weather_and_media_fast_paths(self):
        """Verifies planner creates proper plans for weather and volume commands."""
        planner = TaskPlanner()

        # Weather Hinglish
        p_weather = planner.create_plan("Delhi ka mausam kaisa hai")
        self.assertEqual(len(p_weather.steps), 1)
        self.assertEqual(p_weather.steps[0].tool_name, "weather")

        # Volume Hinglish
        p_vol = planner.create_plan("Volume badhao")
        self.assertEqual(len(p_vol.steps), 1)
        self.assertEqual(p_vol.steps[0].tool_name, "media_control")
        self.assertEqual(p_vol.steps[0].arguments.get("action"), "volume_up")

        # Timer Hinglish
        p_timer = planner.create_plan("10 minute ka timer lagao")
        self.assertEqual(len(p_timer.steps), 1)
        self.assertEqual(p_timer.steps[0].tool_name, "timer")
        self.assertEqual(p_timer.steps[0].arguments.get("duration_seconds"), 600)

    def test_conversation_store_smart_title_and_markdown_export(self):
        """Verifies auto-title generation from user message and markdown transcript export."""
        store = self.assistant.conversation_store
        session_id = "test_smart_session_99"

        messages = [
            {"role": "user", "content": "Bhai mujhe Python generator functions samjhao", "timestamp": "2026-11-26 22:00:00"},
            {"role": "assistant", "content": "Generators Python mein yield keyword use karte hain.", "timestamp": "2026-11-26 22:00:02"}
        ]

        store.save_session(session_id, messages)

        # Detailed list should have the auto-generated title
        detailed = store.list_sessions_detailed()
        matching = next((item for item in detailed if item["session_id"] == session_id), None)
        self.assertIsNotNone(matching)
        self.assertIn("Python generator functions", matching["title"])

        # Markdown export check
        md = store.export_session_markdown(session_id)
        self.assertIsNotNone(md)
        self.assertIn("Bhai mujhe Python generator functions samjhao", md)
        self.assertIn("Generators Python mein yield keyword", md)

        # Cleanup
        store.delete_session(session_id)


if __name__ == "__main__":
    unittest.main()
