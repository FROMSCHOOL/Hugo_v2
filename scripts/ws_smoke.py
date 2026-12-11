r"""End-to-end smoke test: connect as a tablet, ask Hugo to speak, check the audio.

Run while the server is up:
    ..\.venv-chatterbox\Scripts\python.exe scripts\ws_smoke.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import sys
import wave
from pathlib import Path

import websockets
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.tts_preview import estimate_f0  # noqa: E402

import numpy as np  # noqa: E402

URL = "ws://127.0.0.1:8000/ws/tablet"


async def main() -> None:
    ws = None
    for attempt in range(60):
        try:
            ws = await websockets.connect(URL)
            break
        except OSError:
            await asyncio.sleep(1)
    if ws is None:
        raise SystemExit(f"Could not connect to {URL}")

    try:
        hello = json.loads(await ws.recv())
        print("connected:", hello.get("type"), hello.get("ui_status"))

        text = sys.argv[1] if len(sys.argv) > 1 else "Hello Hugo"
        await ws.send(json.dumps({"type": "user_speech", "text": text}))
        print(f"sent user_speech({text!r}) -> waiting for speak payload...")

        speak = None
        async for raw in ws:
            msg = json.loads(raw)
            if msg.get("type") == "speak":
                speak = msg
                break
            print("event:", msg.get("type"), msg.get("ui_status"))

        if speak is None:
            raise SystemExit("No speak message received")

        wav_bytes = base64.b64decode(speak["audio_wav_b64"])
        out = Path("out") / "ws_smoke.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(wav_bytes)

        with wave.open(str(out), "rb") as wf:
            sr = wf.getframerate()
            pcm = wf.readframes(wf.getnframes())
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0

        print(
            json.dumps(
                {
                    "ui_status": speak.get("ui_status"),
                    "post_ui_status": speak.get("post_ui_status"),
                    "spoken_text": speak.get("spoken_text"),
                    "duration_seconds": round(float(speak.get("duration_seconds", 0)), 2),
                    "sample_rate": sr,
                    "approx_f0_hz": round(estimate_f0(samples, sr) or 0.0, 1),
                    "lipsync_frames": len(speak.get("lipsync_frames", [])),
                    "wav": str(out),
                },
                indent=2,
            )
        )
    finally:
        await ws.close()


if __name__ == "__main__":
    asyncio.run(main())
