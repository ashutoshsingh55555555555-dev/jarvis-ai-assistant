"""Futuristic audio waveform and voice activity visualizer for JARVIS."""

from __future__ import annotations
import tkinter as tk
import math
import random
import time
from typing import Optional
from voice.voice_manager import VoiceState


class VoiceVisualizerHUD(tk.Frame):
    """
    Renders an animated multi-bar audio activity visualizer reflecting
    STANDBY, LISTENING, PROCESSING, and SPEAKING states in real time.
    """

    STATE_PALETTES = {
        "STANDBY": ("#0f766e", "#14b8a6", "#2dd4bf"),     # Subtle teal/cyan
        "LISTENING": ("#0284c7", "#00f0ff", "#38bdf8"),   # Dynamic neon cyan/sky
        "PROCESSING": ("#d97706", "#f59e0b", "#fbbf24"),  # Undulating amber
        "SPEAKING": ("#059669", "#10b981", "#34d399"),    # Rhythmic emerald
        "OFF": ("#334155", "#475569", "#64748b")          # Muted slate
    }

    def __init__(self, parent, width: int = 140, height: int = 36, **kwargs):
        super().__init__(parent, bg="#0d1527", **kwargs)
        self.width = width
        self.height = height
        self._state_str = "STANDBY"
        self._phase = 0.0
        self._num_bars = 7
        self._bar_heights = [4.0] * self._num_bars
        self._animating = True

        self.canvas = tk.Canvas(
            self,
            width=self.width,
            height=self.height,
            bg="#0d1527",
            highlightthickness=0
        )
        self.canvas.pack(fill="both", expand=True)
        self._bars = []
        self._init_bars()
        self._animate()

    def _init_bars(self):
        """Initializes canvas bar rectangles."""
        bar_w = 4
        gap = (self.width - (self._num_bars * bar_w)) / (self._num_bars + 1)
        mid_y = self.height / 2

        self._bar_x = []
        for i in range(self._num_bars):
            x = gap + i * (bar_w + gap)
            self._bar_x.append(x)
            rect = self.canvas.create_rectangle(
                x, mid_y - 2, x + bar_w, mid_y + 2,
                fill="#38bdf8", outline=""
            )
            self._bars.append(rect)

    def set_state(self, state: VoiceState | str):
        """Updates active visualization state."""
        self._state_str = state.value.upper() if hasattr(state, "value") else str(state).upper()

    def _animate(self):
        """Timer callback driving waveform animation."""
        if not self.winfo_exists():
            return

        self._phase += 0.25
        mid_y = self.height / 2
        colors = self.STATE_PALETTES.get(self._state_str, self.STATE_PALETTES["STANDBY"])
        primary_color = colors[1]

        for i in range(self._num_bars):
            rect = self._bars[i]
            x = self._bar_x[i]

            if self._state_str == "LISTENING":
                # High-energy dynamic speech fluctuation
                factor = math.sin(self._phase * 1.4 + i * 0.9) * 0.5 + 0.5
                noise = random.uniform(0.1, 0.5)
                h = max(4.0, (factor * 0.7 + noise * 0.3) * (self.height - 6))
                bar_color = colors[i % len(colors)]
            elif self._state_str == "SPEAKING":
                # Smooth rhythmic pulsing
                factor = (math.sin(self._phase * 1.8 + i * 0.75) + 1.0) / 2.0
                h = max(4.0, factor * (self.height - 8))
                bar_color = colors[i % len(colors)]
            elif self._state_str == "PROCESSING":
                # Traveling amber wave
                factor = (math.sin(self._phase * 0.9 - i * 0.6) + 1.0) / 2.0
                h = max(3.0, factor * (self.height - 12))
                bar_color = primary_color
            elif self._state_str == "STANDBY":
                # Gentle ambient idle breathing
                factor = (math.sin(self._phase * 0.4 + i * 0.3) + 1.0) / 2.0
                h = max(3.0, 3.0 + factor * 5.0)
                bar_color = primary_color
            else:
                h = 2.0
                bar_color = colors[0]

            self.canvas.coords(rect, x, mid_y - h / 2, x + 4, mid_y + h / 2)
            self.canvas.itemconfig(rect, fill=bar_color)

        self.after(50, self._animate)

