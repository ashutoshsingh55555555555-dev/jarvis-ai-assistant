"""Settings and preferences configuration modal for JARVIS."""

from __future__ import annotations
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from config.settings import get_settings, reload_settings


class SettingsDialog(tk.Toplevel):
    """Modal dialog allowing users to configure providers, models, security policies, and paths."""

    def __init__(self, parent):
        super().__init__(parent)
        self.settings = get_settings()
        self.title("JARVIS - System Configuration")
        self.geometry("560x650")
        self.configure(bg="#0f172a")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._init_ui()

    def _init_ui(self):
        # Header
        header = tk.Label(
            self,
            text="SYSTEM CONFIGURATION",
            font=("Segoe UI", 12, "bold"),
            fg="#00f0ff",
            bg="#0f172a",
            pady=12
        )
        header.pack(fill="x")

        # Scrollable container
        canvas = tk.Canvas(self, bg="#0f172a", highlightthickness=0)
        scrollbar = tk.Scrollbar(self, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg="#0f172a")

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True, padx=20)
        scrollbar.pack(side="right", fill="y")

        # --- FORM FIELDS ---
        self._create_section(scrollable_frame, "AI & MODEL ROUTING")
        self.var_provider = self._create_entry(scrollable_frame, "LLM Provider:", self.settings.llm_provider)
        self.var_gen_model = self._create_entry(scrollable_frame, "General Model:", self.settings.general_model)
        self.var_fast_model = self._create_entry(scrollable_frame, "Fast Model:", self.settings.fast_model)
        self.var_api_key = self._create_entry(scrollable_frame, "LLM API Key:", "***REDACTED***" if self.settings.llm_api_key else "")

        self._create_section(scrollable_frame, "VOICE & VISION HARDWARE")
        self.var_voice_enabled = self._create_check(scrollable_frame, "Enable Voice Subsystem (STT/TTS)", self.settings.voice_enabled)
        self.var_wake_word = self._create_entry(scrollable_frame, "Wake Phrase:", self.settings.assistant_wake_word)
        self.var_vision_enabled = self._create_check(scrollable_frame, "Enable Screen Vision Capture", self.settings.vision_enabled)

        self._create_section(scrollable_frame, "SECURITY & SANDBOX")
        self.var_policy = self._create_entry(scrollable_frame, "Confirmation Policy (SAFE|LOW_RISK|HIGH_RISK|CRITICAL):", self.settings.confirmation_policy)
        self.var_allowed_dirs = self._create_entry(scrollable_frame, "Allowed Directories (comma-separated):", self.settings.allowed_directories_raw)
        self.var_allowed_apps = self._create_entry(scrollable_frame, "Allowed Applications (comma-separated):", self.settings.allowed_apps_raw)

        self._create_section(scrollable_frame, "PRIVACY & STORAGE")
        self.var_privacy = self._create_check(scrollable_frame, "Privacy Mode (Suspend Cloud Telemetry/Vision)", self.settings.privacy_mode)
        self.var_mem_enabled = self._create_check(scrollable_frame, "Enable Long-Term Personal Memory", self.settings.memory_enabled)

        # Footer Buttons
        btn_frame = tk.Frame(self, bg="#0f172a", pady=16)
        btn_frame.pack(fill="x", side="bottom")

        btn_save = tk.Button(
            btn_frame,
            text="SAVE CONFIGURATION",
            bg="#0284c7",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            padx=16,
            pady=6,
            relief="flat",
            command=self._save_settings
        )
        btn_save.pack(side="right", padx=(10, 24))

        btn_cancel = tk.Button(
            btn_frame,
            text="CANCEL",
            bg="#334155",
            fg="#cbd5e1",
            font=("Segoe UI", 9),
            padx=12,
            pady=6,
            relief="flat",
            command=self.destroy
        )
        btn_cancel.pack(side="right")

    def _create_section(self, parent, title: str):
        lbl = tk.Label(
            parent,
            text=f"── {title} ──",
            font=("Segoe UI", 9, "bold"),
            fg="#38bdf8",
            bg="#0f172a",
            pady=8
        )
        lbl.pack(anchor="w", fill="x")

    def _create_entry(self, parent, label_text: str, default_val: str) -> tk.StringVar:
        f = tk.Frame(parent, bg="#0f172a", pady=3)
        f.pack(fill="x")
        lbl = tk.Label(f, text=label_text, font=("Segoe UI", 8), fg="#94a3b8", bg="#0f172a")
        lbl.pack(anchor="w")
        var = tk.StringVar(value=default_val)
        entry = tk.Entry(f, textvariable=var, font=("Consolas", 9), bg="#1e293b", fg="#f8fafc", insertbackground="white", bd=1, relief="solid")
        entry.pack(fill="x", ipady=3)
        return var

    def _create_check(self, parent, label_text: str, default_val: bool) -> tk.BooleanVar:
        var = tk.BooleanVar(value=default_val)
        cb = tk.Checkbutton(
            parent,
            text=label_text,
            variable=var,
            font=("Segoe UI", 8),
            fg="#e2e8f0",
            bg="#0f172a",
            selectcolor="#1e293b",
            activebackground="#0f172a",
            activeforeground="#00f0ff",
            pady=4
        )
        cb.pack(anchor="w")
        return var

    def _save_settings(self):
        # Update settings instance
        self.settings.llm_provider = self.var_provider.get().strip()
        self.settings.general_model = self.var_gen_model.get().strip()
        self.settings.fast_model = self.var_fast_model.get().strip()

        api_val = self.var_api_key.get().strip()
        if api_val and not api_val.startswith("***"):
            self.settings.llm_api_key = api_val

        self.settings.voice_enabled = self.var_voice_enabled.get()
        self.settings.assistant_wake_word = self.var_wake_word.get().strip()
        self.settings.vision_enabled = self.var_vision_enabled.get()
        self.settings.confirmation_policy = self.var_policy.get().strip().upper()
        self.settings.allowed_directories_raw = self.var_allowed_dirs.get().strip()
        self.settings.allowed_apps_raw = self.var_allowed_apps.get().strip()
        self.settings.privacy_mode = self.var_privacy.get()
        self.settings.memory_enabled = self.var_mem_enabled.get()

        messagebox.showinfo("JARVIS", "Configuration saved successfully.")
        self.destroy()
