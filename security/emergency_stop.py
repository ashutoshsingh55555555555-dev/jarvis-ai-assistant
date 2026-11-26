"""Independent Emergency Stop mechanism for JARVIS."""

from __future__ import annotations
import threading
from typing import List, Callable, Optional
from security.audit_logger import get_audit_logger


class EmergencyStop:
    """
    Independent Emergency Stop controller.
    Allows UI, global hotkey (ESC), or voice commands to halt all execution immediately,
    bypassing the LLM completely.
    """

    _instance: Optional[EmergencyStop] = None
    _lock = threading.Lock()

    def __init__(self):
        self._stop_event = threading.Event()
        self._listeners: List[Callable[[str], None]] = []
        self._reason: Optional[str] = None
        self._audit_logger = get_audit_logger()

    @classmethod
    def get_instance(cls) -> EmergencyStop:
        with cls._lock:
            if cls._instance is None:
                cls._instance = EmergencyStop()
            return cls._instance

    def register_listener(self, listener: Callable[[str], None]) -> None:
        """Registers a callback hook that triggers when emergency stop is activated."""
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def trigger(self, reason: str = "User triggered Emergency Stop") -> None:
        """Halts all automation immediately and notifies listeners."""
        with self._lock:
            self._reason = reason
            self._stop_event.set()

        self._audit_logger.log_event(
            event="EMERGENCY_STOP_TRIGGERED",
            status="HALTED",
            error=reason
        )

        # Notify registered subsystem listeners (e.g. browser, mouse, task runners)
        for listener in list(self._listeners):
            try:
                listener(reason)
            except Exception as e:
                self._audit_logger.error(f"Error in emergency stop listener callback: {e}")

    def is_triggered(self) -> bool:
        """Returns True if emergency stop is currently in an active halted state."""
        return self._stop_event.is_set()

    def reset(self) -> None:
        """Resets the emergency stop state to allow new actions."""
        with self._lock:
            self._reason = None
            self._stop_event.clear()
        self._audit_logger.log_event(event="EMERGENCY_STOP_RESET", status="RESUMED")

    def get_reason(self) -> Optional[str]:
        return self._reason

    def check_or_raise(self) -> None:
        """Helper to raise InterruptedError if emergency stop is active."""
        if self.is_triggered():
            raise InterruptedError(f"Operation aborted by Emergency Stop: {self._reason or 'Halted'}")


def get_emergency_stop() -> EmergencyStop:
    return EmergencyStop.get_instance()
