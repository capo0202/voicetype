import json
import logging
import queue
import socket
import sys
import threading
from pathlib import Path

import pyautogui

_SINGLE_INSTANCE_PORT = 51823
_singleton_socket: socket.socket | None = None


def ensure_single_instance() -> None:
    import time, random
    global _singleton_socket
    # Kleiner zufälliger Delay verhindert Race-Condition beim gleichzeitigen Boot-Start
    time.sleep(random.uniform(0.1, 0.5))
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
    try:
        s.bind(("127.0.0.1", _SINGLE_INSTANCE_PORT))
    except OSError:
        s.close()
        sys.exit(0)
    _singleton_socket = s


CONFIG_PATH = Path(__file__).parent / "config.json"
LOG_PATH = Path(__file__).parent / "voicetype.log"

DEFAULT_CONFIG = {
    "hotkey": "f9",
    "model": "small",
    "language": "de",
    "auto_paste": False,
    "voice_commands": {
        "neuer absatz": "enter",
        "löschen": "ctrl+backspace",
        "fertig": "enter",
    },
}

overlay_queue: queue.Queue = queue.Queue()
transcriber_queue: queue.Queue = queue.Queue()
recording_event: threading.Event = threading.Event()
recording_lock: threading.Event = threading.Event()

_target_key = None
config: dict = {}


def setup_logging() -> None:
    logging.basicConfig(
        filename=str(LOG_PATH),
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        encoding="utf-8",
    )
    if sys.stdout is None:
        sys.stdout = open(str(LOG_PATH), "a", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(str(LOG_PATH), "a", encoding="utf-8")


def load_or_create_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)

    running_headless = Path(sys.executable).name.lower() == "pythonw.exe"
    if running_headless:
        cfg = dict(DEFAULT_CONFIG)
        _write_config(cfg)
        return cfg

    return first_run_setup()


def first_run_setup() -> dict:
    print("=" * 50)
    print("  VoiceType – Erster Start")
    print("=" * 50)
    print()
    print("Welche Taste soll als Push-to-Talk Taste dienen?")
    print("Beispiele: f9, f8, scroll_lock, pause, caps_lock")
    print("(Einfach Enter drücken für Standard: f9)")
    print()
    hotkey = input("Taste: ").strip().lower() or "f9"

    print()
    print("Whisper-Modellgröße (tiny/base/small/medium):")
    print("  tiny   = schnell, weniger genau (~75 MB)")
    print("  base   = gut (~150 MB)")
    print("  small  = sehr gut (Standard, ~470 MB)")
    print("  medium = beste Qualität, langsamer (~1.5 GB)")
    print("(Enter für Standard: small)")
    model = input("Modell: ").strip().lower() or "small"
    if model not in ("tiny", "base", "small", "medium", "large"):
        model = "small"

    cfg = dict(DEFAULT_CONFIG)
    cfg["hotkey"] = hotkey
    cfg["model"] = model
    _write_config(cfg)

    print()
    print(f"Konfiguration gespeichert. Taste: {hotkey.upper()}, Modell: {model}")
    print()
    return cfg


def _write_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# Modifier-Gruppen: eine konfigurierte Taste kann beide Seiten abdecken
_MODIFIER_GROUPS = {
    "ctrl":  ("ctrl_l", "ctrl_r"),
    "shift": ("shift_l", "shift_r"),
    "alt":   ("alt_l", "alt_r"),
    "cmd":   ("cmd_l", "cmd_r"),
}


def resolve_hotkey(hotkey_str: str):
    from pynput import keyboard
    hotkey_str = hotkey_str.strip().lower()
    # Modifier-Gruppe → Liste von Keys zurückgeben
    if hotkey_str in _MODIFIER_GROUPS:
        return [keyboard.Key[k] for k in _MODIFIER_GROUPS[hotkey_str]]
    try:
        return keyboard.Key[hotkey_str]
    except KeyError:
        pass
    if len(hotkey_str) == 1:
        return keyboard.KeyCode.from_char(hotkey_str)
    return keyboard.KeyCode.from_vk(0)


def _keys_match(key, target) -> bool:
    from pynput import keyboard
    # target kann eine Liste sein (z.B. [ctrl_l, ctrl_r])
    if isinstance(target, list):
        return any(_keys_match(key, t) for t in target)
    if isinstance(target, keyboard.Key):
        return key == target
    if isinstance(target, keyboard.KeyCode):
        if target.char is not None:
            try:
                return key.char == target.char
            except AttributeError:
                pass
        if target.vk is not None:
            try:
                return key.vk == target.vk
            except AttributeError:
                pass
    return False


def on_press(key) -> None:
    if recording_lock.is_set():
        return
    if not _keys_match(key, _target_key):
        return
    recording_lock.set()
    recording_event.set()
    overlay_queue.put({"state": "recording"})
    logging.getLogger(__name__).info("Key pressed — recording started")


def on_release(key) -> None:
    if not _keys_match(key, _target_key):
        return
    if not recording_event.is_set():
        return
    recording_event.clear()
    logging.getLogger(__name__).info("Key released — recording stopped")


def main() -> None:
    global _target_key, config

    ensure_single_instance()

    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("VoiceType starting")

    config = load_or_create_config()

    pyautogui.FAILSAFE = False

    _target_key = resolve_hotkey(config.get("hotkey", "f9"))
    logger.info("Hotkey configured: %s", config.get("hotkey"))

    print(f"Lade Whisper-Modell '{config['model']}'... (kann etwas dauern)")
    logger.info("Loading Whisper model: %s", config["model"])

    from faster_whisper import WhisperModel
    model = WhisperModel(config["model"], device="cpu", compute_type="int8")
    logger.info("Whisper model loaded")
    print(f"Modell geladen. Taste {config['hotkey'].upper()} halten zum Aufnehmen.")

    from commands import CommandHandler
    from overlay import overlay_thread_target
    from recorder import AudioRecorder
    from transcriber import Transcriber

    command_handler = CommandHandler(config.get("voice_commands", {}))

    transcriber_obj = Transcriber(
        model=model,
        transcriber_queue=transcriber_queue,
        overlay_queue=overlay_queue,
        config=config,
        command_handler=command_handler,
        recording_lock=recording_lock,
    )

    recorder_obj = AudioRecorder(
        recording_event=recording_event,
        transcriber_queue=transcriber_queue,
        overlay_queue=overlay_queue,
        recording_lock=recording_lock,
    )

    overlay_t = threading.Thread(
        target=overlay_thread_target, args=(overlay_queue,), daemon=True, name="Overlay"
    )
    recorder_t = threading.Thread(
        target=recorder_obj.run, daemon=True, name="Recorder"
    )
    transcriber_t = threading.Thread(
        target=transcriber_obj.run, daemon=True, name="Transcriber"
    )

    overlay_t.start()
    recorder_t.start()
    transcriber_t.start()

    logger.info("All threads started, listening for hotkey")

    from pynput import keyboard
    with keyboard.Listener(on_press=on_press, on_release=on_release) as listener:
        listener.join()


if __name__ == "__main__":
    main()
