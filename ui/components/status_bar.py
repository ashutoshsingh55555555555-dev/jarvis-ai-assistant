"""Futuristic HUD Status Bar component for JARVIS desktop interface."""

from __future__ import annotations
import tkinter as tk
from tkinter import ttk
from typing import Dict, Any


class StatusBarHUD(tk.Frame):
    """Futuristic HUD displaying assistant state, active models, hardware flags, and security levels."""

    STATUS_COLORS = {
        "IDLE": "#38bdf8",          # Cyan blue
        "LISTENING": "#a855f7",     # Neon Purple
        "THINKING": "#eab308",      # Amber Gold
        "EXECUTING": "#06b6d4",     # Teal
        "SPEAKING": "#10b981",      # Emerald Green
        "HALTED": "#ef4444",        # Alert Red
        "ERROR": "#f43f5e"          # Rose
    }

    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg="#0d1527", bd=1, relief="ridge", **kwargs)
        self._last_state: str = ""
        self._last_model_str: str = ""
        self._last_sec: str = ""
        self._last_mem: Optional[bool] = None
        self._last_vis: Optional[bool] = None
        self._last_voice_txt: str = ""
        self._last_spk_txt: str = ""
        self._init_ui()

    def _init_ui(self):
        # 1. State indicator (dot + text)
        self.state_frame = tk.Frame(self, bg="#0d1527")
        self.state_frame.pack(side="left", padx=12, pady=6)

        self.canvas_dot = tk.Canvas(self.state_frame, width=14, height=14, bg="#0d1527", highlightthickness=0)
        self.canvas_dot.pack(side="left", padx=(0, 6))
        self.dot = self.canvas_dot.create_oval(2, 2, 12, 12, fill="#38bdf8", outline="")

        self.lbl_state = tk.Label(
            self.state_frame,
            text="STATUS: IDLE",
            font=("Segoe UI", 9, "bold"),
            fg="#38bdf8",
            bg="#0d1527"
        )
        self.lbl_state.pack(side="left")

        # 2. Model pill
        self.lbl_model = tk.Label(
            self,
            text="MODEL: Llama-3.3-70b (groq)",
            font=("Consolas", 8),
            fg="#94a3b8",
            bg="#0d1527"
        )
        self.lbl_model.pack(side="left", padx=16)

        # 3. Right side: Hardware & Security badges
        self.right_frame = tk.Frame(self, bg="#0d1527")
        self.right_frame.pack(side="right", padx=12)

        self.lbl_sec = tk.Label(
            self.right_frame,
            text="🛡️ POLICY: HIGH_RISK",
            font=("Segoe UI", 8, "bold"),
            fg="#38bdf8",
            bg="#162238",
            padx=8,
            pady=2
        )
        self.lbl_sec.pack(side="right", padx=4)

        self.lbl_mem = tk.Label(
            self.right_frame,
            text="🧠 MEM: ON",
            font=("Segoe UI", 8),
            fg="#10b981",
            bg="#162238",
            padx=6,
            pady=2
        )
        self.lbl_mem.pack(side="right", padx=4)

        self.lbl_vis = tk.Label(
            self.right_frame,
            text="👁️ VIS: OFF",
            font=("Segoe UI", 8),
            fg="#64748b",
            bg="#162238",
            padx=6,
            pady=2
        )
        self.lbl_vis.pack(side="right", padx=4)

        self.lbl_speaker = tk.Label(
            self.right_frame,
            text="🔊 SPK: ON",
            font=("Segoe UI", 8),
            fg="#10b981",
            bg="#162238",
            padx=6,
            pady=2
        )
        self.lbl_speaker.pack(side="right", padx=4)

        self.lbl_voice = tk.Label(
            self.right_frame,
            text="🎙️ MIC: READY",
            font=("Segoe UI", 8),
            fg="#38bdf8",
            bg="#162238",
            padx=6,
            pady=2
        )
        self.lbl_voice.pack(side="right", padx=4)

    def update_hud(self, state: str, diagnostics: Dict[str, Any]):
        """Updates real-time HUD elements only when values change to eliminate redraw overhead."""
        norm_state = state.upper()
        if norm_state != self._last_state:
            self._last_state = norm_state
            color = self.STATUS_COLORS.get(norm_state, "#38bdf8")
            self.canvas_dot.itemconfig(self.dot, fill=color)
            self.lbl_state.config(text=f"STATUS: {norm_state}", fg=color)

        prov = diagnostics.get("llm_provider", "local")
        model = diagnostics.get("general_model", "default")
        model_str = f"MODEL: {model} ({prov})"
        if model_str != self._last_model_str:
            self._last_model_str = model_str
            self.lbl_model.config(text=model_str)

        # Security policy
        sec = diagnostics.get("confirmation_policy", "HIGH_RISK")
        if sec != self._last_sec:
            self._last_sec = sec
            self.lbl_sec.config(text=f"🛡️ POLICY: {sec}")

        # Memory
        mem_active = diagnostics.get("memory_enabled", True)
        if mem_active != self._last_mem:
            self._last_mem = mem_active
            self.lbl_mem.config(
                text="🧠 MEM: ON" if mem_active else "🧠 MEM: OFF",
                fg="#10b981" if mem_active else "#64748b"
            )

        # Vision
        vis_active = diagnostics.get("vision_enabled", False)
        if vis_active != self._last_vis:
            self._last_vis = vis_active
            self.lbl_vis.config(
                text="👁️ VIS: ON" if vis_active else "👁️ VIS: OFF",
                fg="#06b6d4" if vis_active else "#64748b"
            )

        # Microphone input status
        voice_state = str(diagnostics.get("voice_state", "OFF")).upper()
        stt_avail = diagnostics.get("stt_available", False)
        if not stt_avail:
            v_txt, v_col = "🎙️ MIC: OFF", "#64748b"
        elif voice_state == "STANDBY":
            v_txt, v_col = "🎙️ MIC: STANDBY", "#38bdf8"
        elif voice_state == "LISTENING":
            v_txt, v_col = "🎙️ MIC: LISTENING", "#f43f5e"
        elif voice_state == "PROCESSING":
            v_txt, v_col = "🎙️ MIC: PROCESSING", "#eab308"
        elif voice_state == "SPEAKING":
            v_txt, v_col = "🎙️ MIC: SPEAKING", "#10b981"
        else:
            v_txt, v_col = "🎙️ MIC: READY", "#94a3b8"

        if v_txt != self._last_voice_txt:
            self._last_voice_txt = v_txt
            self.lbl_voice.config(text=v_txt, fg=v_col)

        # Speaker output status
        is_muted = diagnostics.get("voice_muted", False)
        spk_txt, spk_col = ("🔇 SPK: MUTED", "#f59e0b") if is_muted else ("🔊 SPK: ON", "#10b981")
        if spk_txt != self._last_spk_txt:
            self._last_spk_txt = spk_txt
            self.lbl_speaker.config(text=spk_txt, fg=spk_col)
