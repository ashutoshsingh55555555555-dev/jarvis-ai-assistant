"""Voice system manager coordinating speech input, wake detection, and audio output."""

from __future__ import annotations
from enum import Enum
import threading
import time
import re
from typing import Optional, Callable
from config.settings import get_settings
from voice.speech_to_text import BaseSTTProvider, SystemSTT, MockSTT
from voice.text_to_speech import BaseTTSProvider, SystemSapiTTS, MockTTS
from voice.wake_word import WakeWordDetector
from security.emergency_stop import get_emergency_stop
from security.audit_logger import get_audit_logger


class VoiceState(str, Enum):
    """Real-time operational states of the voice subsystem."""
    OFF = "OFF"
    STANDBY = "STANDBY"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    SPEAKING = "SPEAKING"


class VoiceManager:
    """
    Orchestrates hands-free microphone listening, wake phrase recognition,
    speech state machine transitions, and voice response synthesis.
    """

    _instance: Optional[VoiceManager] = None

    def __init__(
        self,
        stt: Optional[BaseSTTProvider] = None,
        tts: Optional[BaseTTSProvider] = None,
        wake_detector: Optional[WakeWordDetector] = None
    ):
        self.settings = get_settings()
        self.audit_logger = get_audit_logger()
        self.emergency_stop = get_emergency_stop()

        self.stt = stt or SystemSTT()
        self.tts = tts or SystemSapiTTS()
        self.wake_detector = wake_detector or WakeWordDetector()

        self._state = VoiceState.OFF
        self._is_hands_free = False
        self._is_speaking = False
        self._is_muted = not self.settings.voice_enabled
        self._last_spoke_time: float = 0.0

        # Monotonic loop generation ID to prevent duplicate or zombie threads
        self._loop_id: int = 0
        self._loop_lock = threading.Lock()
        self._speaking_lock = threading.Lock()
        self._command_lock = threading.Lock()
        self._listen_thread: Optional[threading.Thread] = None

        # Command deduplication tracking
        self._last_processed_command: str = ""
        self._last_processed_time: float = 0.0

        # Conversational turn-taking follow-up window state
        self._follow_up_active: bool = False
        self._follow_up_deadline: float = 0.0

        # Acoustic echo suppression tracking (preventing self-recognition loopback)
        self._recent_spoken_texts: list[tuple[float, str]] = []

        # Structured latency metrics across pipeline stages
        self.last_pipeline_metrics: dict = {}

        self._state_callback: Optional[Callable[[VoiceState], None]] = None
        self._command_handler: Optional[Callable[[str], None]] = None

        VoiceManager._instance = self

        # Register hook with Emergency Stop
        self.emergency_stop.register_listener(self._on_emergency_stop)

    @classmethod
    def get_instance(cls) -> VoiceManager:
        if cls._instance is None:
            cls._instance = VoiceManager()
        return cls._instance

    def _on_emergency_stop(self, reason: str) -> None:
        """Emergency stop listener: halts speech synthesis and pauses listening immediately."""
        self.tts.stop()
        self._is_speaking = False
        self._follow_up_active = False
        if self._state == VoiceState.SPEAKING:
            self._set_state(VoiceState.STANDBY if self._is_hands_free else VoiceState.OFF)

    def set_command_handler(self, handler: Callable[[str], None]) -> None:
        """Sets the handler callback to process speech commands."""
        self._command_handler = handler

    def set_state_callback(self, callback: Callable[[VoiceState], None]) -> None:
        """Sets listener for real-time voice state transitions."""
        self._state_callback = callback
        callback(self._state)

    def _set_state(self, state: VoiceState) -> None:
        """Internal thread-safe state transition dispatcher."""
        self._state = state
        if self._state_callback:
            try:
                self._state_callback(state)
            except Exception as e:
                self.audit_logger.debug(f"Voice state callback error: {e}")

    def get_state(self) -> VoiceState:
        """Returns the current real-time voice state."""
        return self._state

    def is_listening(self) -> bool:
        """Returns True if hands-free standby or active listening is engaged."""
        return self._is_hands_free or self._state in [VoiceState.STANDBY, VoiceState.LISTENING]

    def is_hands_free(self) -> bool:
        """Returns True if the continuous hands-free loop is active."""
        return self._is_hands_free

    def is_speaking(self) -> bool:
        """Returns True if text-to-speech audio playback is in progress."""
        return self._is_speaking

    def is_muted(self) -> bool:
        """Returns True if speaker output is muted."""
        return self._is_muted

    def mute(self) -> None:
        """Mutes audio output without disabling microphone input."""
        self._is_muted = True
        self.tts.stop()
        self._is_speaking = False
        self.audit_logger.info("Voice subsystem speaker output muted.")

    def unmute(self) -> None:
        """Unmutes audio output."""
        self._is_muted = False
        self.audit_logger.info("Voice subsystem speaker output unmuted.")

    def register_spoken_output(self, text: str) -> None:
        """Registers synthesized speech output to suppress acoustic self-recording loopback."""
        if not text or not text.strip():
            return
        clean = text.strip().lower()
        now = time.time()
        self._last_spoke_time = now
        # Keep last 15 seconds of spoken output
        self._recent_spoken_texts = [(t, s) for t, s in self._recent_spoken_texts if (now - t) < 15.0]
        self._recent_spoken_texts.append((now, clean))

    def _is_acoustic_echo(self, text: Optional[str]) -> bool:
        """Checks if transcribed text is an acoustic echo of recently synthesized speech."""
        if not text or not text.strip():
            return False
        clean = text.strip().lower()
        # Strip common trailing punctuation
        clean = re.sub(r"[\s,.:;!?।]+$", "", clean).strip()
        now = time.time()

        # Suppress echo of assistant's wake acknowledgment ("Yes, Sir?")
        if clean in ["yes sir", "yes", "sir", "haan sir", "ji sir", "boliye", "yes, sir?", "ha sir"] and (now - self._last_spoke_time < 3.5):
            return True

        # Prune old entries
        self._recent_spoken_texts = [(t, s) for t, s in self._recent_spoken_texts if (now - t) < 15.0]
        for timestamp, spoken in self._recent_spoken_texts:
            spoken_clean = re.sub(r"[\s,.:;!?।]+$", "", spoken).strip()
            # 1. Direct exact match
            if clean == spoken_clean:
                return True
            # 2. Substantial substring match (e.g., partial capture of assistant's sentence)
            if len(clean) >= 6 and (clean in spoken_clean or (len(spoken_clean) >= 6 and spoken_clean in clean)):
                return True
            # 3. Word token Jaccard overlap for noisy transcripts
            clean_words = set(re.findall(r"\b[\w\d\u0900-\u097F]{3,}\b", clean))
            spoken_words = set(re.findall(r"\b[\w\d\u0900-\u097F]{3,}\b", spoken_clean))
            if len(clean_words) >= 3 and spoken_words:
                overlap = len(clean_words & spoken_words) / len(clean_words)
                if overlap >= 0.65:
                    return True
        return False

    def speak(self, text: str) -> bool:
        """
        Synthesizes text through the active TTS provider.
        Coordinates with microphone capture to prevent acoustic self-recording.
        """
        if self._is_muted or not text or not text.strip():
            return False

        if self.emergency_stop.is_triggered():
            return False

        self.register_spoken_output(text)

        with self._speaking_lock:
            self._is_speaking = True
            prev_state = self._state
            self._set_state(VoiceState.SPEAKING)
            try:
                return self.tts.speak(text)
            finally:
                self._last_spoke_time = time.time()
                self._is_speaking = False
                if self._is_hands_free and not self.emergency_stop.is_triggered():
                    self._set_state(VoiceState.STANDBY)
                elif not self._is_hands_free:
                    self._set_state(VoiceState.OFF)

    def listen_once(self, timeout_sec: float = 5.0) -> Optional[str]:
        """
        Listens for a single speech utterance and returns transcription.
        Safe against concurrent speech playback and acoustic loopback.
        """
        if not self.stt.is_available():
            self.audit_logger.warning("Microphone/STT is unavailable for single-turn listen.")
            return None
        if self.emergency_stop.is_triggered():
            return None

        # Wait if audio output is currently speaking or just finished
        while self._is_speaking:
            time.sleep(0.1)
        if time.time() - self._last_spoke_time < 0.5:
            time.sleep(0.5)

        self._set_state(VoiceState.LISTENING)
        try:
            transcription = self.stt.listen_and_transcribe(timeout_sec=timeout_sec, phrase_time_limit=10.0)
            if transcription:
                if self._is_acoustic_echo(transcription):
                    self.audit_logger.info(f"Acoustic echo suppressed during single-turn: '{transcription}'")
                    return None
                self.audit_logger.info(f"Single-turn voice transcription: '{transcription}'")
            return transcription
        finally:
            self._set_state(VoiceState.STANDBY if self._is_hands_free else VoiceState.OFF)

    def _should_process_command(self, cmd: str) -> bool:
        """Suppresses identical duplicate commands captured within a rapid time window."""
        clean = re.sub(r"[\s,.:;!?।]+", " ", cmd.strip().lower()).strip()
        now = time.time()
        if clean == self._last_processed_command and (now - self._last_processed_time < 2.5):
            self.audit_logger.warning(f"Duplicate voice command suppressed: '{cmd}'")
            return False
        self._last_processed_command = clean
        self._last_processed_time = now
        return True

    def start_hands_free(self) -> bool:
        """Starts the continuous hands-free listening loop safely without duplicates."""
        with self._loop_lock:
            # If already running with an active living thread, do not spawn another
            if self._is_hands_free and self._listen_thread and self._listen_thread.is_alive():
                return True

            if not self.stt.is_available():
                self.audit_logger.warning("Microphone/STT is unavailable; cannot start hands-free.")
                return False

            self._loop_id += 1
            current_id = self._loop_id
            self._is_hands_free = True
            self._set_state(VoiceState.STANDBY)
            self._listen_thread = threading.Thread(
                target=self._hands_free_loop,
                args=(current_id,),
                name=f"JarvisVoiceLoop-{current_id}",
                daemon=True
            )
            self._listen_thread.start()
            self.audit_logger.info(f"Continuous hands-free loop #{current_id} started.")
            return True

    def stop_hands_free(self) -> None:
        """Stops the continuous hands-free loop cleanly and invalidates in-flight threads."""
        with self._loop_lock:
            self._is_hands_free = False
            self._follow_up_active = False
            self._loop_id += 1  # Invalidate any in-flight loop id immediately
            if self._listen_thread and self._listen_thread != threading.current_thread() and self._listen_thread.is_alive():
                self._listen_thread.join(timeout=0.6)
            self._set_state(VoiceState.OFF)
            self.audit_logger.info("Continuous hands-free loop stopped.")

    # Aliases for backward compatibility
    def start_listening(self) -> None:
        self.start_hands_free()

    def stop_listening(self) -> None:
        self.stop_hands_free()

    def _record_turn_timing(
        self,
        capture_sec: float,
        stt_sec: float,
        ai_sec: float,
        tts_sec: float,
        planning_sec: float = 0.0,
        tool_sec: float = 0.0,
        total_turn_sec: Optional[float] = None
    ) -> dict:
        """Stores structured latency metrics across pipeline stages and logs summary."""
        total = total_turn_sec if total_turn_sec is not None else (capture_sec + stt_sec + planning_sec + tool_sec + ai_sec + tts_sec)
        metrics = {
            "capture_duration_sec": round(capture_sec, 3),
            "stt_duration_sec": round(stt_sec, 3),
            "planning_duration_sec": round(planning_sec, 3),
            "tool_duration_sec": round(tool_sec, 3),
            "ai_duration_sec": round(ai_sec, 3),
            "tts_duration_sec": round(tts_sec, 3),
            "total_turn_sec": round(total, 3)
        }
        self.last_pipeline_metrics = metrics
        self.audit_logger.info(
            f"[VOICE_PIPELINE_TIMING] Turn completed | Capture: {capture_sec:.2f}s | "
            f"STT: {stt_sec:.2f}s | Plan: {planning_sec:.2f}s | Tool: {tool_sec:.2f}s | "
            f"AI: {ai_sec:.2f}s | TTS: {tts_sec:.2f}s | Total: {total:.2f}s"
        )
        return metrics

    def get_last_pipeline_metrics(self) -> dict:
        """Returns the most recent measured pipeline timing metrics dictionary."""
        return getattr(self, "last_pipeline_metrics", {})

    def _hands_free_loop(self, loop_id: int) -> None:
        """
        Continuous background loop for wake-phrase detection and hands-free conversation.
        Bound to a specific loop_id generation to prevent zombie/duplicate listener execution.
        """
        try:
            while self._is_hands_free and self._loop_id == loop_id:
                # 1. Emergency stop check
                if self.emergency_stop.is_triggered():
                    time.sleep(0.5)
                    continue

                # 2. Echo suppression: wait while speaking or during reverberation cooldown
                if self._is_speaking or (time.time() - self._last_spoke_time < 0.6):
                    time.sleep(0.15)
                    continue

                if not self._is_hands_free or self._loop_id != loop_id:
                    break

                # 3. Conversational Follow-up Check
                if self._follow_up_active:
                    now = time.time()
                    if now >= self._follow_up_deadline:
                        self._follow_up_active = False
                        self._set_state(VoiceState.STANDBY)
                    else:
                        self._set_state(VoiceState.LISTENING)
                        rem_time = max(1.0, min(3.5, self._follow_up_deadline - now))
                        try:
                            followup_text = self.stt.listen_and_transcribe(timeout_sec=rem_time, phrase_time_limit=10.0)
                        except Exception as e:
                            self.audit_logger.warning(f"Follow-up listen error: {e}")
                            followup_text = None

                        if not self._is_hands_free or self._loop_id != loop_id:
                            break
                        if self.emergency_stop.is_triggered():
                            self._follow_up_active = False
                            continue

                        if followup_text and followup_text.strip():
                            if self._is_acoustic_echo(followup_text):
                                self.audit_logger.info(f"Acoustic echo suppressed during follow-up: '{followup_text}'")
                                continue

                            lower_fu = followup_text.lower().strip()
                            if lower_fu in ["stop", "jarvis stop", "emergency stop", "halt", "ruko", "band karo", "rok do"]:
                                self.emergency_stop.trigger(reason=f"Voice stop command recognized in follow-up ('{lower_fu}')")
                                self._follow_up_active = False
                                continue

                            det_fu, clean_fu = self.wake_detector.detect(followup_text)
                            target_cmd = clean_fu.strip() if (det_fu and clean_fu and len(clean_fu.strip()) > 1) else followup_text.strip()

                            import re
                            if target_cmd and len(target_cmd) > 1 and re.search(r"[\w\d\u0900-\u097F]", target_cmd):
                                if not self._should_process_command(target_cmd):
                                    continue

                                cap_time = getattr(self.stt, "last_capture_duration", 0.0)
                                stt_time = getattr(self.stt, "last_transcription_duration", 0.0)

                                with self._command_lock:
                                    self._set_state(VoiceState.PROCESSING)
                                    t_ai_start = time.perf_counter()
                                    if self._command_handler:
                                        try:
                                            self._command_handler(target_cmd)
                                        except Exception as e:
                                            self.audit_logger.error(f"Voice follow-up command handler error: {e}")
                                    raw_handler_time = time.perf_counter() - t_ai_start

                                    time.sleep(0.05)
                                    while self._is_speaking:
                                        time.sleep(0.05)
                                    tts_time = getattr(self.tts, "last_playback_duration", 0.0)
                                    asst = getattr(self, "assistant", None)
                                    plan_time = getattr(asst, "last_planning_duration", 0.0) if asst else 0.0
                                    tool_time = getattr(asst, "last_tool_duration", 0.0) if asst else 0.0
                                    ai_gen_time = getattr(asst, "last_ai_generation_duration", 0.0) if asst else 0.0
                                    ai_time = ai_gen_time if ai_gen_time > 0 else max(0.0, raw_handler_time - tts_time - plan_time - tool_time)
                                    self._record_turn_timing(
                                        capture_sec=cap_time,
                                        stt_sec=stt_time,
                                        ai_sec=ai_time,
                                        tts_sec=tts_time,
                                        planning_sec=plan_time,
                                        tool_sec=tool_time
                                    )
                                # Renew follow-up window after responding
                                followup_window = getattr(self.settings, "voice_followup_window_sec", 4.5)
                                self._follow_up_active = True
                                self._follow_up_deadline = time.time() + followup_window
                                self._set_state(VoiceState.LISTENING)
                                continue

                        # Timeout / silence in follow-up window -> exit follow-up and return to standby
                        self._follow_up_active = False
                        self._set_state(VoiceState.STANDBY)
                        continue

                # 4. Ensure UI indicates STANDBY
                if self._state != VoiceState.STANDBY:
                    self._set_state(VoiceState.STANDBY)

                # 5. Listen for wake word chunk (with sufficient phrase time limit to avoid truncating single-breath sentences)
                start_listen_time = time.time()
                try:
                    transcription = self.stt.listen_and_transcribe(timeout_sec=2.5, phrase_time_limit=10.0)
                except Exception as e:
                    self.audit_logger.warning(f"Hands-free STT listen error: {e}")
                    time.sleep(0.5)
                    continue

                # 5. Check if terminated or superseded while listening
                if not self._is_hands_free or self._loop_id != loop_id:
                    break
                if self.emergency_stop.is_triggered():
                    continue

                # 6. Self-transcription check: discard audio captured while TTS was active or cooling down
                if self._is_speaking or (start_listen_time < self._last_spoke_time) or (time.time() - self._last_spoke_time < 0.6):
                    continue

                if not transcription or not transcription.strip():
                    continue

                # Discard acoustic echo from recent assistant speech
                if self._is_acoustic_echo(transcription):
                    self.audit_logger.info(f"Acoustic echo suppressed in hands-free loop: '{transcription}'")
                    continue

                # 7. Check for immediate emergency voice stop (English and Hindi)
                lower_raw = transcription.lower().strip()
                if lower_raw in ["stop", "jarvis stop", "emergency stop", "halt", "ruko", "band karo", "rok do"]:
                    self.emergency_stop.trigger(reason=f"Voice stop command recognized ('{lower_raw}')")
                    continue

                # 8. Check for Wake Word presence
                detected, remainder = self.wake_detector.detect(transcription)
                if not detected:
                    continue

                self.audit_logger.info(f"Wake word detected! Payload: '{remainder}'")

                # 9. Handle detected wake word:
                # Case A: User spoke command in the same utterance (e.g., "Hey Jarvis what time is it?")
                # Only execute if remainder contains meaningful words
                clean_remainder = remainder.strip() if remainder else ""
                import re
                if clean_remainder and len(clean_remainder) > 1 and re.search(r"[\w\d\u0900-\u097F]", clean_remainder):
                    if not self._should_process_command(clean_remainder):
                        continue

                    cap_time = getattr(self.stt, "last_capture_duration", 0.0)
                    stt_time = getattr(self.stt, "last_transcription_duration", 0.0)

                    with self._command_lock:
                        self._set_state(VoiceState.PROCESSING)
                        t_ai_start = time.perf_counter()
                        if self._command_handler:
                            try:
                                self._command_handler(clean_remainder)
                            except Exception as e:
                                self.audit_logger.error(f"Voice command handler error: {e}")
                        raw_handler_time = time.perf_counter() - t_ai_start

                        # Wait for any TTS speech triggered by the command to complete
                        time.sleep(0.05)
                        while self._is_speaking:
                            time.sleep(0.05)
                        tts_time = getattr(self.tts, "last_playback_duration", 0.0)
                        asst = getattr(self, "assistant", None)
                        plan_time = getattr(asst, "last_planning_duration", 0.0) if asst else 0.0
                        tool_time = getattr(asst, "last_tool_duration", 0.0) if asst else 0.0
                        ai_gen_time = getattr(asst, "last_ai_generation_duration", 0.0) if asst else 0.0
                        if ai_gen_time > 0:
                            ai_time = ai_gen_time
                        else:
                            ai_time = max(0.0, raw_handler_time - tts_time - plan_time - tool_time)
                        self._record_turn_timing(
                            capture_sec=cap_time,
                            stt_sec=stt_time,
                            ai_sec=ai_time,
                            tts_sec=tts_time,
                            planning_sec=plan_time,
                            tool_sec=tool_time
                        )
                    # Enter conversational follow-up window after handling command
                    followup_window = getattr(self.settings, "voice_followup_window_sec", 4.5)
                    self._follow_up_active = True
                    self._follow_up_deadline = time.time() + followup_window
                    self._set_state(VoiceState.LISTENING)
                    continue

                # Case B: User only said wake word (or remainder was uncertain/noise)
                # Never execute a PC action on wake word alone - speak acknowledgment and actively listen
                self._set_state(VoiceState.SPEAKING)
                self.speak("Yes, Sir?")
                time.sleep(0.2)

                if not self._is_hands_free or self._loop_id != loop_id or self.emergency_stop.is_triggered():
                    continue

                # Actively listen for user's complete follow-up sentence
                self._set_state(VoiceState.LISTENING)
                try:
                    question = self.stt.listen_and_transcribe(timeout_sec=7.0, phrase_time_limit=15.0)
                except Exception as e:
                    self.audit_logger.warning(f"Error capturing follow-up question: {e}")
                    question = None

                if not self._is_hands_free or self._loop_id != loop_id or self.emergency_stop.is_triggered():
                    continue

                if question and question.strip():
                    if self._is_acoustic_echo(question):
                        self.audit_logger.info(f"Acoustic echo suppressed in follow-up question: '{question}'")
                        self._set_state(VoiceState.STANDBY)
                        continue

                    lower_q = question.lower().strip()
                    if lower_q in ["stop", "jarvis stop", "emergency stop", "halt", "ruko", "band karo", "rok do"]:
                        self.emergency_stop.trigger(reason=f"Voice stop command recognized during question ('{lower_q}')")
                        continue

                    # If user repeated the wake word in the question utterance, strip it cleanly
                    detected_in_q, clean_q = self.wake_detector.detect(question)
                    final_q = clean_q.strip() if (detected_in_q and clean_q and len(clean_q.strip()) > 1) else question.strip()

                    # Safety check: ignore very short noise fragments without alphanumeric characters
                    if len(final_q) <= 1 or not re.search(r"[\w\d\u0900-\u097F]", final_q):
                        self.audit_logger.info("Follow-up utterance was empty or noise; skipping command execution.")
                        self._set_state(VoiceState.STANDBY)
                        continue

                    if not self._should_process_command(final_q):
                        self._set_state(VoiceState.STANDBY)
                        continue

                    cap_time = getattr(self.stt, "last_capture_duration", 0.0)
                    stt_time = getattr(self.stt, "last_transcription_duration", 0.0)

                    with self._command_lock:
                        self._set_state(VoiceState.PROCESSING)
                        t_ai_start = time.perf_counter()
                        if self._command_handler:
                            try:
                                self._command_handler(final_q)
                            except Exception as e:
                                self.audit_logger.error(f"Voice command handler error: {e}")
                        raw_handler_time = time.perf_counter() - t_ai_start

                        time.sleep(0.05)
                        while self._is_speaking:
                            time.sleep(0.05)
                        tts_time = getattr(self.tts, "last_playback_duration", 0.0)
                        asst = getattr(self, "assistant", None)
                        plan_time = getattr(asst, "last_planning_duration", 0.0) if asst else 0.0
                        tool_time = getattr(asst, "last_tool_duration", 0.0) if asst else 0.0
                        ai_gen_time = getattr(asst, "last_ai_generation_duration", 0.0) if asst else 0.0
                        if ai_gen_time > 0:
                            ai_time = ai_gen_time
                        else:
                            ai_time = max(0.0, raw_handler_time - tts_time - plan_time - tool_time)
                        self._record_turn_timing(
                            capture_sec=cap_time,
                            stt_sec=stt_time,
                            ai_sec=ai_time,
                            tts_sec=tts_time,
                            planning_sec=plan_time,
                            tool_sec=tool_time
                        )
                else:
                    self.audit_logger.info("No follow-up speech detected after wake acknowledgment.")

                if question and question.strip():
                    followup_window = getattr(self.settings, "voice_followup_window_sec", 4.5)
                    self._follow_up_active = True
                    self._follow_up_deadline = time.time() + followup_window
                    self._set_state(VoiceState.LISTENING)
                else:
                    self._set_state(VoiceState.STANDBY)
        finally:
            if self._loop_id == loop_id:
                self._set_state(VoiceState.OFF)


_voice_manager: Optional[VoiceManager] = None


def get_voice_manager() -> VoiceManager:
    global _voice_manager
    if _voice_manager is None:
        _voice_manager = VoiceManager.get_instance()
    return _voice_manager
