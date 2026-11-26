"""Speech-to-Text abstraction and input handling for JARVIS."""

from __future__ import annotations
import time
from abc import ABC, abstractmethod
from typing import Optional, List
from config.settings import get_settings
from security.audit_logger import get_audit_logger


class BaseSTTProvider(ABC):
    """Abstract interface for Speech-to-Text recognition."""

    last_capture_duration: float = 0.0
    last_transcription_duration: float = 0.0
    last_provider_used: Optional[str] = None

    @abstractmethod
    def listen_and_transcribe(
        self, timeout_sec: float = 5.0, phrase_time_limit: float = 10.0
    ) -> Optional[str]:
        """Listens for speech and returns transcribed text, or None if silence/error."""
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Returns True if the microphone and STT model are ready."""
        pass


class SystemSTT(BaseSTTProvider):
    """
    Standard speech recognition provider with graceful fallback.
    Checks microphone presence and optional speech_recognition package.
    Includes Groq Whisper transcription with Hinglish/Hindi vocabulary priming
    and dual-language Google Speech Recognition fallback.
    """

    # Multilingual context prompt priming Whisper for natural English, Hindi, and Hinglish phrasing,
    # Indian-accented English, common PC commands, app names, and Python technical vocabulary.
    WHISPER_PROMPT = (
        "JARVIS desktop AI assistant. Transcribe spoken English, Hindi, and Hinglish. "
        "Commands: open, close, search, stop, status, kholo, band karo, batao, samjhao, Hey Jarvis. "
        "Apps: Chrome, Notepad, VS Code, Calculator, YouTube, Edge, Explorer."
    )

    VALID_SHORT_COMMANDS = {
        "stop", "halt", "ruko", "close", "open", "kholo", "help", "pause", "reset", "exit",
        "batao", "sunao", "calc", "code", "notepad", "chrome", "yes", "no", "ok", "okay"
    }

    # Hallucinated tokens and noise artifacts Whisper occasionally produces on background silence/fan noise
    HALLUCINATED_NOISE_TOKENS = {
        ".", "..", "...", "....", "-----", "Thank you.", "Thank you", "Thank you!",
        "Thank you for watching.", "Thanks for watching!", "Thanks for watching.",
        "Please subscribe.", "Please like and subscribe.", "Subscribe!",
        "Amara.org", "Subtitles by", "Transcribed by", "you", "MBC", "Sous-titres",
        "The End", "The End.", "The", "C'est un pote.", "C'est un pote",
        "C'est...", "C", "K", "So,", "I'm not sure.", "I'm not sure how to use this.",
        "Big guy.", "Well, it's okay.", "Oh my god.", "I'm sorry.", "Okay.",
        "Commandang,", "Commandang", "Merci.", "Bye.", "Bye"
    }

    @classmethod
    def is_noise_or_hallucination(cls, text: Optional[str]) -> bool:
        """Determines if the transcribed text is a hallucinated artifact, background noise, or meaningless fragment."""
        if not text:
            return True
        clean = text.strip()
        if not clean:
            return True

        lower_clean = clean.lower()
        # Protect authentic short voice commands
        if lower_clean in {cmd.lower() for cmd in cls.VALID_SHORT_COMMANDS}:
            return False

        if clean in cls.HALLUCINATED_NOISE_TOKENS or lower_clean in {t.lower() for t in cls.HALLUCINATED_NOISE_TOKENS}:
            return True

        # Common subtitle / YouTube credits hallucination patterns across multiple languages
        subtitle_patterns = [
            "subtitles by", "thank you for watching", "thanks for watching",
            "please subscribe", "subscribe!", "subscribe", "transcribed by",
            "kênh", "hãy subscribe", "amara.org", "sous-titres", "like and subscribe",
            "don't forget to subscribe", "watching!", "watching."
        ]
        if any(pat in lower_clean for pat in subtitle_patterns):
            return True

        # Check if text contains any alphanumeric or Devanagari character
        import re
        if not re.search(r"[\w\d\u0900-\u097F]", clean):
            return True

        # Very short single-character fragment that is not a word
        if len(clean) == 1 and lower_clean not in {"a", "i"}:
            return True

        # Filter isolated single Devanagari auxiliary particles or punctuation artifacts produced on silence
        silence_particles = {"झाल", "झाल.", "है", "है.", "था", "थी", "हो", "हुआ", "हुआ है", "ने", "ने ने", "कि"}
        if clean in silence_particles or lower_clean in silence_particles:
            return True

        return False

    def __init__(self):
        self.settings = get_settings()
        self._audit = get_audit_logger()
        self._recognizer = None
        self._mic = None
        self._ambient_calibrated = False
        self._groq_client = None
        self._groq_api_key_cached = None
        self.last_capture_duration: float = 0.0
        self.last_transcription_duration: float = 0.0
        self.last_provider_used: Optional[str] = None
        self._init_engine()

    def _init_engine(self) -> None:
        try:
            import speech_recognition as sr
            self._recognizer = sr.Recognizer()
            # Optimize recognition thresholds for natural speaking cadence and responsive turn completion
            self._recognizer.pause_threshold = getattr(self.settings, "stt_pause_threshold", 0.6)
            self._recognizer.phrase_threshold = getattr(self.settings, "stt_phrase_threshold", 0.25)
            self._recognizer.non_speaking_duration = getattr(self.settings, "stt_non_speaking_duration", 0.3)
            self._recognizer.dynamic_energy_threshold = getattr(self.settings, "stt_dynamic_energy", True)
            self._recognizer.energy_threshold = getattr(self.settings, "stt_energy_threshold", 300)
            self._recognizer.dynamic_energy_adjustment_damping = 0.15
            self._recognizer.dynamic_energy_ratio = 1.5
        except ImportError:
            self._recognizer = None

    def _get_microphone(self):
        """Initializes or returns cached microphone instance with configured index and sample rate."""
        if self._mic is not None:
            return self._mic
        import speech_recognition as sr
        dev_idx = getattr(self.settings, "stt_device_index", None)
        sample_rate = getattr(self.settings, "stt_sample_rate", 16000)
        try:
            if dev_idx is not None:
                self._mic = sr.Microphone(device_index=dev_idx, sample_rate=sample_rate)
            else:
                self._mic = sr.Microphone(sample_rate=sample_rate)
        except Exception as e:
            self._audit.warning(f"Failed to initialize microphone with device_index={dev_idx}: {e}. Falling back to default.")
            try:
                self._mic = sr.Microphone(sample_rate=sample_rate)
            except Exception:
                self._mic = sr.Microphone()
        return self._mic

    def _get_groq_client(self):
        """Initializes or reuses cached Groq client to avoid re-connection latency."""
        key = self.settings.llm_api_key
        if not key or len(key) <= 5 or key.startswith("<"):
            return None
        if self._groq_client is not None and self._groq_api_key_cached == key:
            return self._groq_client
        try:
            from groq import Groq
            self._groq_client = Groq(api_key=key)
            self._groq_api_key_cached = key
            return self._groq_client
        except Exception as e:
            self._audit.debug(f"Failed to initialize Groq STT client: {e}")
            return None

    def is_available(self) -> bool:
        return self._recognizer is not None

    def listen_and_transcribe(
        self, timeout_sec: float = 5.0, phrase_time_limit: float = 10.0
    ) -> Optional[str]:
        if not self.is_available():
            return None

        import speech_recognition as sr
        self.last_capture_duration = 0.0
        self.last_transcription_duration = 0.0
        self.last_provider_used = None

        try:
            source_mic = self._get_microphone()
            with source_mic as source:
                if not self._ambient_calibrated:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.3)
                    self._ambient_calibrated = True

                t_cap_start = time.perf_counter()
                audio = self._recognizer.listen(
                    source, timeout=timeout_sec, phrase_time_limit=phrase_time_limit
                )
                self.last_capture_duration = time.perf_counter() - t_cap_start

                t_trans_start = time.perf_counter()

                # 1. Prefer Groq Whisper with configurable language & Hinglish/Hindi priming
                groq_client = self._get_groq_client()
                if groq_client:
                    try:
                        wav_data = audio.get_wav_data()
                        lang_pref = getattr(self.settings, "stt_language", "auto").lower().strip()
                        create_kwargs = {
                            "file": ("speech.wav", wav_data, "audio/wav"),
                            "model": "whisper-large-v3-turbo",
                            "temperature": 0.0
                        }
                        if lang_pref == "en":
                            create_kwargs["language"] = "en"
                        elif lang_pref == "hi":
                            create_kwargs["language"] = "hi"
                        else:
                            create_kwargs["prompt"] = self.WHISPER_PROMPT

                        resp = groq_client.audio.transcriptions.create(**create_kwargs)
                        if resp and resp.text:
                            clean_text = resp.text.strip()
                            if clean_text and not self.is_noise_or_hallucination(clean_text):
                                self.last_transcription_duration = time.perf_counter() - t_trans_start
                                self.last_provider_used = "groq_whisper"
                                self._audit.info(
                                    f"[STT_TIMING] Audio capture: {self.last_capture_duration:.2f}s | "
                                    f"STT: {self.last_transcription_duration:.2f}s (groq_whisper) | Result: '{clean_text}'"
                                )
                                return clean_text
                    except Exception as ge:
                        self._audit.debug(f"Groq Whisper transcription fallback: {ge}")

                # 2. Dual-language fallback to Google Speech Recognition
                lang_pref = getattr(self.settings, "stt_language", "auto").lower().strip()
                primary_lang = "hi-IN" if lang_pref == "hi" else "en-IN"
                secondary_lang = "en-IN" if lang_pref == "hi" else "hi-IN"

                text = None
                try:
                    text = self._recognizer.recognize_google(audio, language=primary_lang)
                except Exception as e_pri:
                    self._audit.debug(f"Google SR {primary_lang} notice: {e_pri}, trying {secondary_lang}...")
                    try:
                        text = self._recognizer.recognize_google(audio, language=secondary_lang)
                    except Exception as e_sec:
                        self._audit.debug(f"Google SR {secondary_lang} fallback notice: {e_sec}")
                        text = None

                self.last_transcription_duration = time.perf_counter() - t_trans_start
                self.last_provider_used = "google_sr"

                if text and text.strip():
                    clean_res = text.strip()
                    if not self.is_noise_or_hallucination(clean_res):
                        self._audit.info(
                            f"[STT_TIMING] Audio capture: {self.last_capture_duration:.2f}s | "
                            f"STT: {self.last_transcription_duration:.2f}s (google_sr) | Result: '{clean_res}'"
                        )
                        return clean_res
                return None

        except (OSError, AttributeError) as mic_err:
            self._audit.warning(f"Microphone input device unavailable: {mic_err}")
            return None
        except sr.WaitTimeoutError:
            # Natural silence: timeout reached without speech
            return None
        except Exception as e:
            self._audit.debug(f"STT listen cycle encountered no speech or error: {e}")
            return None


class MockSTT(BaseSTTProvider):
    """Mock STT for unit testing and text-based voice simulation."""

    def __init__(self, predefined_inputs: Optional[List[str]] = None):
        self._inputs = list(predefined_inputs or [])
        self.last_capture_duration: float = 0.0
        self.last_transcription_duration: float = 0.0
        self.last_provider_used: Optional[str] = "mock"

    def is_available(self) -> bool:
        return True

    def queue_input(self, text: str) -> None:
        self._inputs.append(text)

    def listen_and_transcribe(
        self, timeout_sec: float = 5.0, phrase_time_limit: float = 10.0
    ) -> Optional[str]:
        if self._inputs:
            return self._inputs.pop(0)
        return None
