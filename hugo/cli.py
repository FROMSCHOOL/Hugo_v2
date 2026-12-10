r"""Standalone Terminal AI Chatbot for the Hugo Laptop Central Brain.

Connects Priority Event Bus + Finite State Machine + SQLite Memory +
Hack Club AI (reasoning & web surfing) + Chatterbox-Turbo (350M) + hugo_dsp.py +
40ms RMS lip-sync + USB Serial bridge directly in the terminal—no web UI needed.

Run:
    ..\.venv-chatterbox\Scripts\python.exe -m hugo.cli
    ..\.venv-chatterbox\Scripts\python.exe -m hugo.cli --mock-tts
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import sys
from typing import Any

from hugo.config import HugoSettings
from hugo.events.models import EventType, normalize_event
from hugo.server.orchestrator import HugoOrchestrator


def _play_wav_bytes_sync(wav_bytes: bytes) -> None:
    """Play WAV bytes on laptop speakers (Windows stdlib winsound, non-fatal fallback)."""
    if not wav_bytes:
        return
    if sys.platform == "win32":
        import winsound

        winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)


async def run_terminal_brain(*, mock_tts: bool = False, show_traces: bool = True) -> None:
    cfg = HugoSettings.from_env()
    if mock_tts:
        cfg.tts_backend = "mock"
    cfg.mock_serial = True

    done_event = asyncio.Event()

    async def on_tablet_msg(msg: dict[str, Any]) -> None:
        mtype = msg.get("type")
        if mtype == "ui_state":
            ui = msg.get("ui_status", "IDLE")
            if ui in ("THINKING", "SURFING", "ONBOARDING", "ALERT_CHECK"):
                print(f"\n[STATE] -> {ui}", flush=True)
        elif mtype == "speak":
            spoken = msg.get("spoken_text", "")
            print(f"\nHugo: {spoken}", flush=True)
            if msg.get("results_summary"):
                print(f"  [Summary] {msg['results_summary']}", flush=True)
            if msg.get("training_or_care_steps"):
                for idx, step in enumerate(msg["training_or_care_steps"], 1):
                    print(f"  {idx}. {step}", flush=True)
            if msg.get("offer_lollipop"):
                print("  [Lollipop Comfort Mode] Please take a lollipop!", flush=True)
            b64 = msg.get("audio_wav_b64", "")
            if b64:
                wav_bytes = base64.b64decode(b64)
                await asyncio.to_thread(_play_wav_bytes_sync, wav_bytes)
            done_event.set()
        elif mtype == "session_closed":
            print("\n[SESSION CLOSED] Returned to IDLE.", flush=True)
            done_event.set()

    async def on_admin_msg(msg: dict[str, Any]) -> None:
        if not show_traces:
            return
        if msg.get("type") == "admin_trace":
            tr = msg.get("trace", {})
            kind = tr.get("kind")
            if kind == "AI_REASONING":
                print(f"  < > [AI] state={tr.get('ui_state')} mode={tr.get('care_mode')} arm={tr.get('arm_gesture')}", flush=True)
                if tr.get("search_context"):
                    print(f"  < > [SURF] {str(tr['search_context'])[:160]}...", flush=True)
                if tr.get("reasoning_text"):
                    print(f"  < > [THINK] {str(tr['reasoning_text'])[:160]}...", flush=True)
            elif kind == "TTS_AND_LIPSYNC":
                print(
                    f"  < > [TTS] voice={tr.get('voice')} dur={tr.get('duration_seconds')}s "
                    f"frames={tr.get('lipsync_frames_count')} peak={tr.get('peak_amplitude')}",
                    flush=True,
                )

    orch = HugoOrchestrator(cfg, broadcaster=on_tablet_msg, admin_broadcaster=on_admin_msg)
    await orch.start()

    print("============================================================")
    print("  HUGO CENTRAL BRAIN — TERMINAL AI CHATBOT")
    print(f"  AI: {cfg.ai_base_url} ({cfg.ai_model})")
    print(f"  TTS: {cfg.tts_backend} ({cfg.tts_prompt_audio}) | DB: {cfg.db_path}")
    print("  Commands: /prox | /ow | /hot | /exit | /quit")
    print("============================================================")
    if cfg.tts_backend != "mock":
        print("[i] Preloading Chatterbox-Turbo (350M) male voice in background...")

    try:
        while True:
            user_text = await asyncio.to_thread(input, "\nYou > ")
            text = user_text.strip()
            if not text:
                continue
            if text.lower() in ("/quit", "quit"):
                break

            done_event.clear()
            if text.lower() == "/prox":
                ev = normalize_event(EventType.PROXIMITY_DETECTED, source="cli", payload={"distance_cm": 55.0})
            elif text.lower() == "/ow":
                ev = normalize_event(EventType.AUDIO_DISTRESS, source="cli", payload={"transcript": "Ow!"})
            elif text.lower() == "/hot":
                ev = normalize_event(EventType.SCHEDULED_TICK, source="cli", payload={"readings": {"temp_c": 36.5, "humidity_pct": 52.0}})
            elif text.lower() == "/exit":
                ev = normalize_event(EventType.TABLET_INPUT, source="cli", payload={"confirm_exit_gate": True, "text": "I am satisfied with my care"})
            else:
                ev = normalize_event(EventType.USER_SPEECH, source="cli", payload={"text": text})

            await orch.bus.publish(ev)
            try:
                await asyncio.wait_for(done_event.wait(), timeout=120.0)
            except asyncio.TimeoutError:
                print("[!] Timed out waiting for response.")
    finally:
        await orch.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Hugo Terminal AI Chatbot")
    parser.add_argument("--mock-tts", action="store_true", help="Use fast mock WAV instead of Chatterbox-Turbo")
    parser.add_argument("--no-traces", action="store_true", help="Hide < > internal AI/TTS traces")
    args = parser.parse_args()
    asyncio.run(run_terminal_brain(mock_tts=args.mock_tts, show_traces=not args.no_traces))


if __name__ == "__main__":
    main()
