"""System information and diagnostic telemetry tool for JARVIS."""

from __future__ import annotations
import platform
import psutil
from typing import Dict, Any
from tools.base_tool import BaseTool, ToolResult


class SystemInfoTool(BaseTool):
    """Provides real-time host diagnostic and telemetry metrics."""

    name = "system_info"
    description = "Retrieves CPU usage, RAM utilization, disk space, battery status, and OS metrics."
    input_schema = {
        "type": "object",
        "properties": {
            "metric": {
                "type": "string",
                "enum": ["all", "cpu", "memory", "disk", "battery", "os"],
                "description": "Specific metric to query (default: all)",
                "default": "all"
            }
        }
    }
    requires_confirmation = False

    def execute(self, **kwargs) -> ToolResult:
        metric = kwargs.get("metric", "all").lower().strip()

        try:
            data: Dict[str, Any] = {}

            if metric in ["all", "cpu"]:
                data["cpu"] = {
                    "percent": psutil.cpu_percent(interval=0.1),
                    "cores_logical": psutil.cpu_count(logical=True),
                    "cores_physical": psutil.cpu_count(logical=False),
                }

            if metric in ["all", "memory"]:
                vm = psutil.virtual_memory()
                data["memory"] = {
                    "total_gb": round(vm.total / (1024**3), 2),
                    "available_gb": round(vm.available / (1024**3), 2),
                    "percent_used": vm.percent
                }

            if metric in ["all", "disk"]:
                disk = psutil.disk_usage("C:\\")
                data["disk"] = {
                    "drive": "C:",
                    "total_gb": round(disk.total / (1024**3), 2),
                    "free_gb": round(disk.free / (1024**3), 2),
                    "percent_used": disk.percent
                }

            if metric in ["all", "battery"]:
                batt = psutil.sensors_battery()
                if batt:
                    data["battery"] = {
                        "percent": batt.percent,
                        "power_plugged": batt.power_plugged
                    }
                else:
                    data["battery"] = "AC Desktop Power (no battery)"

            if metric in ["all", "os"]:
                data["os"] = {
                    "system": platform.system(),
                    "release": platform.release(),
                    "version": platform.version(),
                    "machine": platform.machine(),
                    "python_version": platform.python_version()
                }

            return ToolResult(success=True, data=data)
        except Exception as e:
            return ToolResult(success=False, error=f"Failed to query system info: {e}")
