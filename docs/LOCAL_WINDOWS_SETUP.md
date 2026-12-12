# Local Windows setup (this laptop)

The Hugo server is wired to the Chatterbox-Turbo weights and male reference clip
that already live in the parent project folder:

| What | Path |
|---|---|
| TTS weights (local) | `..\models\chatterbox-turbo` |
| Male reference voice | `..\voices\male.wav` |
| Shared Python env | `..\.venv-chatterbox` (torch 2.6 + cu124, chatterbox-tts 0.1.7) |

The engine auto-detects both paths, so the defaults work even without a `.env`.
`.env` (generated here) additionally sets `HUGO_MOCK_SERIAL=true` because no
Arduino is attached yet.

> Stop the standalone Gradio app (`run_app.py` / `chatterbox_app.py`) before running
> the server. It holds the same ~2.5 GB of VRAM plus ~5 GB of RAM, and the 4 GB
> GTX 1650 cannot host both processes; model loading then fails with a paging-file
> error.

## Preview the voice

```powershell
cd "D:\Default Project\Hugo_v2"
..\.venv-chatterbox\Scripts\python.exe scripts\tts_preview.py
```

It writes `out\tts_preview.wav` and prints the sample rate, duration, approximate
F0 and lip-sync frame count. First run loads the 350M model (~10-13 s); generation
is faster than real time on the GTX 1650. Pass `--mock` for a quick tone test.

## Run the companion server

```powershell
cd "D:\Default Project\Hugo_v2"
..\.venv-chatterbox\Scripts\python.exe -m uvicorn hugo.server.app:app --host 127.0.0.1 --port 8000
```

Then open <http://127.0.0.1:8000> for the tablet UI, or
<http://127.0.0.1:8000/health> for a status check.

Without a Hack Club AI key the reasoning step uses the built-in supportive
fallback, so the full text -> voice path still runs.

## Configuration knobs

| Env var | Meaning |
|---|---|
| `HUGO_TTS_MODEL_PATH` | local weights dir (empty = auto-detect) |
| `HUGO_TTS_PROMPT_AUDIO` | reference clip (empty = auto-detect `voices/male.wav`) |
| `HUGO_TTS_DEVICE` | `cuda` or `cpu` |
| `HUGO_TTS_TEMPERATURE` / `_TOP_P` / `_REPETITION_PENALTY` | sampling |
| `HUGO_MOCK_SERIAL` | `true` until the Arduino is connected |

Swap the voice by pointing `HUGO_TTS_PROMPT_AUDIO` at any clean ~10 s clip
(use the parent project's `prep_reference.py` to prepare one).

