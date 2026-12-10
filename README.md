# Hugo Companion System

A modular personal care companion built around:
- **Laptop Central Server** (Python async event bus, SQLite profile store, FastAPI + WebSocket server)
- **Stomach-Mounted Tablet** (wireless camera, microphone, speaker, breathing blue orb UI, results/training cards, lollipop comfort mode, and pain/satisfaction ratings)
- **Arduino Head & Sensor Node** (mini LED PCBs for expressive eyes and lip-synced mouth, ultrasonic HC-SR04/IR proximity sensor, optional DHT11/DHT22 + pulse sensor)
- **AI Reasoning & Web Surfing** via Hack Club AI (`https://ai.hackclub.com/proxy/v1`)
- **Expressive Speech** via Chatterbox-Turbo (350M) with paralinguistic tags (`[chuckle]`, `[sigh]`, `[laugh]`, etc.)

## Architecture Highlights
- **No Raspberry Pi, no dedicated belly HDMI monitor, no non-contact IR temperature sensor, and no physical hug hardware.**
- Comfort and post-check-in care center on warm reassurance, guided check-ins, live web lookups (`SURFING`), screen ratings, and **Lollipop Comfort Mode** (`offer_lollipop: true`).
- Strict **Session Close Gate**: active care sessions remain open until the user says or confirms `"I am satisfied with my care"`.

## Repository Layout
```
hugo/
  config.py          # Environment & runtime settings
  events/            # Normalized events & async priority event bus
  db/                # SQLite profile, baseline, and session store
  identity/          # Person recognition & onboarding ("Hello. I am Hugo. Who are you?")
  sensors/           # Scheduled sensor polling, baseline checks, audio distress
  state/             # Deterministic care state machine & priority router
  ai/                # Hack Club AI client, JSON parser & web surfing detector
  tts/               # Chatterbox-Turbo (350M) TTS & lip-sync envelope generator
  serial_bridge/     # Non-blocking USB serial bridge for Arduino
  server/            # FastAPI + WebSocket server & central orchestrator
tablet/              # Stomach tablet web UI (dark mode, breathing blue orb, ratings)
arduino/             # Arduino firmware for LED eyes, lip-synced mouth & sensors
tests/               # Unit tests (stdlib unittest)
docs/                # Wiring, deployment & quickstart documentation
```

## Quick Start (Target Laptop)
1. Create a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set your `HACKCLUB_AI_API_KEY` (if required) and serial port.
3. Flash `arduino/hugo_head/hugo_head.ino` to your Arduino.
4. Start the laptop server:
   ```bash
   uvicorn hugo.server.app:app --host 0.0.0.0 --port 8000
   ```
5. Open `http://<laptop-ip>:8000` in the stomach tablet's browser.

## This machine (already wired)

The Chatterbox-Turbo weights and the male reference clip from the standalone TTS
project are detected automatically:

- `HUGO_TTS_MODEL_PATH` -> `../models/chatterbox-turbo` (local, no download)
- `HUGO_TTS_PROMPT_AUDIO` -> `../voices/male.wav` (male voice prompt)

Start it with:

```powershell
.\run_server.ps1
```

Preview the voice without the server:

```powershell
..\.venv-chatterbox\Scripts\python.exe scripts\tts_preview.py
```

Full local notes: [`docs/LOCAL_WINDOWS_SETUP.md`](docs/LOCAL_WINDOWS_SETUP.md).
