# VoiceType

**Local push-to-talk dictation for Windows.** Hold a key, speak, release — the text lands in your clipboard (or is pasted straight into the active window).
Speech recognition runs **entirely offline** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). An optional LLM pass fixes typical Whisper mis-hearings.

I built it for myself because I dictate most of my prompts and messages, and use it every day.
It is tuned for German but works with any language Whisper supports.

> Status: personal tool, used daily on Windows 11. Not packaged as an installer.

## Features

- **Push-to-talk** on a configurable global hotkey (`pynput`), works in any application
- **Offline transcription** with faster-whisper (CTranslate2, `int8` on CPU, voice-activity filter)
- **Floating overlay** (Tkinter): animated waveform while recording, result popup with one-click copy
- **Auto-paste** into the focused window (optional)
- **Voice commands** — say *"neuer absatz"* and VoiceType presses Enter; mappings are configurable
- **Optional AI correction** via any OpenRouter model: fixes words Whisper confused because they *sound* alike, with a guard that falls back to the raw text if the model starts adding content
- **Session log**: every dictation is appended to a dated text file in `sessions/`
- **Single instance** lock, background mode without console window

## How it works

```mermaid
flowchart LR
    K[Global hotkey<br/>pynput listener] -- press / release --> R[Recorder thread<br/>sounddevice, 16 kHz]
    R -- audio buffer --> Q1[(transcriber queue)]
    Q1 --> T[Transcriber thread<br/>faster-whisper]
    T --> C{Voice command?}
    C -- yes --> A[Key action<br/>pyautogui]
    C -- no --> L[Optional LLM correction<br/>OpenRouter]
    L --> CB[Clipboard / auto-paste<br/>+ session log]
    R -. state .-> Q2[(overlay queue)]
    T -. state .-> Q2
    Q2 --> O[Overlay thread<br/>Tkinter]
```

Three worker threads talk only through queues, so the hotkey listener never blocks on audio or model inference.
A `recording_lock` event prevents a new recording from starting while the previous one is still being transcribed.

| File | Responsibility |
|---|---|
| `main.py` | config, first-run setup, hotkey resolution, thread wiring |
| `recorder.py` | microphone capture while the key is held |
| `transcriber.py` | Whisper inference, voice commands, AI correction, clipboard, session log |
| `overlay.py` | waveform animation and result popup |
| `commands.py` | maps spoken phrases to key presses |

## Setup

Requirements: Windows 10/11, Python 3.10+, a microphone.

```powershell
pip install -r requirements.txt
copy config.example.json config.json   # or let the first-run setup create it
python main.py
```

The Whisper model is downloaded on first start (`base` ≈ 150 MB, `small` ≈ 470 MB).
Run `start_silent.vbs` (or `pythonw main.py`) to start without a console window.

## Configuration (`config.json`)

| Key | Meaning | Example |
|---|---|---|
| `hotkey` | push-to-talk key (pynput name) | `"f9"`, `"alt_r"` |
| `model` | Whisper model size | `"tiny"`, `"base"`, `"small"`, `"medium"` |
| `language` | transcription language | `"de"`, `"en"` |
| `auto_paste` | paste with Ctrl+V after transcription | `true` |
| `ai_correction` | enable the LLM correction pass | `false` |
| `openrouter_key` | OpenRouter API key (or set `OPENROUTER_API_KEY`) | |
| `openrouter_model` | model used for correction | `"google/gemini-2.5-flash-lite"` |
| `voice_commands` | spoken phrase → key / shortcut | `{"rückgängig": "ctrl+z"}` |

`config.json` and `sessions/` are git-ignored — your key and your dictations stay local.
With `ai_correction` off, nothing leaves your machine.

## Known limitations

- The hotkey is not seen by windows running as administrator unless VoiceType runs elevated too.
- Auto-paste may not work in games or remote-desktop sessions.
- CPU inference only; `small` takes roughly 1–3 s per sentence on a typical laptop.

## License

MIT — see [LICENSE](LICENSE).
