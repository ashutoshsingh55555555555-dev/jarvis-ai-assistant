"""Premium desktop application GUI for JARVIS Personal AI Assistant."""

from __future__ import annotations
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import queue
import time
from typing import Optional
from config.settings import get_settings
from core.assistant import JarvisAssistant
from ui.components.status_bar import StatusBarHUD
from ui.components.chat_view import ChatView
from ui.components.voice_visualizer import VoiceVisualizerHUD
from ui.components.settings_dialog import SettingsDialog
from security.emergency_stop import get_emergency_stop
from security.permission_manager import get_permission_manager, RiskLevel


class JarvisDesktopApp:
    """
    Main desktop application window providing a ChatGPT-level conversational interface,
    multilingual Hinglish voice interaction, and real-time system HUD.
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = get_settings()
        self.assistant = JarvisAssistant()
        self.emergency_stop = get_emergency_stop()
        self.perm_mgr = get_permission_manager()

        # Thread-safe UI task queue
        self._ui_queue: queue.Queue = queue.Queue()
        self._last_diag_fetch_time: float = 0.0
        self._cached_diag: dict = {}
        self._is_processing: bool = False

        # Connect GUI confirmation callback for security-gated actions
        self.perm_mgr.set_confirmation_callback(self._gui_confirmation_callback)

        # Hook voice command handler and state callbacks for hands-free loop
        self.assistant.voice.set_command_handler(self._on_voice_command_received)
        self.assistant.voice.set_state_callback(self._on_voice_state_changed)

        self._setup_window()
        self._build_layout()
        self._bind_events()
        self._drain_ui_queue()
        self._refresh_status()
        self._refresh_sessions_list()

        # Initial welcome screen
        self.chat_view.show_welcome(self.settings.user_name)

        # Auto-enter hands-free Standby mode if microphone is available
        if self.assistant.voice.stt.is_available():
            self.assistant.voice.start_hands_free()
            self._update_voice_hint("Standby active: Say 'Hey Jarvis' or click Listen.")

    def _post_ui_task(self, func, *args, **kwargs):
        """Thread-safe enqueueing of UI updates onto the main Tkinter thread."""
        self._ui_queue.put((func, args, kwargs))

    def _drain_ui_queue(self):
        """Drains and executes all queued UI tasks on the main Tkinter thread."""
        try:
            while not self._ui_queue.empty():
                func, args, kwargs = self._ui_queue.get_nowait()
                try:
                    func(*args, **kwargs)
                except Exception as e:
                    print(f"[UI_QUEUE_ERROR] Error executing UI task: {e}")
        finally:
            self.root.after(20, self._drain_ui_queue)

    def _setup_window(self):
        self.root.title(f"{self.settings.assistant_name} — Conversational AI & Automation HUD [v8.0]")
        self.root.geometry("1080x760")
        self.root.minsize(880, 600)
        self.root.configure(bg="#070b14")

    def _build_layout(self):
        # Master Horizontal Split: Left Sidebar (Navigation & Sessions) + Right Main (HUD, Chat & Input)
        self.master_split = tk.Frame(self.root, bg="#070b14")
        self.master_split.pack(fill="both", expand=True)

        # -------------------------------------------------------------
        # A. LEFT SIDEBAR (Width 240px)
        # -------------------------------------------------------------
        self.sidebar = tk.Frame(self.master_split, bg="#0b1120", width=240, bd=0)
        self.sidebar.pack(side="left", fill="y", padx=(0, 1))
        self.sidebar.pack_propagate(False)

        # 1. Branding Header
        brand_frame = tk.Frame(self.sidebar, bg="#0b1120", pady=14, padx=14)
        brand_frame.pack(fill="x")

        lbl_logo = tk.Label(
            brand_frame,
            text="⚡ JARVIS AI",
            font=("Segoe UI", 13, "bold"),
            fg="#00f0ff",
            bg="#0b1120"
        )
        lbl_logo.pack(anchor="w")

        lbl_sub = tk.Label(
            brand_frame,
            text="Conversational Core • v8.0",
            font=("Segoe UI", 8),
            fg="#64748b",
            bg="#0b1120"
        )
        lbl_sub.pack(anchor="w", pady=(2, 0))

        # 2. New Chat Button
        btn_new_chat = tk.Button(
            self.sidebar,
            text="+ NEW CHAT",
            font=("Segoe UI", 9, "bold"),
            bg="#0284c7",
            fg="white",
            activebackground="#0369a1",
            activeforeground="white",
            relief="flat",
            bd=0,
            pady=7,
            cursor="hand2",
            command=self._on_new_chat
        )
        btn_new_chat.pack(fill="x", padx=12, pady=(0, 10))

        # 3. Recent Sessions (Chat History)
        lbl_history = tk.Label(
            self.sidebar,
            text="RECENT SESSIONS",
            font=("Segoe UI", 8, "bold"),
            fg="#94a3b8",
            bg="#0b1120",
            padx=12
        )
        lbl_history.pack(anchor="w", pady=(6, 4))

        sessions_frame = tk.Frame(self.sidebar, bg="#070b14", bd=1, relief="solid")
        sessions_frame.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        self.session_listbox = tk.Listbox(
            sessions_frame,
            bg="#070b14",
            fg="#cbd5e1",
            selectbackground="#0284c7",
            selectforeground="#ffffff",
            font=("Segoe UI", 8),
            bd=0,
            highlightthickness=0,
            activestyle="none"
        )
        session_scroll = tk.Scrollbar(sessions_frame, command=self.session_listbox.yview, bg="#070b14", width=8)
        self.session_listbox.configure(yscrollcommand=session_scroll.set)
        session_scroll.pack(side="right", fill="y")
        self.session_listbox.pack(side="left", fill="both", expand=True)
        self.session_listbox.bind("<Double-Button-1>", self._on_session_selected)

        # 4. Quick Action Tools Frame
        tools_lbl = tk.Label(
            self.sidebar,
            text="CONTROLS & SHORTCUTS",
            font=("Segoe UI", 8, "bold"),
            fg="#94a3b8",
            bg="#0b1120",
            padx=12
        )
        tools_lbl.pack(anchor="w", pady=(2, 4))

        self.btn_mute = self._create_sidebar_btn("🔊 MUTE SPEAKER", self._toggle_mute, fg="#e2e8f0")
        is_hf = self.assistant.voice.is_hands_free()
        self.btn_hands_free = self._create_sidebar_btn(
            "🎙️ HANDS-FREE: ON" if is_hf else "🎙️ HANDS-FREE: OFF",
            self._toggle_hands_free,
            fg="#10b981" if is_hf else "#cbd5e1"
        )
        self._create_sidebar_btn("🧹 CLEAR CHAT", self._on_clear_chat_clicked, fg="#cbd5e1")
        self._create_sidebar_btn("📥 EXPORT CHAT", self._on_export_chat_clicked, fg="#cbd5e1")
        self._create_sidebar_btn("🧠 STORED MEMORY", self._view_memory, fg="#cbd5e1")
        self._create_sidebar_btn("👁️ SCREEN VISION", self._trigger_vision, fg="#cbd5e1")
        self._create_sidebar_btn("⚙️ SETTINGS", self._open_settings, fg="#cbd5e1")

        # 5. Emergency Stop & Reset (Pushed to bottom of sidebar)
        self.btn_emergency = tk.Button(
            self.sidebar,
            text="🚨 EMERGENCY STOP\n[ESC]",
            font=("Segoe UI", 9, "bold"),
            bg="#991b1b",
            fg="white",
            activebackground="#b91c1c",
            activeforeground="white",
            relief="flat",
            bd=0,
            pady=8,
            cursor="hand2",
            command=self._on_emergency_stop_clicked
        )
        self.btn_emergency.pack(fill="x", padx=12, pady=(10, 4), side="bottom")

        self.btn_reset = tk.Button(
            self.sidebar,
            text="CLEAR STOP / RESET",
            font=("Segoe UI", 8),
            bg="#1e293b",
            fg="#cbd5e1",
            activebackground="#334155",
            activeforeground="white",
            relief="flat",
            bd=0,
            pady=4,
            cursor="hand2",
            command=self._on_reset_clicked
        )
        self.btn_reset.pack(fill="x", padx=12, pady=(0, 8), side="bottom")

        # 6. Bottom Connection Status Pill
        self.status_pill = tk.Frame(self.sidebar, bg="#0d1527", pady=6, padx=8)
        self.status_pill.pack(fill="x", padx=12, pady=(0, 8), side="bottom")

        self.lbl_conn_dot = tk.Label(self.status_pill, text="●", font=("Segoe UI", 9), fg="#10b981", bg="#0d1527")
        self.lbl_conn_dot.pack(side="left", padx=(0, 4))
        self.lbl_conn_text = tk.Label(
            self.status_pill,
            text=f"{self.settings.llm_provider.upper()} ONLINE",
            font=("Segoe UI", 8, "bold"),
            fg="#38bdf8",
            bg="#0d1527"
        )
        self.lbl_conn_text.pack(side="left")

        # -------------------------------------------------------------
        # B. RIGHT MAIN CONTAINER
        # -------------------------------------------------------------
        self.main_container = tk.Frame(self.master_split, bg="#070b14")
        self.main_container.pack(side="right", fill="both", expand=True)

        # Top Status HUD
        self.hud = StatusBarHUD(self.main_container)
        self.hud.pack(fill="x", side="top")

        # Chat View (Expands to fill)
        self.chat_view = ChatView(self.main_container, on_prompt_click=self._submit_text)
        self.chat_view.pack(fill="both", expand=True, padx=10, pady=(6, 4))

        # Bottom Audio Visualization & Input Area
        self.bottom_container = tk.Frame(self.main_container, bg="#070b14")
        self.bottom_container.pack(fill="x", side="bottom", padx=10, pady=(0, 8))

        # Voice Activity Waveform Strip
        self.waveform_strip = tk.Frame(self.bottom_container, bg="#0d1527", bd=1, relief="ridge", pady=3, padx=8)
        self.waveform_strip.pack(fill="x", pady=(0, 6))

        self.visualizer = VoiceVisualizerHUD(self.waveform_strip, width=110, height=26)
        self.visualizer.pack(side="left", padx=(0, 10))

        self.lbl_voice_hint = tk.Label(
            self.waveform_strip,
            text="Voice Standby: Say 'Hey Jarvis' or click Listen below.",
            font=("Segoe UI", 8),
            fg="#94a3b8",
            bg="#0d1527"
        )
        self.lbl_voice_hint.pack(side="left")

        self.lbl_voice_badge = tk.Label(
            self.waveform_strip,
            text="MIC: READY",
            font=("Segoe UI", 8, "bold"),
            fg="#10b981",
            bg="#162238",
            padx=6,
            pady=1
        )
        self.lbl_voice_badge.pack(side="right")

        # Input Box + Controls Row
        self.input_row = tk.Frame(self.bottom_container, bg="#070b14")
        self.input_row.pack(fill="x")

        # Multiline text input for ChatGPT-like editing (Shift+Enter for newline, Enter to send)
        self.entry_input = tk.Text(
            self.input_row,
            height=2,
            font=("Segoe UI", 10),
            bg="#0d1527",
            fg="#f8fafc",
            insertbackground="#00f0ff",
            bd=1,
            relief="solid",
            padx=10,
            pady=8,
            wrap="word"
        )
        self.entry_input.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry_input.focus_set()

        # Action Buttons
        self.btn_mic = tk.Button(
            self.input_row,
            text="🎙️ LISTEN",
            font=("Segoe UI", 9, "bold"),
            bg="#1e293b",
            fg="#38bdf8",
            activebackground="#0284c7",
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            cursor="hand2",
            command=self._on_mic_clicked
        )
        self.btn_mic.pack(side="left", padx=(0, 6))

        self.btn_send = tk.Button(
            self.input_row,
            text="SEND ▶",
            font=("Segoe UI", 9, "bold"),
            bg="#0284c7",
            fg="white",
            activebackground="#0369a1",
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=16,
            pady=8,
            cursor="hand2",
            command=self._on_send_pressed
        )
        self.btn_send.pack(side="right")

    def _create_sidebar_btn(self, text: str, cmd, fg: str = "#cbd5e1"):
        btn = tk.Button(
            self.sidebar,
            text=text,
            font=("Segoe UI", 8, "bold"),
            bg="#162238",
            fg=fg,
            activebackground="#1e293b",
            activeforeground="white",
            relief="flat",
            bd=0,
            pady=5,
            anchor="w",
            padx=10,
            cursor="hand2",
            command=cmd
        )
        btn.pack(fill="x", padx=12, pady=2)
        return btn

    def _bind_events(self):
        # Enter key triggers send; Shift+Enter creates a newline
        self.entry_input.bind("<Return>", self._on_entry_key)
        # Global ESC emergency stop binding
        self.root.bind("<Escape>", lambda e: self._on_emergency_stop_clicked())

    def _on_entry_key(self, event):
        """Intercepts Return: Shift+Return inserts newline, Return sends prompt."""
        if event.state & 0x0001:  # Shift held down
            return  # Allow standard newline
        self._on_send_pressed()
        return "break"  # Suppress default newline insertion

    def _refresh_status(self):
        """Periodic status update loop running cleanly without blocking UI."""
        now = time.time()
        # Diagnostic metadata cache update interval: 2.0s
        if (now - self._last_diag_fetch_time > 2.0) or not self._cached_diag:
            self._cached_diag = self.assistant.get_status()
            self._last_diag_fetch_time = now

            # Update connection pill
            p_status = self._cached_diag.get("provider_status", "UNKNOWN")
            if p_status == "AVAILABLE":
                self.lbl_conn_dot.config(fg="#10b981")
                self.lbl_conn_text.config(text=f"{self.settings.llm_provider.upper()} ONLINE", fg="#38bdf8")
            else:
                self.lbl_conn_dot.config(fg="#ef4444")
                self.lbl_conn_text.config(text=f"{self.settings.llm_provider.upper()} OFFLINE", fg="#f87171")

        state = "HALTED" if self.emergency_stop.is_triggered() else self.assistant.status
        self.hud.update_hud(state, self._cached_diag)
        self.root.after(300, self._refresh_status)

    def _refresh_sessions_list(self):
        """Populates the sidebar recent conversations listbox with human-friendly titles."""
        self.session_listbox.delete(0, "end")
        self._stored_sessions_cache = self.assistant.list_stored_sessions_detailed()
        if not self._stored_sessions_cache:
            self.session_listbox.insert("end", "(No saved sessions)")
            return

        for item in self._stored_sessions_cache[:20]:
            title = item.get("title") or item.get("session_id", "")[:22]
            if len(title) > 22:
                title = f"{title[:20]}..."
            self.session_listbox.insert("end", f"💬 {title}")

    def _on_session_selected(self, event):
        """Loads a session when double-clicked in the listbox."""
        sel = self.session_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        cache = getattr(self, "_stored_sessions_cache", [])
        if idx >= len(cache):
            return

        target_sid = cache[idx]["session_id"]
        msgs = self.assistant.load_stored_session(target_sid)
        if msgs is not None:
            self.chat_view.clear()
            for m in msgs:
                self.chat_view.append_message(m.get("role", "user"), m.get("content", ""))
            self._update_voice_hint(f"Loaded: '{cache[idx].get('title', target_sid)}'")

    def _on_export_chat_clicked(self):
        """Exports active chat transcript as a Markdown document."""
        if not self.assistant.context or not self.assistant.context.messages:
            messagebox.showinfo("Export Chat", "No active conversation to export.")
            return

        from tkinter import filedialog
        default_file = f"jarvis_chat_{time.strftime('%Y%m%d_%H%M%S')}.md"
        filepath = filedialog.asksaveasfilename(
            defaultextension=".md",
            filetypes=[("Markdown Document", "*.md"), ("Text Document", "*.txt"), ("All Files", "*.*")],
            initialfile=default_file,
            title="Export Conversation History"
        )
        if filepath:
            try:
                content = self.assistant.export_active_session_markdown()
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                messagebox.showinfo("Export Successful", f"Conversation history saved to:\n{filepath}")
            except Exception as e:
                messagebox.showerror("Export Error", f"Failed to save file: {e}")

    def _on_new_chat(self):
        """Archives current conversation if non-empty, and initializes a fresh session."""
        self.assistant.start_new_session()
        self.chat_view.show_welcome(self.settings.user_name)
        self._refresh_sessions_list()
        self._update_voice_hint("Started new session. Ready for questions.")

    def _on_clear_chat_clicked(self):
        """Prompts confirmation before clearing active chat."""
        confirm = messagebox.askyesno(
            "Clear Active Conversation",
            "Are you sure you want to clear the active conversation history?",
            icon="question"
        )
        if confirm:
            self.assistant.clear_current_session()
            self.chat_view.clear()
            self.chat_view.append_message("system", "Active conversation cleared.")

    def _submit_text(self, text: str):
        """Submits prompt directly to AI processing (e.g. from prompt pill click)."""
        clean = text.strip()
        if not clean:
            return
        self.chat_view.append_message("user", clean)
        self.chat_view.show_thinking()
        threading.Thread(target=self._process_message_worker, args=(clean,), daemon=True).start()

    def _on_send_pressed(self):
        text = self.entry_input.get("1.0", "end-1c").strip()
        if not text or self._is_processing:
            return

        self.entry_input.delete("1.0", "end")
        self.chat_view.append_message("user", text)
        self.chat_view.show_thinking()

        # Dispatch async to avoid freezing UI
        threading.Thread(target=self._process_message_worker, args=(text,), daemon=True).start()

    def _process_message_worker(self, text: str, resume_hands_free: bool = False):
        self._is_processing = True
        streamed = False

        def _on_token(token: str):
            nonlocal streamed
            streamed = True
            self._post_ui_task(self.chat_view.append_stream_token, token)

        def _on_ready(resp: str):
            if not streamed:
                self._post_ui_task(self.chat_view.append_message, "assistant", resp)
            else:
                self._post_ui_task(self.chat_view.finish_assistant_streaming)

        try:
            response = self.assistant.process_text(text, on_text_ready=_on_ready, on_token=_on_token)
            if not streamed:
                self._post_ui_task(self.chat_view.append_message, "assistant", response)
        except Exception as e:
            self._post_ui_task(self.chat_view.append_message, "system", f"Processing error: {e}")
        finally:
            self._is_processing = False

        if resume_hands_free:
            while self.assistant.voice.is_speaking():
                time.sleep(0.05)
            time.sleep(0.3)
            self.assistant.voice.start_hands_free()

    def _on_emergency_stop_clicked(self):
        self.emergency_stop.trigger("User clicked Emergency Stop button")
        self._post_ui_task(
            self.chat_view.append_message,
            "system",
            "EMERGENCY STOP TRIGGERED: All background automation, tasks, and speech have been halted."
        )
        self._update_voice_hint("EMERGENCY STOP ACTIVE: Click 'CLEAR STOP / RESET' to resume.")

    def _on_reset_clicked(self):
        self.emergency_stop.reset()
        self._post_ui_task(
            self.chat_view.append_message,
            "system",
            "Emergency Stop cleared. Ready for new operations."
        )
        self._update_voice_hint("Standby active: Say 'Hey Jarvis' or click Listen.")

    def _on_voice_state_changed(self, state):
        """Dispatches voice state update to main GUI thread via thread-safe queue."""
        self._post_ui_task(self._apply_voice_state_ui, state)

    def _apply_voice_state_ui(self, state):
        """Updates GUI buttons, indicators, and audio waveform to reflect the real-time voice state."""
        state_str = state.value if hasattr(state, "value") else str(state)

        # 1. Update visualizer canvas state
        self.visualizer.set_state(state)

        # 2. Update Input Bar button & Hint text
        if state_str == "STANDBY":
            self.btn_mic.config(text="👂 STANDBY...", bg="#0f766e", fg="white")
            self.lbl_voice_badge.config(text="MIC: STANDBY", fg="#2dd4bf")
            self._update_voice_hint("Standby active: Say 'Hey Jarvis' to wake.")
        elif state_str == "LISTENING":
            self.btn_mic.config(text="🔴 LISTENING...", bg="#be123c", fg="white")
            self.lbl_voice_badge.config(text="MIC: CAPTURING", fg="#f87171")
            self._update_voice_hint("Listening to speech... Speak clearly.")
        elif state_str == "PROCESSING":
            self.btn_mic.config(text="⏳ THINKING...", bg="#854d0e", fg="white")
            self.lbl_voice_badge.config(text="AI: THINKING", fg="#fbbf24")
            self._update_voice_hint("Recognizing and synthesizing response...")
        elif state_str == "SPEAKING":
            self.btn_mic.config(text="🔊 SPEAKING...", bg="#065f46", fg="white")
            self.lbl_voice_badge.config(text="AUDIO: SPEAKING", fg="#34d399")
            self._update_voice_hint("JARVIS is speaking... Say 'Stop' to interrupt.")
        else:
            self.btn_mic.config(text="🎙️ LISTEN", bg="#1e293b", fg="#38bdf8")
            self.lbl_voice_badge.config(text="MIC: IDLE", fg="#94a3b8")
            self._update_voice_hint("Microphone ready. Click LISTEN or type message.")

        # 3. Update Console Hands-Free button
        is_hf = self.assistant.voice.is_hands_free()
        if hasattr(self, "btn_hands_free"):
            if is_hf:
                self.btn_hands_free.config(text="🎙️ HANDS-FREE: ON", fg="#10b981")
            else:
                self.btn_hands_free.config(text="🎙️ HANDS-FREE: OFF", fg="#cbd5e1")

    def _update_voice_hint(self, text: str):
        if hasattr(self, "lbl_voice_hint"):
            self.lbl_voice_hint.config(text=text)

    def _toggle_hands_free(self):
        """Toggles continuous hands-free wake-word listening."""
        if self.assistant.voice.is_hands_free():
            self.assistant.voice.stop_hands_free()
            self.chat_view.append_message("system", "Hands-free voice listener stopped.")
            self._update_voice_hint("Hands-free listener paused.")
        else:
            if not self.assistant.voice.stt.is_available():
                messagebox.showwarning("Voice Input", "Microphone/STT subsystem is not available.")
                return
            started = self.assistant.voice.start_hands_free()
            if started:
                self.chat_view.append_message("system", "Hands-free voice standby active. Say 'Hey Jarvis' anytime.")
                self._update_voice_hint("Hands-free active. Say 'Hey Jarvis'.")
            else:
                self.chat_view.append_message("system", "Could not activate hands-free voice listener.")

    def _on_mic_clicked(self):
        """Triggers a single-turn voice listening operation when hands-free is inactive."""
        if self.emergency_stop.is_triggered():
            self.chat_view.append_message("system", "Cannot listen: Emergency Stop is active.")
            return

        if not self.assistant.voice.stt.is_available():
            messagebox.showwarning("Voice Input", "Microphone/STT subsystem is not available.")
            return

        # If hands-free is already active, do not spawn a competing listener
        if self.assistant.voice.is_hands_free():
            self.chat_view.append_message("system", "Hands-free is active. Speak 'Hey Jarvis' or click [🎙️ HANDS-FREE: ON] to pause.")
            return

        self.btn_mic.config(text="🔴 LISTENING...", bg="#be123c", fg="white")
        self.chat_view.append_message("system", "Listening for your voice command (speak now)...")
        threading.Thread(target=self._listen_worker, daemon=True).start()

    def _listen_worker(self):
        """Worker thread listening to microphone without blocking UI."""
        try:
            transcription = self.assistant.voice.listen_once(timeout_sec=5.0)
            self._post_ui_task(self._on_voice_transcribed, transcription)
        except Exception:
            self._post_ui_task(self._on_voice_transcribed, None)

    def _on_voice_transcribed(self, transcription: Optional[str]):
        """Callback on UI thread after single-turn microphone listening finishes."""
        if transcription:
            self.chat_view.append_message("user", f"🎙️ {transcription}")
            self.chat_view.show_thinking()
            threading.Thread(
                target=self._process_message_worker,
                args=(transcription,),
                daemon=True
            ).start()
        else:
            self.chat_view.append_message("system", "No speech detected (timeout or silence).")

    def _on_voice_command_received(self, command: str):
        """Callback executed on background thread when hands-free speech is recognized."""
        if not command or not command.strip():
            return

        try:
            # 1. Update UI chat with user speech immediately
            self._post_ui_task(self.chat_view.append_message, "user", f"🎙️ {command}")
            self._post_ui_task(self.chat_view.show_thinking)

            # 2. Process query through Assistant with streaming & immediate display
            streamed = False
            def _on_token(tok: str):
                nonlocal streamed
                streamed = True
                self._post_ui_task(self.chat_view.append_stream_token, tok)

            def _on_ready(resp: str):
                if not streamed:
                    self._post_ui_task(self.chat_view.append_message, "assistant", resp)
                else:
                    self._post_ui_task(self.chat_view.finish_assistant_streaming)

            response = self.assistant.process_text(command, on_text_ready=_on_ready, on_token=_on_token)
            if not streamed:
                self._post_ui_task(self.chat_view.append_message, "assistant", response)

            # 3. Wait for audio output to finish speaking before returning to listening loop
            while self.assistant.voice.is_speaking():
                time.sleep(0.05)
        except Exception as e:
            self._post_ui_task(self.chat_view.append_message, "system", f"Voice processing error: {e}")

    def _toggle_mute(self):
        if self.assistant.voice.is_muted():
            self.assistant.voice.unmute()
            self.chat_view.append_message("system", "Voice output (speaker) unmuted.")
            if hasattr(self, "btn_mute"):
                self.btn_mute.config(text="🔊 MUTE SPEAKER", fg="#e2e8f0")
        else:
            self.assistant.voice.mute()
            self.chat_view.append_message("system", "Voice output (speaker) muted.")
            if hasattr(self, "btn_mute"):
                self.btn_mute.config(text="🔇 UNMUTE SPEAKER", fg="#f59e0b")

    def _view_memory(self):
        mem = self.assistant.memory.list_all()
        if not mem:
            messagebox.showinfo("Memory Store", "No personal facts or preferences stored.")
            return

        lines = [f"• {k}: {v['value']} ({v['category']})" for k, v in mem.items()]
        messagebox.showinfo("Stored Personal Facts", "\n".join(lines))

    def _trigger_vision(self):
        threading.Thread(
            target=lambda: self._post_ui_task(
                self.chat_view.append_message,
                "assistant",
                self.assistant.process_text("What is on my screen?")
            ),
            daemon=True
        ).start()

    def _open_settings(self):
        SettingsDialog(self.root)

    def _gui_confirmation_callback(self, description: str, target: str, risk_level: RiskLevel) -> bool:
        """Modal dialog requesting user confirmation for High-Risk or Critical actions."""
        return messagebox.askyesno(
            f"SECURITY CONFIRMATION [{risk_level.value}]",
            f"ACTION: {description}\n"
            f"TARGET: {target}\n\n"
            f"Do you authorize this operation to proceed?",
            icon="warning" if risk_level == RiskLevel.HIGH_RISK else "error"
        )


def launch_desktop_gui():
    """Entry point for running the GUI."""
    root = tk.Tk()
    app = JarvisDesktopApp(root)
    root.mainloop()
