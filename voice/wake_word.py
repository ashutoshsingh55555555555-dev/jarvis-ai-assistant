"""Wake word detector and command extractor for JARVIS."""

from __future__ import annotations
import re
from typing import Tuple
from config.settings import get_settings


class WakeWordDetector:
    """Detects configurable wake words (e.g. 'Hey Jarvis') in incoming transcriptions."""

    def __init__(self, wake_word: str | None = None):
        self.settings = get_settings()
        self.wake_word = (wake_word or self.settings.assistant_wake_word).lower().strip()

    def set_wake_word(self, word: str) -> None:
        self.wake_word = word.lower().strip()

    @classmethod
    def is_noise_or_short_fragment(cls, text: str) -> bool:
        """Checks if text is too short, empty, or purely noise/punctuation to contain a wake word."""
        if not text:
            return True
        clean = text.strip()
        if len(clean) < 3:
            return True
        # Must contain at least one alphanumeric character
        if not re.search(r"[\w\d\u0900-\u097F]", clean):
            return True
        return False

    def detect(self, text: str) -> Tuple[bool, str]:
        """
        Evaluates text for wake word presence.
        Returns: (detected: bool, remaining_command: str)
        If remainder is ambiguous, noise, or empty, remaining_command is returned as ""
        so that downstream code will never execute a PC action on an uncertain wake match.
        """
        if self.is_noise_or_short_fragment(text):
            return False, text.strip() if text else ""

        clean_text = text.lower().strip()
        name = self.settings.assistant_name.lower().strip()

        # Build comprehensive English and Hindi/Hinglish conversational greetings
        target_phrases = [
            self.wake_word,
            f"hey {self.wake_word}",
            f"hey {name}",
            f"hi {self.wake_word}",
            f"hi {name}",
            f"hello {self.wake_word}",
            f"hello {name}",
            f"ok {self.wake_word}",
            f"ok {name}",
            f"okay {self.wake_word}",
            f"okay {name}",
            f"yo {name}",
            f"oye {name}",
            f"oi {name}",
            f"suno {name}",
            f"sun {name}",
            f"arey {name}",
            f"are {name}",
            f"arre {name}",
            f"namaste {name}",
            f"bolo {name}",
            f"kaho {name}",
            f"{name} suno",
            f"{name} bhai",
            f"{name} ji",
            f"hey {name} suno",
            name
        ]

        # Phonetic and accented variations commonly produced by speech engines
        if "jarvis" in self.wake_word or "jarvis" in name:
            target_phrases.extend([
                "jarviss", "jervis", "jarviz", "zarvis", "javris", "jarvish", "zharvis",
                "hey jarviz", "hey jervis", "hi jarviz", "suno jarviz",
                "हे जार्विस",
                "सुनो जार्विस",
                "सुन जार्विस",
                "नमस्ते जार्विस",
                "कहो जार्विस",
                "बोलो जार्विस",
                "हैलो जार्विस",
                "जार्विस सुनो",
                "जार्विस जी",
                "जार्विस भाई",
                "जार्विस",
                "जारविस",
                "जार्विज़"
            ])

        # Remove duplicates and sort longest first to match full phrases before single words
        target_phrases = sorted(list(set(target_phrases)), key=len, reverse=True)

        for phrase in target_phrases:
            # Pattern matches at start/end of string or surrounded by space/punctuation/Devanagari danda
            pattern = rf"(?:^|(?<=[\s,.:;!?।]))" + re.escape(phrase) + rf"(?=[\s,.:;!?।]|$)"
            match = re.search(pattern, clean_text)
            if match:
                # Extract portion after wake word
                remainder = clean_text[match.end():].strip()
                # Clean leading punctuation including Devanagari danda
                remainder = re.sub(r"^[\s,:\.\?!।]+", "", remainder).strip()
                # If remainder is too short or purely punctuation/noise, return empty string
                # to prevent downstream code from executing actions on accidental noise fragments
                if len(remainder) <= 1 or not re.search(r"[\w\d\u0900-\u097F]", remainder):
                    remainder = ""
                return True, remainder

        return False, clean_text
