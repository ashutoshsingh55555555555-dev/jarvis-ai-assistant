"""Natural speech text sanitizer and abbreviation normalizer for JARVIS TTS."""

from __future__ import annotations
import re
from typing import Optional


class SpeechSanitizer:
    """Prepares and normalizes LLM/tool output for natural text-to-speech synthesis."""

    # Common technical abbreviation spoken expansions
    ABBREVIATIONS = {
        "CPU": "C P U",
        "RAM": "R A M",
        "OS": "O S",
        "API": "A P I",
        "URL": "U R L",
        "GUI": "G U I",
        "CLI": "C L I",
        "ID": "I D",
        "IP": "I P",
        "DNS": "D N S",
        "SSH": "S S H",
        "LLM": "L L M",
        "TTS": "T T S",
        "STT": "S T T",
        "calc.exe": "Calculator",
        "notepad.exe": "Notepad",
        "chrome.exe": "Google Chrome",
        "msedge.exe": "Microsoft Edge",
        "code.cmd": "Visual Studio Code",
        "cmd.exe": "Command Prompt",
        "powershell.exe": "PowerShell",
        "VS Code": "V S Code",
        "VSCode": "V S Code",
        "VS": "V S",
        "vs.": "versus",
        "vs": "versus",
    }

    @classmethod
    def sanitize(cls, text: str, max_chars: int = 150, fallback: str = "") -> str:
        """
        Extracts a clean, natural, and concise spoken representation of text.
        Strips markdown symbols, tables, code blocks, URLs, and paths.
        Expands technical units and abbreviations.
        Preserves natural Hindi, English, and Hinglish phrasing.
        """
        if not text or not text.strip():
            return fallback

        raw = text.strip()

        # 1. Strip Markdown code blocks completely
        cleaned = re.sub(r"```[\s\S]*?```", " ", raw)
        # Strip inline code
        cleaned = re.sub(r"`[^`]*`", " ", cleaned)

        # 2. Strip Markdown tables (header rows, divider lines, and data rows with pipe delimiters)
        cleaned = re.sub(r"^\s*\|.*\|\s*$", " ", cleaned, flags=re.MULTILINE)

        # 3. Strip Markdown headers, blockquotes, horizontal dividers
        cleaned = re.sub(r"^\s*#{1,6}\s+", " ", cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r"^\s*>\s+", " ", cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r"^\s*[-*_]{3,}\s*$", " ", cleaned, flags=re.MULTILINE)

        # 4. Strip Markdown links: [Title](url) -> Title
        cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)

        # 5. Strip raw URLs (http, https, www)
        cleaned = re.sub(r"https?://\S+", " ", cleaned)
        cleaned = re.sub(r"\bwww\.\S+", " ", cleaned)

        # 6. Simplify file paths: C:\Users\ashut\...\report.pdf -> report.pdf
        cleaned = re.sub(r"[a-zA-Z]:\\[^\s\n\r\t]+\\([^\s\n\r\t\\]+)", r"\1", cleaned)

        # 7. Expand technical units for natural pronunciation
        cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:GB|gb)\b", r"\1 gigabytes", cleaned)
        cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:MB|mb)\b", r"\1 megabytes", cleaned)
        cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:KB|kb)\b", r"\1 kilobytes", cleaned)
        cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:TB|tb)\b", r"\1 terabytes", cleaned)
        cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:GHz|ghz)\b", r"\1 gigahertz", cleaned)
        cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*(?:MHz|mhz)\b", r"\1 megahertz", cleaned)
        cleaned = re.sub(r"\b(\d+(?:\.\d+)?)\s*%", r"\1 percent", cleaned)

        # 8. Expand abbreviations and application names
        for abbr, expansion in cls.ABBREVIATIONS.items():
            pattern = rf"\b{re.escape(abbr)}\b"
            use_ignorecase = "." in abbr or abbr.lower() in ("vs code", "vscode")
            cleaned = re.sub(pattern, expansion, cleaned, flags=re.IGNORECASE if use_ignorecase else 0)

        # 9. Strip Markdown styling (bold, italic, strikethrough)
        cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
        cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
        cleaned = re.sub(r"__([^_]+)__", r"\1", cleaned)
        cleaned = re.sub(r"_([^_]+)_", r"\1", cleaned)
        cleaned = re.sub(r"~~([^~]+)~~", r"\1", cleaned)

        # 10. Strip bullet prefixes and symbols
        cleaned = re.sub(r"^\s*[\*\-•]\s+", "", cleaned, flags=re.MULTILINE)
        cleaned = re.sub(r"^\s*\d+\.\s+", "", cleaned, flags=re.MULTILINE)
        # Remove stray formatting characters that cause TTS glitches
        cleaned = re.sub(r"[\*#_~\|\\<>{}\[\]\^@]", "", cleaned)

        # 11. Collapse multiple whitespaces and linebreaks
        cleaned = " ".join(cleaned.split()).strip()
        if not cleaned:
            return fallback or raw[:max_chars].strip()

        # 12. Segment into sentences using English [.!?] and Hindi [। ]
        sentences = re.split(r"(?<=[.!?।])\s+", cleaned)
        first_part = ""
        for s in sentences:
            s_clean = s.strip()
            if not s_clean:
                continue
            if len(first_part) + len(s_clean) + 1 <= max_chars:
                first_part = f"{first_part} {s_clean}".strip()
            else:
                if not first_part:
                    first_part = s_clean[:max_chars].rstrip()
                    if not first_part.endswith((".", "!", "?", "।")):
                        first_part += "."
                break

        result = first_part or fallback or cleaned[:max_chars].strip()
        # Ensure trailing punctuation if missing
        if result and not result.endswith((".", "!", "?", "।", ":")):
            result += "."
        return result


def clean_text_for_speech(text: str, max_chars: int = 150, fallback: str = "") -> str:
    """Convenience helper function for speech sanitization."""
    return SpeechSanitizer.sanitize(text, max_chars=max_chars, fallback=fallback)
