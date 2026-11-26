#!/usr/bin/env python3
"""
JARVIS Personal AI Assistant
Main execution entry point.
"""

from __future__ import annotations
import sys
import argparse
import unittest
from pathlib import Path

# Add project root to sys.path so modules resolve cleanly
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import get_settings
from core.assistant import JarvisAssistant


def run_status():
    """Prints diagnostic system status with clear provider health indicators."""
    assistant = JarvisAssistant()
    status = assistant.get_status()
    print("=" * 60)
    print("JARVIS AI ASSISTANT - SYSTEM DIAGNOSTICS")
    print("=" * 60)
    print(f"{'Primary Provider':<25}: {status.get('primary_provider')}")
    print(f"{'Primary Model':<25}: {status.get('primary_model')}")
    print(f"{'API Key Present':<25}: {status.get('api_key_present')}")
    print(f"{'Provider Status':<25}: {status.get('provider_status')} ({status.get('provider_health_message')})")
    print(f"{'Fallback':<25}: {status.get('fallback_provider')}:{status.get('fallback_model')}")
    print(f"{'Assistant State':<25}: {status.get('status')}")
    print(f"{'Emergency Stop Active':<25}: {status.get('emergency_stop_active')}")
    print(f"{'Confirmation Policy':<25}: {status.get('confirmation_policy')}")
    print(f"{'Voice Subsystem':<25}: {'Enabled' if status.get('voice_enabled') else 'Disabled'}")
    print(f"{'Vision Subsystem':<25}: {'Enabled' if status.get('vision_enabled') else 'Disabled'}")
    print(f"{'Browser Automation':<25}: {'Enabled' if status.get('browser_enabled') else 'Disabled'}")
    print(f"{'Personal Memory':<25}: {'Enabled' if status.get('memory_enabled') else 'Disabled'}")
    print(f"{'Allowed Directories':<25}: {status.get('allowed_directories')}")
    print(f"{'Allowed Applications':<25}: {status.get('allowed_apps')}")
    print("=" * 60)
    if status.get("api_key_present") != "YES":
        print("\n[CONFIGURATION NOTICE]")
        print("Groq API key is not configured. To configure your key locally:")
        print("  1. Edit .env using your editor or run: python main.py --edit-env")
        print("  2. Set: LLM_API_KEY=\"<your-groq-api-key>\"")
        print("  3. Save the file and re-run: python main.py --status")
        print("=" * 60)


def run_tests():
    """Executes the test suite and returns exit code."""
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(PROJECT_ROOT / "tests"), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


def run_cli_text_loop():
    """Runs interactive text conversation loop in terminal."""
    assistant = JarvisAssistant()
    settings = get_settings()

    print("\n" + "=" * 60)
    print(f"  {settings.assistant_name} - PERSONAL DESKTOP AI ASSISTANT")
    print("  Platform: Windows 11 | Local-First Architecture")
    print("=" * 60)
    print("Type your message below. Commands: 'status', 'stop', 'reset', 'exit'\n")

    while True:
        try:
            user_input = input(f"[{settings.user_name}] > ").strip()
            if not user_input:
                continue
            if user_input.lower() in ["exit", "quit", "q"]:
                print(f"[{settings.assistant_name}] Shutting down. Have a productive day, {settings.user_name}.")
                break

            response = assistant.process_text(user_input)
            print(f"[{settings.assistant_name}] {response}\n")

        except KeyboardInterrupt:
            print("\nEmergency interruption detected. Type 'exit' to quit or continue.")
        except Exception as e:
            print(f"[ERROR] An unexpected error occurred: {e}")


def run_desktop_gui():
    """Launches the Tkinter futuristic desktop GUI with fallback to text mode."""
    try:
        from ui.desktop_app import launch_desktop_gui
        launch_desktop_gui()
    except Exception as e:
        print(f"[WARNING] Could not initialize graphical desktop display: {e}")
        print("Falling back to text console interface...")
        run_cli_text_loop()


def open_env_in_editor():
    """Opens root-level .env file safely in local editor (Notepad on Windows) without exposing secrets."""
    env_file = PROJECT_ROOT / ".env"
    if not env_file.exists():
        example_file = PROJECT_ROOT / ".env.example"
        if example_file.exists():
            import shutil
            shutil.copyfile(example_file, env_file)
            print("[INFO] Created '.env' from '.env.example'.")
    print(f"[INFO] Opening {env_file.name} in local editor...")
    if sys.platform == "win32":
        import os
        os.system(f'notepad "{env_file}"')
    else:
        import subprocess
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(env_file)])


def main():
    parser = argparse.ArgumentParser(description="JARVIS Personal AI Assistant")
    parser.add_argument("--gui", action="store_true", help="Launch futuristic desktop GUI (default)")
    parser.add_argument("--text", action="store_true", help="Launch interactive text console mode")
    parser.add_argument("--status", action="store_true", help="Display assistant diagnostics and exit")
    parser.add_argument("--test", action="store_true", help="Run automated test suite")
    parser.add_argument("--edit-env", action="store_true", help="Safely open .env in local editor (Notepad on Windows)")
    parser.add_argument("--version", action="store_true", help="Display version and exit")

    args = parser.parse_args()

    if args.version:
        print("JARVIS Personal AI Assistant v1.0.0 (Windows 11)")
        return

    if args.edit_env:
        open_env_in_editor()
        return

    if args.status:
        run_status()
        return

    if args.test:
        run_tests()
        return

    if args.text:
        run_cli_text_loop()
        return

    # Default to GUI mode
    run_desktop_gui()


if __name__ == "__main__":
    main()
