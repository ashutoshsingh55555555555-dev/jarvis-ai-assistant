"""Text-to-Speech abstraction and Windows SAPI engine for JARVIS."""

from __future__ import annotations
from abc import ABC, abstractmethod
import subprocess
import threading
import time
import base64
from typing import Optional, List
from config.settings import get_settings
from security.audit_logger import get_audit_logger


class BaseTTSProvider(ABC):
    """Abstract interface for Text-to-Speech synthesis."""

    last_playback_duration: float = 0.0

    @abstractmethod
    def speak(self, text: str) -> bool:
        """Synthesizes and speaks text. Returns True on success."""
        pass

    @abstractmethod
    def is_available(self) -> bool:
        """Returns True if the TTS engine is operational on the host system."""
        pass

    @abstractmethod
    def stop(self) -> None:
        """Halts current speech immediately."""
        pass


class SystemSapiTTS(BaseTTSProvider):
    """
    Native Windows SAPI Speech Synthesis.
    Operates natively on Windows 11 without requiring external binaries or cloud uploads.
    Uses a pre-warmed persistent PowerShell SAPI worker to eliminate cold-start process overhead,
    with automatic graceful fallback to direct one-shot invocation.
    """

    def __init__(self):
        self.settings = get_settings()
        self._audit = get_audit_logger()
        self._process: Optional[subprocess.Popen] = None
        self._persistent_worker: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self.last_playback_duration: float = 0.0
        self._start_persistent_worker()

    def is_available(self) -> bool:
        return True  # Native Windows SAPI is built into Windows 11

    def _start_persistent_worker(self) -> bool:
        """Starts a persistent background worker with System.Speech pre-loaded."""
        try:
            rate = self.settings.tts_voice_rate
            rate_val = max(-10, min(10, int((rate - 150) / 20)))
            ps_script = (
                f"Add-Type -AssemblyName System.Speech; "
                f"$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$synth.Rate = {rate_val}; "
                f"[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                f"[Console]::WriteLine('READY'); "
                f"while ($true) {{ "
                f"  $line = [Console]::ReadLine(); "
                f"  if ($null -eq $line -or $line -eq 'QUIT') {{ break }} "
                f"  try {{ "
                f"    $bytes = [System.Convert]::FromBase64String($line); "
                f"    $text = [System.Text.Encoding]::UTF8.GetString($bytes); "
                f"    $synth.Speak($text); "
                f"    [Console]::WriteLine('DONE'); "
                f"  }} catch {{ "
                f"    [Console]::WriteLine('ERROR'); "
                f"  }} "
                f"}}"
            )
            self._persistent_worker = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8"
            )
            ready = self._persistent_worker.stdout.readline().strip()
            return ready == "READY"
        except Exception as e:
            self._audit.debug(f"Persistent SAPI worker startup notice: {e}")
            self._persistent_worker = None
            return False

    def speak(self, text: str) -> bool:
        if not text or not text.strip():
            return False

        from voice.speech_sanitizer import clean_text_for_speech
        clean_text = clean_text_for_speech(text, max_chars=350, fallback=text.strip())
        if not clean_text:
            return False

        t0 = time.perf_counter()
        with self._lock:
            # 1. Try persistent worker first for instant playback without process startup delay
            success = self._speak_via_persistent_worker(clean_text)
            if not success:
                # 2. Fallback to robust one-shot invocation
                success = self._speak_via_oneshot(clean_text)

            self.last_playback_duration = time.perf_counter() - t0
            if success:
                self._audit.info(
                    f"[TTS_TIMING] Speech playback: {self.last_playback_duration:.2f}s | "
                    f"Length: {len(clean_text)} chars"
                )
            return success

    def _speak_via_persistent_worker(self, text: str) -> bool:
        """Sends text to pre-warmed worker via pipe with base64 encoding."""
        try:
            if not self._persistent_worker or self._persistent_worker.poll() is not None:
                if not self._start_persistent_worker():
                    return False

            b64_str = base64.b64encode(text.encode("utf-8")).decode("ascii")
            self._persistent_worker.stdin.write(b64_str + "\n")
            self._persistent_worker.stdin.flush()
            status = self._persistent_worker.stdout.readline().strip()
            return status == "DONE"
        except Exception:
            self._close_persistent_worker()
            return False

    def _speak_via_oneshot(self, text: str) -> bool:
        """One-shot fallback process invocation."""
        escaped_text = text.replace('"', '`"').replace("'", "''").strip()
        rate = self.settings.tts_voice_rate
        rate_val = max(-10, min(10, int((rate - 150) / 20)))
        ps_cmd = (
            f"Add-Type -AssemblyName System.Speech; "
            f"$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$synth.Rate = {rate_val}; "
            f"$synth.Speak('{escaped_text}');"
        )
        try:
            self._process = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            self._process.wait(timeout=15.0)
            return True
        except Exception as e:
            self._audit.error(f"SAPI one-shot speech synthesis failed: {e}")
            return False
        finally:
            self._process = None

    def _close_persistent_worker(self) -> None:
        """Gracefully terminates and closes persistent worker streams to prevent resource leaks."""
        if self._persistent_worker:
            proc = self._persistent_worker
            self._persistent_worker = None
            try:
                if proc.poll() is None and proc.stdin:
                    try:
                        proc.stdin.write("QUIT\n")
                        proc.stdin.flush()
                    except Exception:
                        pass
                if proc.stdin:
                    try:
                        proc.stdin.close()
                    except Exception:
                        pass
                if proc.stdout:
                    try:
                        proc.stdout.close()
                    except Exception:
                        pass
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=0.5)
            except Exception:
                pass

    def stop(self) -> None:
        """Immediately halts active speech and resets workers cleanly."""
        with self._lock:
            # Kill one-shot process if active
            if self._process and self._process.poll() is None:
                try:
                    self._process.kill()
                    self._process.wait(timeout=0.5)
                except Exception:
                    pass
                self._process = None

            # Reset persistent worker to abort current speaking utterance cleanly
            self._close_persistent_worker()

    def close(self) -> None:
        """Shuts down all TTS processes and releases OS file descriptors."""
        self.stop()

    def __del__(self) -> None:
        try:
            self._close_persistent_worker()
        except Exception:
            pass


class MockTTS(BaseTTSProvider):
    """In-memory mock TTS for test suites and headless environments."""

    def __init__(self):
        self.spoken_phrases: List[str] = []
        self.last_playback_duration: float = 0.0

    def is_available(self) -> bool:
        return True

    def speak(self, text: str) -> bool:
        self.spoken_phrases.append(text)
        return True

    def stop(self) -> None:
        pass
