"""Unit tests for Voice Subsystem."""

import unittest
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from voice.wake_word import WakeWordDetector
from voice.text_to_speech import MockTTS
from voice.speech_to_text import MockSTT
from voice.voice_manager import VoiceManager
from security.emergency_stop import get_emergency_stop


class TestVoiceSubsystem(unittest.TestCase):

    def test_wake_word_detection(self):
        detector = WakeWordDetector("Hey Jarvis")
        
        detected, cmd = detector.detect("Hey Jarvis, open Chrome.")
        self.assertTrue(detected)
        self.assertEqual(cmd, "open chrome.")

        detected2, cmd2 = detector.detect("Jarvis, what is the weather?")
        self.assertTrue(detected2)
        self.assertEqual(cmd2, "what is the weather?")

        detected3, _ = detector.detect("Good morning everyone.")
        self.assertFalse(detected3)

    def test_mock_tts(self):
        tts = MockTTS()
        self.assertTrue(tts.is_available())
        tts.speak("Test speech output")
        self.assertIn("Test speech output", tts.spoken_phrases)

    def test_mock_stt(self):
        stt = MockSTT(["hello assistant", "open notepad"])
        self.assertTrue(stt.is_available())
        first = stt.listen_and_transcribe()
        self.assertEqual(first, "hello assistant")
        second = stt.listen_and_transcribe()
        self.assertEqual(second, "open notepad")
        self.assertIsNone(stt.listen_and_transcribe())

    def test_voice_manager_mute_unmute(self):
        tts = MockTTS()
        stt = MockSTT()
        vm = VoiceManager(stt=stt, tts=tts)

        vm.mute()
        self.assertTrue(vm.is_muted())
        # Speaking while muted should return False and not speak
        result = vm.speak("This should not speak")
        self.assertFalse(result)
        self.assertEqual(len(tts.spoken_phrases), 0)

        vm.unmute()
        self.assertFalse(vm.is_muted())
        result = vm.speak("This should speak")
        self.assertTrue(result)
        self.assertEqual(tts.spoken_phrases[-1], "This should speak")

    def test_voice_emergency_stop_interaction(self):
        es = get_emergency_stop()
        es.reset()

        tts = MockTTS()
        vm = VoiceManager(tts=tts)
        vm.unmute()

        es.trigger(reason="Test voice halt")
        # Speaking while emergency stop is triggered must fail
        result = vm.speak("Attempted speech")
        self.assertFalse(result)
        es.reset()

    def test_voice_manager_listen_once(self):
        stt = MockSTT(["open browser and check weather"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        result = vm.listen_once(timeout_sec=1.0)
        self.assertEqual(result, "open browser and check weather")
        self.assertFalse(vm.is_listening())

    def test_voice_manager_listen_once_with_emergency_stop(self):
        es = get_emergency_stop()
        es.reset()
        stt = MockSTT(["some speech command"])
        vm = VoiceManager(stt=stt)

        es.trigger(reason="Test emergency stop during listen")
        result = vm.listen_once(timeout_sec=1.0)
        self.assertIsNone(result)
        es.reset()

    def test_voice_manager_mute_does_not_block_listening(self):
        """Muting speaker output must not disable microphone transcription."""
        stt = MockSTT(["mute test query"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        vm.mute()
        self.assertTrue(vm.is_muted())
        # Audio output should be blocked
        self.assertFalse(vm.speak("Test speech output"))
        # Audio input via listen_once must still work
        transcription = vm.listen_once(timeout_sec=1.0)
        self.assertEqual(transcription, "mute test query")

    def test_voice_manager_command_handler(self):
        received = []
        def handler(cmd):
            received.append(cmd)

        vm = VoiceManager(stt=MockSTT(), tts=MockTTS())
        vm.set_command_handler(handler)
        self.assertIsNotNone(vm._command_handler)
        vm._command_handler("test voice command")
        self.assertEqual(received, ["test voice command"])

    def test_wake_word_variants(self):
        detector = WakeWordDetector("Hey Jarvis")
        # Test conversational greeting variants
        detected, cmd = detector.detect("Hey Jarvis, check my email")
        self.assertTrue(detected)
        self.assertEqual(cmd, "check my email")

        detected, cmd = detector.detect("Hi Jarvis, what time is it")
        self.assertTrue(detected)
        self.assertEqual(cmd, "what time is it")

        detected, cmd = detector.detect("Hello Jarvis, summarize notifications")
        self.assertTrue(detected)
        self.assertEqual(cmd, "summarize notifications")

        detected, cmd = detector.detect("Ok Jarvis, play music")
        self.assertTrue(detected)
        self.assertEqual(cmd, "play music")

        detected, cmd = detector.detect("Good morning everyone")
        self.assertFalse(detected)

    def test_hands_free_start_stop_lifecycle(self):
        stt = MockSTT()
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        self.assertFalse(vm.is_hands_free())
        self.assertEqual(vm.get_state().value, "OFF")

        self.assertTrue(vm.start_hands_free())
        self.assertTrue(vm.is_hands_free())
        self.assertEqual(vm.get_state().value, "STANDBY")

        # Duplicate start must not spawn new loops
        self.assertTrue(vm.start_hands_free())
        self.assertTrue(vm.is_hands_free())

        vm.stop_hands_free()
        self.assertFalse(vm.is_hands_free())
        self.assertEqual(vm.get_state().value, "OFF")

    def test_hands_free_single_breath_command(self):
        import time
        stt = MockSTT(["Hey Jarvis what time is it?"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        received_commands = []
        vm.set_command_handler(lambda cmd: received_commands.append(cmd))

        vm.start_hands_free()
        # Allow background loop to process the queued audio
        for _ in range(20):
            if received_commands:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        self.assertEqual(received_commands, ["what time is it?"])

    def test_hands_free_two_stage_conversation(self):
        import time
        # Stage 1: Wake word only -> triggers "Yes, Sir?" acknowledgment
        # Stage 2: Question utterance
        stt = MockSTT(["Hey Jarvis", "what is the capital of France?"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)
        vm.unmute()

        received_commands = []
        vm.set_command_handler(lambda cmd: received_commands.append(cmd))

        vm.start_hands_free()
        for _ in range(30):
            if received_commands:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        # Verify acknowledgment was synthesized
        self.assertIn("Yes, Sir?", tts.spoken_phrases)
        # Verify question was routed to command handler
        self.assertEqual(received_commands, ["what is the capital of France?"])

    def test_hands_free_repeated_followup_questions(self):
        import time
        stt = MockSTT(["Hey Jarvis what is 2 plus 2?", "Hey Jarvis what is 3 plus 3?"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        received_commands = []
        vm.set_command_handler(lambda cmd: received_commands.append(cmd))

        vm.start_hands_free()
        for _ in range(40):
            if len(received_commands) >= 2:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        self.assertEqual(received_commands, ["what is 2 plus 2?", "what is 3 plus 3?"])

    def test_hands_free_voice_stop_command(self):
        import time
        es = get_emergency_stop()
        es.reset()
        stt = MockSTT(["stop"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        vm.start_hands_free()
        for _ in range(20):
            if es.is_triggered():
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        self.assertTrue(es.is_triggered())
        es.reset()

    def test_hands_free_microphone_error_resilience(self):
        import time
        from voice.speech_to_text import BaseSTTProvider

        class FlakySTT(BaseSTTProvider):
            def __init__(self):
                self.calls = 0
            def is_available(self):
                return True
            def listen_and_transcribe(self, timeout_sec=5.0, phrase_time_limit=10.0):
                self.calls += 1
                if self.calls == 1:
                    raise IOError("Simulated microphone driver glitch")
                elif self.calls == 2:
                    return "Hey Jarvis system status"
                return None

        stt = FlakySTT()
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        received_commands = []
        vm.set_command_handler(lambda cmd: received_commands.append(cmd))

        vm.start_hands_free()
        for _ in range(30):
            if received_commands:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        self.assertEqual(received_commands, ["system status"])

    def test_prevent_duplicate_hands_free_loops(self):
        stt = MockSTT()
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        self.assertTrue(vm.start_hands_free())
        initial_thread = vm._listen_thread
        initial_loop_id = vm._loop_id

        # Calling start_hands_free again while running must not spawn a new thread
        self.assertTrue(vm.start_hands_free())
        self.assertIs(vm._listen_thread, initial_thread)
        self.assertEqual(vm._loop_id, initial_loop_id)

        vm.stop_hands_free()
        self.assertFalse(vm.is_hands_free())

    def test_duplicate_command_suppression(self):
        vm = VoiceManager(stt=MockSTT(), tts=MockTTS())
        # First submission succeeds
        self.assertTrue(vm._should_process_command("what is the weather"))
        # Immediate duplicate submission within 2.5s window must be suppressed
        self.assertFalse(vm._should_process_command("what is the weather"))
        self.assertFalse(vm._should_process_command("  WHAT IS THE WEATHER  "))
        # Different command is allowed
        self.assertTrue(vm._should_process_command("tell me a joke"))

    def test_repeated_wake_word_in_question_window(self):
        import time
        # User says "Hey Jarvis" to wake, and then in the question window repeats "Hey Jarvis what time is it?"
        stt = MockSTT(["Hey Jarvis", "Hey Jarvis what time is it?"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)
        vm.unmute()

        received_commands = []
        vm.set_command_handler(lambda cmd: received_commands.append(cmd))

        vm.start_hands_free()
        for _ in range(30):
            if received_commands:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        # Redundant wake word in question must be stripped
        self.assertEqual(received_commands, ["what time is it?"])

    def test_desktop_app_has_time_module_imported(self):
        import ui.desktop_app
        self.assertTrue(hasattr(ui.desktop_app, "time"))

    def test_devanagari_and_hinglish_wake_words(self):
        """Verifies wake word recognition for Hindi, Hinglish, and Devanagari script."""
        detector = WakeWordDetector("Hey Jarvis")

        # Latin Hinglish
        det1, rem1 = detector.detect("suno jarvis notepad kholo")
        self.assertTrue(det1)
        self.assertEqual(rem1, "notepad kholo")

        det2, rem2 = detector.detect("arey jarvis what is the time")
        self.assertTrue(det2)
        self.assertEqual(rem2, "what is the time")

        det3, rem3 = detector.detect("namaste jarvis kaise ho")
        self.assertTrue(det3)
        self.assertEqual(rem3, "kaise ho")

        # Native Devanagari script
        det4, rem4 = detector.detect("हे जार्विस नोटपैड खोलो")
        self.assertTrue(det4)
        self.assertEqual(rem4, "नोटपैड खोलो")

        det5, rem5 = detector.detect("सुनो जार्विस, आज का मौसम बताओ।")
        self.assertTrue(det5)
        self.assertEqual(rem5, "आज का मौसम बताओ।")

        det6, rem6 = detector.detect("जार्विस क्या हाल है")
        self.assertTrue(det6)
        self.assertEqual(rem6, "क्या हाल है")

        det7, rem7 = detector.detect("जार्विस")
        self.assertTrue(det7)
        self.assertEqual(rem7, "")

    def test_pipeline_timing_metrics(self):
        """Verifies structured latency timing metrics across all pipeline stages."""
        import time
        stt = MockSTT(["Hey Jarvis tell me system status"])
        stt.last_capture_duration = 0.85
        stt.last_transcription_duration = 0.42

        tts = MockTTS()
        tts.last_playback_duration = 0.65

        vm = VoiceManager(stt=stt, tts=tts)
        processed_cmds = []

        def handler(cmd):
            processed_cmds.append(cmd)
            # Simulate brief AI processing
            time.sleep(0.05)

        vm.set_command_handler(handler)
        vm.start_hands_free()

        for _ in range(30):
            if processed_cmds:
                break
            time.sleep(0.05)

        vm.stop_hands_free()

        self.assertEqual(processed_cmds, ["tell me system status"])
        metrics = vm.last_pipeline_metrics
        self.assertIn("capture_duration_sec", metrics)
        self.assertIn("stt_duration_sec", metrics)
        self.assertIn("ai_duration_sec", metrics)
        self.assertIn("tts_duration_sec", metrics)
        self.assertIn("total_turn_sec", metrics)
        self.assertGreater(metrics["total_turn_sec"], 0.0)

    def test_hindi_emergency_stop_voice_command(self):
        """Verifies Hindi stop phrases trigger emergency halt."""
        import time
        es = get_emergency_stop()
        es.reset()

        stt = MockSTT(["ruko"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        vm.start_hands_free()
        for _ in range(20):
            if es.is_triggered():
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        self.assertTrue(es.is_triggered())
        es.reset()

    def test_sentence_capture_after_wake_word(self):
        """Verifies complete multi-word sentence is captured in single breath and two-stage interaction."""
        import time
        long_sentence = "please check available disk space and list running processes on my computer"
        stt = MockSTT([f"Hey Jarvis {long_sentence}"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        received_commands = []
        vm.set_command_handler(lambda cmd: received_commands.append(cmd))

        vm.start_hands_free()
        for _ in range(30):
            if received_commands:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        self.assertEqual(received_commands, [long_sentence])

    def test_fast_path_browser_youtube_and_hindi_apps(self):
        """Verifies fast deterministic task planning for browser, YouTube, and Hindi app commands."""
        from core.planner import TaskPlanner
        planner = TaskPlanner()

        # YouTube
        plan_yt = planner.create_plan("Open YouTube")
        self.assertEqual(plan_yt.steps[0].tool_name, "browser")
        self.assertEqual(plan_yt.steps[0].arguments["url"], "https://www.youtube.com")

        # Browser
        plan_br = planner.create_plan("Open browser")
        self.assertEqual(plan_br.steps[0].tool_name, "browser")
        self.assertEqual(plan_br.steps[0].arguments["url"], "https://www.google.com")

        # Hindi Notepad
        plan_np = planner.create_plan("notepad kholo")
        self.assertEqual(plan_np.steps[0].tool_name, "application")
        self.assertEqual(plan_np.steps[0].arguments["app_name"], "notepad.exe")

        # Hindi Chrome
        plan_ch = planner.create_plan("chrome open karo")
        self.assertEqual(plan_ch.steps[0].tool_name, "application")
        self.assertEqual(plan_ch.steps[0].arguments["app_name"], "chrome.exe")

        # Hindi Calculator
        plan_calc = planner.create_plan("calculator kholo")
        self.assertEqual(plan_calc.steps[0].tool_name, "application")
        self.assertEqual(plan_calc.steps[0].arguments["app_name"], "calc.exe")

    def test_hindi_intent_detection(self):
        """Verifies Brain intent classifier correctly routes Hindi/Hinglish requests."""
        from core.brain import Brain, UserIntent
        brain = Brain()

        self.assertEqual(brain.detect_intent("notepad kholo"), UserIntent.TASK)
        self.assertEqual(brain.detect_intent("browser open karo"), UserIntent.TASK)
        self.assertEqual(brain.detect_intent("kaise ho aap?"), UserIntent.QUESTION)
        self.assertEqual(brain.detect_intent("aaj ka mausam kaisa hai"), UserIntent.QUESTION)

    def test_empty_and_noise_transcripts_handled_safely(self):
        """Verifies empty strings, whitespace, and noise tokens do not trigger commands."""
        import time
        stt = MockSTT(["", "   ", None, "Hey Jarvis what is 1 plus 1?"])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)

        received_commands = []
        vm.set_command_handler(lambda cmd: received_commands.append(cmd))

        vm.start_hands_free()
        for _ in range(40):
            if received_commands:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        self.assertEqual(received_commands, ["what is 1 plus 1?"])

    def test_assistant_spoken_sentence_extraction(self):
        """Verifies assistant extracts concise spoken responses stripped of markdown, code, and bullets."""
        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()

        # Multi-sentence markdown with code and bullet points
        raw_text = (
            "Python ek high-level, interpreted programming language hai jo simple aur readable syntax ke liye jani jati hai.\n\n"
            "Features include:\n"
            "- **Easy to learn**: Beginners ke liye bahut acchi hai.\n"
            "- **Libraries**: NumPy, Pandas, etc.\n"
            "```python\nprint('hello world')\n```"
        )
        spoken = ast._extract_spoken_sentence(raw_text, max_chars=140)
        self.assertNotIn("```", spoken)
        self.assertNotIn("**", spoken)
        self.assertNotIn("- Easy to learn", spoken)
        self.assertLessEqual(len(spoken), 140)
        self.assertTrue(spoken.startswith("Python ek high-level"))

    def test_process_text_on_text_ready_callback(self):
        """Verifies process_text triggers on_text_ready before speech synthesis completes."""
        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()

        ready_text = []
        res = ast.process_text("reset", on_text_ready=lambda t: ready_text.append(t))
        self.assertEqual(len(ready_text), 1)
        self.assertEqual(ready_text[0], res)

    def test_pipeline_timing_no_tts_double_count(self):
        """Verifies VoiceManager._record_turn_timing calculates total latency cleanly without double-counting TTS in AI duration."""
        vm = VoiceManager(stt=MockSTT([]), tts=MockTTS())
        metrics = vm._record_turn_timing(capture_sec=1.5, stt_sec=0.8, ai_sec=1.2, tts_sec=2.0)
        self.assertEqual(metrics["capture_duration_sec"], 1.5)
        self.assertEqual(metrics["stt_duration_sec"], 0.8)
        self.assertEqual(metrics["ai_duration_sec"], 1.2)
        self.assertEqual(metrics["tts_duration_sec"], 2.0)
        self.assertEqual(metrics["total_turn_sec"], 5.5)

    def test_duplicate_voice_command_suppression(self):
        """Verifies rapid duplicate voice commands are cleanly suppressed by VoiceManager."""
        vm = VoiceManager(stt=MockSTT([]), tts=MockTTS())
        # First command processed
        self.assertTrue(vm._should_process_command("notepad kholo"))
        # Rapid duplicate within 2.5s window must be suppressed
        self.assertFalse(vm._should_process_command("notepad kholo"))
        # Different command must be permitted
        self.assertTrue(vm._should_process_command("open browser"))

    def test_expanded_hindi_and_hinglish_wake_words(self):
        """Verifies extended conversational Hindi, Hinglish, and Devanagari wake word variants."""
        detector = WakeWordDetector("Hey Jarvis")

        # Hinglish variants with suffixes and honorifics
        det1, rem1 = detector.detect("jarvis bhai notepad kholo")
        self.assertTrue(det1)
        self.assertEqual(rem1, "notepad kholo")

        det2, rem2 = detector.detect("jarvis ji system status batao")
        self.assertTrue(det2)
        self.assertEqual(rem2, "system status batao")

        det3, rem3 = detector.detect("arre jarvis what is the time")
        self.assertTrue(det3)
        self.assertEqual(rem3, "what is the time")

        det4, rem4 = detector.detect("oye jarvis calculator kholo")
        self.assertTrue(det4)
        self.assertEqual(rem4, "calculator kholo")

        det5, rem5 = detector.detect("jarvis suno volume badhao")
        self.assertTrue(det5)
        self.assertEqual(rem5, "volume badhao")

        # Devanagari Hindi variants
        det6, rem6 = detector.detect("जार्विस सुनो क्रोम खोलो")
        self.assertTrue(det6)
        self.assertEqual(rem6, "क्रोम खोलो")

        det7, rem7 = detector.detect("जार्विस जी सिस्टम बताओ")
        self.assertTrue(det7)
        self.assertEqual(rem7, "सिस्टम बताओ")

        det8, rem8 = detector.detect("जार्विस")
        self.assertTrue(det8)
        self.assertEqual(rem8, "")

    def test_wake_word_false_positive_words_rejected(self):
        """Verifies words that contain sub-strings like 'jar' or 'vis' do not falsely trigger wake word."""
        detector = WakeWordDetector("Hey Jarvis")

        # Words with embedded syllables must be rejected by word boundary regex
        det1, _ = detector.detect("we are deploying a new microservice today")
        self.assertFalse(det1)

        det2, _ = detector.detect("learning javascript for web development")
        self.assertFalse(det2)

        det3, _ = detector.detect("the traffic on the highway is terrible")
        self.assertFalse(det3)

        det4, _ = detector.detect("farmers celebrate the autumn harvest")
        self.assertFalse(det4)

    def test_wake_word_ignores_noise_and_short_fragments(self):
        """Verifies short noise bursts, isolated punctuation, and empty fragments are safely rejected."""
        detector = WakeWordDetector("Hey Jarvis")

        self.assertFalse(detector.detect("")[0])
        self.assertFalse(detector.detect("   ")[0])
        self.assertFalse(detector.detect(".")[0])
        self.assertFalse(detector.detect("...")[0])
        self.assertFalse(detector.detect("--")[0])
        self.assertFalse(detector.detect("a")[0])
        self.assertFalse(detector.detect("k")[0])
        self.assertFalse(detector.detect("oh")[0])

    def test_wake_word_uncertain_remainder_never_executes_pc_action(self):
        """Verifies an uncertain or empty wake match only prompts acknowledgment ('Yes, Sir?') without PC action."""
        import time
        # Utterance 1: Wake word with trailing noise dot
        stt = MockSTT(["Hey Jarvis ."])
        tts = MockTTS()
        vm = VoiceManager(stt=stt, tts=tts)
        vm.unmute()

        executed_commands = []
        vm.set_command_handler(lambda cmd: executed_commands.append(cmd))

        vm.start_hands_free()
        for _ in range(20):
            if tts.spoken_phrases:
                break
            time.sleep(0.05)

        vm.stop_hands_free()
        # Must have acknowledged with "Yes, Sir?" rather than executing any command
        self.assertIn("Yes, Sir?", tts.spoken_phrases)
        self.assertEqual(executed_commands, [])

    def test_whisper_noise_and_hallucination_detection(self):
        """Verifies SystemSTT identifies common Whisper silence hallucinations and background noise artifacts."""
        from voice.speech_to_text import SystemSTT

        self.assertTrue(SystemSTT.is_noise_or_hallucination("Thank you."))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Thank you for watching."))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Thanks for watching!"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Please subscribe."))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("Subtitles by Amara.org"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("..."))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("-----"))
        self.assertTrue(SystemSTT.is_noise_or_hallucination("C"))

        # Genuine speech inputs must not be flagged as noise
        self.assertFalse(SystemSTT.is_noise_or_hallucination("notepad kholo"))
        self.assertFalse(SystemSTT.is_noise_or_hallucination("what is python"))
        self.assertFalse(SystemSTT.is_noise_or_hallucination("सिस्टम स्टेटस बताओ"))

    def test_conversational_followup_repeat_karo(self):
        """Verifies 'repeat karo' causes JARVIS to repeat the last assistant response."""
        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()

        # Prime assistant context with an initial assistant response
        ast.context.add_assistant_message("Python is a versatile programming language.")

        resp = ast.process_text("repeat karo")
        self.assertIn("Python is a versatile programming language.", resp)
        self.assertTrue(resp.startswith("Repeating previous response"))

    def test_conversational_followup_short_mein_batao(self):
        """Verifies 'short mein batao' extracts a concise 1-sentence summary of the last response."""
        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()

        long_explanation = (
            "Python was created by Guido van Rossum and released in 1991. "
            "It emphasizes code readability with prominent indentation. "
            "Its syntax allows programmers to express concepts in fewer lines of code."
        )
        ast.context.add_assistant_message(long_explanation)

        resp = ast.process_text("short mein batao")
        self.assertTrue(resp.startswith("Summary:"))
        self.assertIn("Python was created by Guido van Rossum", resp)
        self.assertLessEqual(len(resp), 150)

    def test_ambiguous_command_safety_clarifications(self):
        """Verifies ambiguous commands (kholo, band karo, delete) prompt for clarification instead of guessing."""
        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()

        resp_open = ast.process_text("kholo")
        self.assertIn("Which application or website would you like me to open", resp_open)

        resp_close = ast.process_text("band karo")
        self.assertIn("Which application would you like me to close", resp_close)

        resp_del = ast.process_text("delete karo")
        self.assertIn("Which file would you like to delete", resp_del)

    def test_acoustic_echo_suppression(self):
        """Verifies that speech synthesized by JARVIS is recognized as acoustic echo and not treated as a user command."""
        vm = VoiceManager(stt=MockSTT([]), tts=MockTTS())
        spoken_response = "Operation completed successfully, Sir."
        vm.register_spoken_output(spoken_response)

        # Direct loopback match
        self.assertTrue(vm._is_acoustic_echo(spoken_response))
        self.assertTrue(vm._is_acoustic_echo("Operation completed successfully"))
        # Unrelated user command is NOT flagged as echo
        self.assertFalse(vm._is_acoustic_echo("open google chrome browser"))

    def test_planner_vscode_and_python_diagnostics(self):
        """Verifies TaskPlanner fast-path handles VS Code, Devanagari Hindi apps, and Python diagnostics."""
        from core.planner import TaskPlanner
        planner = TaskPlanner()

        # VS Code launch
        plan_vs = planner.create_plan("open vs code")
        self.assertEqual(plan_vs.steps[0].tool_name, "application")
        self.assertEqual(plan_vs.steps[0].arguments["app_name"], "code.cmd")

        plan_vs_hi = planner.create_plan("vscode kholo")
        self.assertEqual(plan_vs_hi.steps[0].tool_name, "application")
        self.assertEqual(plan_vs_hi.steps[0].arguments["app_name"], "code.cmd")

        # Python diagnostics
        plan_py = planner.create_plan("python version check karo")
        self.assertEqual(plan_py.steps[0].tool_name, "system_info")
        self.assertEqual(plan_py.steps[0].arguments["metric"], "os")

        # Devanagari YouTube
        plan_yt_hi = planner.create_plan("यूट्यूब खोलो")
        self.assertEqual(plan_yt_hi.steps[0].tool_name, "browser")
        self.assertEqual(plan_yt_hi.steps[0].arguments["url"], "https://www.youtube.com")

        # Devanagari Chrome
        plan_ch_hi = planner.create_plan("क्रोम खोलो")
        self.assertEqual(plan_ch_hi.steps[0].tool_name, "application")
        self.assertEqual(plan_ch_hi.steps[0].arguments["app_name"], "chrome.exe")

    def test_original_transcript_preserved_in_context(self):
        """Verifies that the exact raw transcription is preserved in context history without silent rewriting."""
        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()

        raw_spoken_text = "suno jarvis python ka version kya hai"
        ast.process_text(raw_spoken_text)

        # Context history must preserve the raw transcript exactly
        user_history = [m for m in ast.context.messages if m.role == "user"]
        self.assertTrue(len(user_history) > 0)
        self.assertEqual(user_history[-1].content, raw_spoken_text)

    # -------------------------------------------------------------------------
    # Phase 7: Voice Intelligence, Latency & Reliability Tests
    # -------------------------------------------------------------------------

    def test_phase7_speech_sanitization_removes_markdown_and_tables(self):
        """Verifies Markdown headers, tables, code blocks, URLs, and dividers are stripped for TTS."""
        from voice.speech_sanitizer import clean_text_for_speech

        raw_markdown = (
            "### System Report\n\n"
            "Here is the current resource status:\n\n"
            "| Metric | Usage | Status |\n"
            "| :--- | :--- | :--- |\n"
            "| CPU | 15% | Nominal |\n"
            "| Memory | 42% | Healthy |\n\n"
            "For full logs, visit https://intranet.local/status/logs.\n\n"
            "```python\n"
            "def check_health():\n"
            "    return True\n"
            "```\n"
            "All background services are running smoothly."
        )

        cleaned = clean_text_for_speech(raw_markdown, max_chars=180)

        # Spoken text must not contain markdown tables or symbols
        self.assertNotIn("|", cleaned)
        self.assertNotIn("---", cleaned)
        self.assertNotIn("###", cleaned)
        self.assertNotIn("https://", cleaned)
        self.assertNotIn("def check_health", cleaned)
        self.assertNotIn("```", cleaned)
        # Should retain natural spoken phrasing
        self.assertIn("System Report", cleaned)

    def test_phase7_speech_sanitization_expands_units_and_abbreviations(self):
        """Verifies technical units, percentages, and abbreviations are expanded naturally for TTS."""
        from voice.speech_sanitizer import clean_text_for_speech

        text = "Your CPU load is 85% with 16 GB of RAM on Windows OS. Launching calc.exe via API."
        cleaned = clean_text_for_speech(text)

        # Assert expansions
        self.assertIn("percent", cleaned)
        self.assertIn("gigabytes", cleaned)
        self.assertIn("R A M", cleaned)
        self.assertIn("C P U", cleaned)
        self.assertIn("O S", cleaned)
        self.assertIn("Calculator", cleaned)
        self.assertIn("A P I", cleaned)
        self.assertNotIn("calc.exe", cleaned)
        self.assertNotIn("85%", cleaned)

    def test_phase7_speech_sanitization_hindi_and_hinglish(self):
        """Verifies Hindi Devanagari danda punctuation and Hinglish speech are cleanly handled."""
        from voice.speech_sanitizer import clean_text_for_speech

        # Hindi with Devanagari danda
        hindi_text = "नमस्ते सर। आपका सिस्टम पूरी तरह सुरक्षित है और सभी प्रक्रियाएं सामान्य हैं।"
        cleaned_hi = clean_text_for_speech(hindi_text, max_chars=80)
        self.assertTrue(cleaned_hi.startswith("नमस्ते सर"))
        self.assertLessEqual(len(cleaned_hi), 85)

        # Hinglish technical sentence
        hinglish_text = "Haan Sir, main VS Code aur Edge browser open kar raha hoon."
        cleaned_hinglish = clean_text_for_speech(hinglish_text)
        self.assertIn("Haan Sir", cleaned_hinglish)
        self.assertIn("V S Code", cleaned_hinglish)

    def test_phase7_concise_tts_retains_full_gui_text(self):
        """Verifies full response is retained for the GUI while concise speech is passed to TTS."""
        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()

        # Execute system info command
        full_gui_response = ast.process_text("system info")

        # Full GUI response must contain detailed tables or lists
        self.assertTrue(len(full_gui_response) > 50)
        self.assertIn("System Information", full_gui_response)

        # Spoken extraction must be concise and free of raw markdown
        spoken = ast._extract_spoken_sentence(full_gui_response)
        self.assertLess(len(spoken), len(full_gui_response))
        self.assertNotIn("|", spoken)
        self.assertNotIn("---", spoken)
        self.assertTrue(len(spoken) <= 150)

    def test_phase7_granular_pipeline_timing_metrics(self):
        """Verifies non-overlapping granular stage timing metrics across the voice-AI pipeline."""
        tts = MockTTS()
        stt = MockSTT(["system info"])
        vm = VoiceManager(stt=stt, tts=tts)

        from core.assistant import JarvisAssistant
        ast = JarvisAssistant()
        vm.assistant = ast
        vm.set_command_handler(lambda cmd: ast.process_text(cmd))

        # Perform a single listen & turn
        res = vm.listen_once(timeout_sec=1.0)
        self.assertEqual(res, "system info")

        # Process the command to trigger pipeline timing record
        ast_resp = ast.process_text(res)
        vm.speak(ast_resp)
        vm._record_turn_timing(
            capture_sec=0.12,
            stt_sec=0.45,
            planning_sec=ast.last_planning_duration,
            tool_sec=ast.last_tool_duration,
            ai_sec=ast.last_ai_generation_duration,
            tts_sec=tts.last_playback_duration,
            total_turn_sec=0.12 + 0.45 + ast.last_planning_duration + ast.last_tool_duration + ast.last_ai_generation_duration + tts.last_playback_duration
        )

        metrics = vm.get_last_pipeline_metrics()
        self.assertIn("capture_duration_sec", metrics)
        self.assertIn("stt_duration_sec", metrics)
        self.assertIn("planning_duration_sec", metrics)
        self.assertIn("tool_duration_sec", metrics)
        self.assertIn("ai_duration_sec", metrics)
        self.assertIn("tts_duration_sec", metrics)
        self.assertIn("total_turn_sec", metrics)

        # All stage metrics must be non-negative floats
        for stage, duration in metrics.items():
            self.assertIsInstance(duration, float, f"{stage} must be float")
            self.assertGreaterEqual(duration, 0.0, f"{stage} must be >= 0")

        # Assistant status must also expose stage breakdown
        ast_status = ast.get_status()
        self.assertIn("last_planning_duration_sec", ast_status)
        self.assertIn("last_tool_duration_sec", ast_status)
        self.assertIn("last_ai_generation_duration_sec", ast_status)

    def test_phase7_enhanced_acoustic_echo_suppression(self):
        """Verifies Jaccard token overlap, exact echo, and wake acknowledgment echo suppression."""
        import time
        vm = VoiceManager(stt=MockSTT([]), tts=MockTTS())
        spoken_response = "I have checked your system status and CPU load is 15 percent, Sir."
        vm.register_spoken_output(spoken_response)

        # 1. Exact match
        self.assertTrue(vm._is_acoustic_echo(spoken_response))

        # 2. Substring echo
        self.assertTrue(vm._is_acoustic_echo("system status and CPU load is 15 percent"))

        # 3. High Jaccard token overlap (approximate echo from microphone acoustics)
        echo_variant = "checked system status CPU load 15 percent Sir"
        self.assertTrue(vm._is_acoustic_echo(echo_variant))

        # 4. Self-acknowledgment suppression after "Yes, Sir?"
        vm.register_spoken_output("Yes, Sir?")
        self.assertTrue(vm._is_acoustic_echo("yes sir"))
        self.assertTrue(vm._is_acoustic_echo("yes"))
        self.assertTrue(vm._is_acoustic_echo("sir"))
        self.assertTrue(vm._is_acoustic_echo("haan sir"))
        self.assertTrue(vm._is_acoustic_echo("ji sir"))

        # 5. Genuine new user command is NOT suppressed
        self.assertFalse(vm._is_acoustic_echo("open google chrome browser and search python"))
        self.assertFalse(vm._is_acoustic_echo("what is the weather today in Delhi"))

    def test_phase7_microphone_error_handled_gracefully(self):
        """Verifies SystemSTT handles missing microphone / audio device error gracefully."""
        from unittest.mock import patch
        from voice.speech_to_text import SystemSTT

        stt = SystemSTT()
        with patch.object(stt, "is_available", return_value=True):
            with patch("speech_recognition.Microphone", side_effect=OSError("No default input device available")):
                result = stt.listen_and_transcribe(timeout_sec=1.0)
                # Must return None safely without raising uncaught exception
                self.assertIsNone(result)

    def test_phase7_system_sapi_tts_subprocess_cleanup(self):
        """Verifies SystemSapiTTS worker process and pipes are cleanly closed without leaks."""
        from unittest.mock import MagicMock, patch
        from voice.text_to_speech import SystemSapiTTS

        with patch.object(SystemSapiTTS, "_start_persistent_worker", return_value=True):
            tts = SystemSapiTTS()
            mock_proc = MagicMock()
            mock_stdin = MagicMock()
            mock_stdout = MagicMock()
            mock_proc.stdin = mock_stdin
            mock_proc.stdout = mock_stdout
            mock_proc.poll.return_value = None
            tts._persistent_worker = mock_proc

            # Calling close must close stdin, stdout, and kill process
            tts.close()
            mock_stdin.close.assert_called_once()
            mock_stdout.close.assert_called_once()
            mock_proc.kill.assert_called_once()
            self.assertIsNone(tts._persistent_worker)


if __name__ == "__main__":
    unittest.main()




