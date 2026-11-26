"""Futuristic scrollable chat history component for JARVIS with Markdown & streaming support."""

from __future__ import annotations
import tkinter as tk
from tkinter import font as tkfont
from datetime import datetime
import re
from typing import Optional, Callable


class ChatView(tk.Frame):
    """
    Custom dark-themed conversation stream view with timestamped message cards,
    Markdown-style code block highlights, copy context menus, and real-time token streaming.
    """

    def __init__(self, parent, on_prompt_click: Optional[Callable[[str], None]] = None, **kwargs):
        super().__init__(parent, bg="#070b14", **kwargs)
        self.on_prompt_click = on_prompt_click
        self._thinking_active = False
        self._is_streaming = False
        self._stream_start_mark = None
        self._message_count = 0
        self._init_ui()

    def _init_ui(self):
        # Scrollable Text widget with deep dark aesthetic
        self.text_area = tk.Text(
            self,
            wrap="word",
            bg="#070b14",
            fg="#e2e8f0",
            font=("Segoe UI", 10),
            padx=16,
            pady=14,
            bd=0,
            highlightthickness=0,
            state="disabled",
            selectbackground="#0284c7",
            selectforeground="#ffffff"
        )
        self.scrollbar = tk.Scrollbar(
            self,
            command=self.text_area.yview,
            bg="#0b1120",
            troughcolor="#070b14",
            bd=0,
            width=10
        )
        self.text_area.configure(yscrollcommand=self.scrollbar.set)

        self.scrollbar.pack(side="right", fill="y")
        self.text_area.pack(side="left", fill="both", expand=True)

        # Style tags for premium visual hierarchy
        self.text_area.tag_configure("user_header", foreground="#38bdf8", font=("Segoe UI", 9, "bold"))
        self.text_area.tag_configure("user_body", foreground="#f8fafc", font=("Segoe UI", 10), lmargin1=12, lmargin2=12, spacing3=6)
        self.text_area.tag_configure("jarvis_header", foreground="#00f0ff", font=("Segoe UI", 9, "bold"))
        self.text_area.tag_configure("jarvis_body", foreground="#e2e8f0", font=("Segoe UI", 10), lmargin1=12, lmargin2=12, spacing1=2, spacing3=6)

        # Markdown-style formatting tags
        self.text_area.tag_configure("md_heading", foreground="#38bdf8", font=("Segoe UI", 10, "bold"), lmargin1=12, lmargin2=12)
        self.text_area.tag_configure("md_bold", foreground="#ffffff", font=("Segoe UI", 10, "bold"))
        self.text_area.tag_configure("code_block", foreground="#7dd3fc", background="#030712", font=("Consolas", 9), lmargin1=24, lmargin2=24, rmargin=24, spacing1=4, spacing3=4)
        self.text_area.tag_configure("inline_code", foreground="#38bdf8", background="#0b1324", font=("Consolas", 9))
        self.text_area.tag_configure("bullet_item", foreground="#e2e8f0", font=("Segoe UI", 10), lmargin1=18, lmargin2=28)

        # Badges and alerts
        self.text_area.tag_configure("system_alert", foreground="#f87171", font=("Segoe UI", 9, "bold"), lmargin1=12, lmargin2=12)
        self.text_area.tag_configure("tool_badge", foreground="#34d399", font=("Consolas", 9), lmargin1=12, lmargin2=12)
        self.text_area.tag_configure("timestamp", foreground="#475569", font=("Segoe UI", 8))
        self.text_area.tag_configure("thinking_text", foreground="#94a3b8", font=("Segoe UI", 9, "italic"), lmargin1=12, lmargin2=12)

        # Context Menu for Copying
        self._init_context_menu()

    def _init_context_menu(self):
        """Right-click menu for copying text or full messages."""
        self.context_menu = tk.Menu(self, tearoff=0, bg="#0f172a", fg="#f8fafc", activebackground="#0284c7")
        self.context_menu.add_command(label="📋 Copy Selected Text", command=self._copy_selected_text)
        self.context_menu.add_command(label="📄 Copy All Text", command=self._copy_all_text)
        self.text_area.bind("<Button-3>", self._show_context_menu)

    def _show_context_menu(self, event):
        try:
            self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.context_menu.grab_release()

    def _copy_selected_text(self):
        try:
            selected = self.text_area.get(tk.SEL_FIRST, tk.SEL_LAST)
            self.clipboard_clear()
            self.clipboard_append(selected)
        except tk.TclError:
            pass

    def _copy_all_text(self):
        full_text = self.text_area.get("1.0", "end-1c")
        self.clipboard_clear()
        self.clipboard_append(full_text)

    def show_thinking(self):
        """Displays a sleek 'Thinking...' indicator in the chat stream."""
        if self._thinking_active:
            return
        self._thinking_active = True
        self.text_area.configure(state="normal")
        self.text_area.insert("end", "\n● JARVIS is processing...\n", ("thinking_text", "thinking_mark"))
        self.text_area.see("end")
        self.text_area.configure(state="disabled")

    def hide_thinking(self):
        """Removes the 'Thinking...' indicator."""
        if not self._thinking_active:
            return
        self._thinking_active = False
        self.text_area.configure(state="normal")
        ranges = self.text_area.tag_ranges("thinking_mark")
        if ranges:
            self.text_area.delete(ranges[0], ranges[1])
        self.text_area.configure(state="disabled")

    def start_assistant_streaming(self):
        """Initializes a new assistant response card ready for token streaming."""
        self.hide_thinking()
        self._is_streaming = True
        self.text_area.configure(state="normal")
        time_str = datetime.now().strftime("%H:%M:%S")

        self.text_area.insert("end", "\n")
        self.text_area.insert("end", "● JARVIS  ", "jarvis_header")
        self.text_area.insert("end", f"[{time_str}]\n", "timestamp")
        self.text_area.mark_set("stream_mark", "end-1c")
        self.text_area.mark_gravity("stream_mark", "right")
        self.text_area.configure(state="disabled")

    def append_stream_token(self, token: str):
        """Appends an incoming streamed token smoothly without UI flickering."""
        if not self._is_streaming:
            self.start_assistant_streaming()

        self.text_area.configure(state="normal")
        self.text_area.insert("stream_mark", token, "jarvis_body")
        self.text_area.see("end")
        self.text_area.configure(state="disabled")

    def finish_assistant_streaming(self):
        """Finalizes the active streamed response card."""
        self._is_streaming = False
        self.text_area.configure(state="normal")
        self.text_area.insert("end", "\n")
        self.text_area.see("end")
        self.text_area.configure(state="disabled")
        self._message_count += 1

    def append_message(self, role: str, content: str, tool_name: str | None = None):
        """Appends a new formatted message block to the chat view with Markdown rendering."""
        self.hide_thinking()
        self._is_streaming = False
        self.text_area.configure(state="normal")
        time_str = datetime.now().strftime("%H:%M:%S")

        self.text_area.insert("end", "\n")

        role_lower = role.lower()
        if role_lower == "user":
            self.text_area.insert("end", "▶ YOU  ", "user_header")
            self.text_area.insert("end", f"[{time_str}]\n", "timestamp")
            self.text_area.insert("end", f"{content}\n", "user_body")

        elif role_lower == "assistant":
            self.text_area.insert("end", "● JARVIS  ", "jarvis_header")
            self.text_area.insert("end", f"[{time_str}]\n", "timestamp")
            self._render_formatted_content(content, default_tag="jarvis_body")
            self.text_area.insert("end", "\n")

        elif role_lower == "tool":
            self.text_area.insert("end", f"⚡ TOOL [{tool_name or 'SYSTEM'}]  ", "tool_badge")
            self.text_area.insert("end", f"[{time_str}]\n", "timestamp")
            self.text_area.insert("end", f"{content}\n", "tool_badge")

        elif role_lower == "system":
            self.text_area.insert("end", "⚠️ SYSTEM ALERT  ", "system_alert")
            self.text_area.insert("end", f"[{time_str}]\n", "timestamp")
            self.text_area.insert("end", f"{content}\n", "system_alert")

        self._message_count += 1
        self.text_area.see("end")
        self.text_area.configure(state="disabled")

    def _render_formatted_content(self, text: str, default_tag: str = "jarvis_body"):
        """Parses Markdown code blocks, bold text, and bullet points into styled Tkinter tags."""
        if not text:
            return

        # Split text by fenced code blocks (```language\n...```)
        code_pattern = re.compile(r"```([a-zA-Z0-9_-]*)\n(.*?)```", re.DOTALL)
        last_idx = 0

        for match in code_pattern.finditer(text):
            start, end = match.span()
            # Render text before code block
            if start > last_idx:
                self._render_inline_markdown(text[last_idx:start], default_tag)

            lang = match.group(1).strip() or "text"
            code_body = match.group(2)

            # Insert code block header and body
            self.text_area.insert("end", f"\n┌── [{lang.upper()}] ──────────────────────────────\n", "code_block")
            self.text_area.insert("end", f"{code_body}\n", "code_block")
            self.text_area.insert("end", "└─────────────────────────────────────────────\n", "code_block")

            last_idx = end

        # Render any remaining trailing text
        if last_idx < len(text):
            self._render_inline_markdown(text[last_idx:], default_tag)

    def _render_inline_markdown(self, segment: str, default_tag: str):
        """Renders headings, bullets, and bold spans in non-code text."""
        lines = segment.split("\n")
        for i, line in enumerate(lines):
            stripped = line.strip()
            # Headings: ## or ###
            if stripped.startswith("### ") or stripped.startswith("## "):
                heading_txt = stripped.lstrip("#").strip()
                self.text_area.insert("end", f"\n{heading_txt}\n", "md_heading")
            # Bullet items
            elif stripped.startswith("- ") or stripped.startswith("* ") or stripped.startswith("• "):
                bullet_txt = stripped[2:].strip()
                self.text_area.insert("end", f"  • {bullet_txt}\n", "bullet_item")
            else:
                # Handle **bold** spans
                parts = re.split(r"(\*\*.*?\*\*)", line)
                for part in parts:
                    if part.startswith("**") and part.endswith("**") and len(part) >= 4:
                        self.text_area.insert("end", part[2:-2], ("md_bold", default_tag))
                    else:
                        self.text_area.insert("end", part, default_tag)
                if i < len(lines) - 1:
                    self.text_area.insert("end", "\n", default_tag)

    def clear(self):
        """Clears all conversation text."""
        self.text_area.configure(state="normal")
        self.text_area.delete("1.0", "end")
        self.text_area.configure(state="disabled")
        self._message_count = 0

    def show_welcome(self, user_name: str = "Sir"):
        """Displays futuristic ChatGPT-style greeting and suggested Hinglish prompt pills."""
        self.clear()
        self.text_area.configure(state="normal")
        time_str = datetime.now().strftime("%H:%M:%S")

        self.text_area.insert("end", "\n")
        self.text_area.insert("end", "  ⚡ J.A.R.V.I.S.  v8.0  QUANTUM AI\n", "jarvis_header")
        self.text_area.insert("end", f"  [{time_str}] • Personal AI Assistant & Desktop Orchestrator\n\n", "timestamp")

        self.text_area.insert("end", f"  Namaste {user_name}! Main aapka personal AI assistant hoon.\n", "jarvis_body")
        self.text_area.insert("end", "  You can speak or type in natural Hinglish, English, or Hindi.\n\n", "jarvis_body")

        self.text_area.insert("end", "  CORE CAPABILITIES:\n", "md_heading")
        self.text_area.insert("end", "  • Natural Hinglish Conversation (Roman & Devanagari Hindi)\n", "bullet_item")
        self.text_area.insert("end", "  • ChatGPT-level step-by-step explanations & coding help\n", "bullet_item")
        self.text_area.insert("end", "  • Real-time token streaming with Groq Llama-3.3 / Qwen\n", "bullet_item")
        self.text_area.insert("end", "  • Live Weather, Master Volume & Countdown Timers\n", "bullet_item")
        self.text_area.insert("end", "  • Hands-free voice standby with 'Hey Jarvis' wake word\n\n", "bullet_item")

        self.text_area.insert("end", "  CLICKABLE QUICK PROMPTS (Click to Ask):\n", "md_heading")

        suggested = [
            "Bhai mujhe Python list comprehension samjhao",
            "Aaj Delhi ka mausam kaisa hai?",
            "Mera project kaise improve ho sakta hai?",
            "5 minute ka timer lagao",
            "Laptop ka volume badhao",
            "What is my current CPU and RAM usage?"
        ]

        for i, prompt in enumerate(suggested):
            tag_name = f"pill_{i}"
            self.text_area.tag_configure(tag_name, foreground="#38bdf8", background="#0b1324", font=("Segoe UI", 9, "bold"))
            self.text_area.insert("end", f"  ⚡ \"{prompt}\"\n", tag_name)

            if self.on_prompt_click:
                self.text_area.tag_bind(tag_name, "<Button-1>", lambda e, p=prompt: self.on_prompt_click(p))
                self.text_area.tag_bind(tag_name, "<Enter>", lambda e: self.text_area.config(cursor="hand2"))
                self.text_area.tag_bind(tag_name, "<Leave>", lambda e: self.text_area.config(cursor=""))

        self.text_area.insert("end", "\n")
        self.text_area.see("end")
        self.text_area.configure(state="disabled")
