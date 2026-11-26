"""Countdown timer and audible reminder tool for JARVIS."""

from __future__ import annotations
import threading
import time
import winsound
from typing import Dict, Any, List
from tools.base_tool import BaseTool, ToolResult
from security.emergency_stop import get_emergency_stop
from security.audit_logger import get_audit_logger


class TimerManager:
    """Singleton tracker for background timers."""
    _instance = None

    def __init__(self):
        self.active_timers: Dict[int, Dict[str, Any]] = {}
        self._counter = 0
        self._lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> TimerManager:
        if cls._instance is None:
            cls._instance = TimerManager()
        return cls._instance

    def add_timer(self, duration_sec: int, label: str, on_complete=None) -> int:
        with self._lock:
            self._counter += 1
            tid = self._counter
            end_time = time.time() + duration_sec
            stop_event = threading.Event()

            def _worker():
                stopped = stop_event.wait(timeout=duration_sec)
                if not stopped:
                    try:
                        # Pleasant triple notification chime
                        winsound.Beep(1046, 180)  # C6
                        time.sleep(0.05)
                        winsound.Beep(1318, 180)  # E6
                        time.sleep(0.05)
                        winsound.Beep(1568, 300)  # G6
                    except Exception:
                        pass
                    if on_complete:
                        try:
                            on_complete(tid, label)
                        except Exception:
                            pass
                with self._lock:
                    self.active_timers.pop(tid, None)

            thread = threading.Thread(target=_worker, daemon=True)
            thread.start()

            self.active_timers[tid] = {
                "id": tid,
                "label": label,
                "duration_sec": duration_sec,
                "end_time": end_time,
                "stop_event": stop_event
            }
            return tid

    def cancel_timer(self, tid: int) -> bool:
        with self._lock:
            info = self.active_timers.pop(tid, None)
            if info:
                info["stop_event"].set()
                return True
            return False

    def list_active(self) -> List[Dict[str, Any]]:
        with self._lock:
            now = time.time()
            return [
                {
                    "id": t["id"],
                    "label": t["label"],
                    "remaining_seconds": max(0, int(t["end_time"] - now))
                }
                for t in self.active_timers.values()
            ]


class TimerTool(BaseTool):
    """Manages audible countdown timers and work/study break reminders."""

    name = "timer"
    description = "Sets, cancels, or lists countdown timers and alarm reminders."
    input_schema = {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["set", "list", "cancel"],
                "description": "Timer action: 'set', 'list', or 'cancel'"
            },
            "duration_seconds": {
                "type": "integer",
                "description": "Duration in seconds (e.g. 300 for 5 minutes, 60 for 1 minute)"
            },
            "label": {
                "type": "string",
                "description": "Optional name or reminder label for the timer"
            },
            "timer_id": {
                "type": "integer",
                "description": "ID of timer to cancel"
            }
        },
        "required": ["action"]
    }
    requires_confirmation = False

    def __init__(self):
        super().__init__()
        self._manager = TimerManager.get_instance()
        self._audit = get_audit_logger()
        self._emergency_stop = get_emergency_stop()

    def execute(self, **kwargs) -> ToolResult:
        if self._emergency_stop.is_triggered():
            return ToolResult(success=False, error="Timer operation aborted: Emergency Stop is active.")

        action = kwargs.get("action", "set").lower().strip()

        if action == "set":
            dur = kwargs.get("duration_seconds")
            if not dur:
                mins = kwargs.get("minutes", 1)
                dur = int(mins * 60)
            else:
                dur = int(dur)

            dur = max(1, min(86400, dur))  # clamped between 1 sec and 24 hours
            label = kwargs.get("label", "Timer").strip() or "Timer"

            tid = self._manager.add_timer(dur, label)
            mins_display = dur // 60
            secs_display = dur % 60
            time_str = f"{mins_display}m {secs_display}s" if mins_display else f"{secs_display}s"

            self._audit.info(f"Timer #{tid} set for {dur}s ({label})")
            return ToolResult(
                success=True,
                data=f"Timer #{tid} set for {time_str} ('{label}'). I will alert you with a chime when time is up.",
                metadata={"timer_id": tid, "duration_seconds": dur, "label": label}
            )

        elif action == "list":
            active = self._manager.list_active()
            if not active:
                return ToolResult(success=True, data="There are currently no active timers running.")
            lines = [f"• Timer #{t['id']} [{t['label']}]: {t['remaining_seconds']}s remaining" for t in active]
            return ToolResult(success=True, data="Active Timers:\n" + "\n".join(lines))

        elif action == "cancel":
            tid = kwargs.get("timer_id")
            if tid is None:
                active = self._manager.list_active()
                if active:
                    tid = active[0]["id"]
                else:
                    return ToolResult(success=False, error="No active timers to cancel.")

            cancelled = self._manager.cancel_timer(int(tid))
            if cancelled:
                return ToolResult(success=True, data=f"Timer #{tid} cancelled successfully.")
            return ToolResult(success=False, error=f"Timer #{tid} not found or already completed.")

        return ToolResult(success=False, error=f"Unknown timer action '{action}'.")
