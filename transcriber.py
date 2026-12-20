import logging
import queue
import threading
import urllib.request
import urllib.error
import json
import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pyperclip
import pyautogui

from commands import CommandHandler

logger = logging.getLogger(__name__)

SESSIONS_DIR = Path(__file__).parent / "sessions"


class Transcriber:
    def __init__(
        self,
        model,
        transcriber_queue: queue.Queue,
        overlay_queue: queue.Queue,
        config: dict,
        command_handler: CommandHandler,
        recording_lock: threading.Event,
    ) -> None:
        self.model = model
        self.transcriber_queue = transcriber_queue
        self.overlay_queue = overlay_queue
        self.config = config
        self.command_handler = command_handler
        self.recording_lock = recording_lock

        # Session-Datei einmalig beim Start festlegen
        SESSIONS_DIR.mkdir(exist_ok=True)
        session_name = datetime.now().strftime("voicetype_%Y-%m-%d.txt")
        self._session_file = SESSIONS_DIR / session_name
        logger.info("Session file: %s", self._session_file)

    def _save_to_session(self, text: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        try:
            with open(self._session_file, "a", encoding="utf-8") as f:
                f.write(f"{timestamp}\n{text}\n\n")
        except Exception:
            logger.exception("Failed to write session file")

    def _ai_correct(self, text: str) -> str:
        key = self.config.get("openrouter_key") or os.environ.get("OPENROUTER_API_KEY", "")
        model = self.config.get("openrouter_model", "google/gemini-2.5-flash-lite")
        if not key:
            return text
        prompt = (
            "Du korrigierst deutsche Spracherkennungstexte (Whisper). Whisper verwechselt manchmal Wörter, "
            "die akustisch ähnlich klingen, wodurch Sätze grammatikalisch falsch oder unsinnig werden.\n\n"
            "Lies den Satz und prüfe: ergibt er grammatikalisch und inhaltlich Sinn? Falls NEIN, suche das "
            "Wort, das am wahrscheinlichsten falsch erkannt wurde, und ersetze es.\n\n"
            "WICHTIGSTE REGEL beim Ersetzen:\n"
            "Wähle das Wort, das klanglich am NÄCHSTEN am Originalwort ist UND in den Satz passt. "
            "Erfinde KEIN inhaltlich passendes Wort, das ganz anders klingt als das Original.\n"
            "Beispiel: 'Baum' darf NICHT zu 'Haus' werden (macht zwar evtl. Sinn, klingt aber anders).\n"
            "Beispiel: 'Hier ist er noch davon unser Kunden, der bis Freude fertigstehen muss' ergibt keinen "
            "Sinn → richtig wäre etwa 'Hier ist ein Auftrag von unserem Kunden, der bis Freitag fertig sein muss' "
            "(klanglich nahe Wörter: 'er noch davon'→'ein Auftrag von', 'Freude fertigstehen'→'Freitag fertig sein').\n\n"
            "Wenn der Satz bereits Sinn ergibt, auch wenn ein Wort ungewöhnlich ist, lass ihn unverändert.\n\n"
            "ENGLISCHE WÖRTER: Whisper eindeutscht manchmal englische Begriffe (z.B. IT-Fachbegriffe, "
            "Markennamen, Produktnamen) klanglich in deutsche Wörter. Wenn ein deutsches Wort im Satz "
            "keinen Sinn ergibt, aber klanglich einem bekannten englischen Begriff oder Markennamen ähnelt "
            "und dieser in den Kontext passt, ersetze es durch den korrekten englischen Begriff "
            "(z.B. 'Wischbär Flo' → 'Whisper Flow', 'Dscheit Pieti' → 'ChatGPT').\n\n"
            "Weitere Regeln:\n"
            "- Korrigiere Großschreibung und Satzzeichen\n"
            "- Füge KEINE neuen Wörter, Gedanken oder Sätze hinzu, die über die Korrektur hinausgehen\n"
            "- Gib NUR den korrigierten Text zurück, ohne Erklärungen\n\n"
            "Text: " + text
        )
        payload = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": min(500, len(text.split()) * 3),
            "temperature": 0.0,
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://voicetype.local",
                "X-Title": "VoiceType",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                result = json.loads(resp.read())
                corrected = result["choices"][0]["message"]["content"].strip()
                # Sicherheitsprüfung: wenn KI viel mehr Wörter erfunden hat → Original behalten
                original_words = len(text.split())
                corrected_words = len(corrected.split())
                if corrected_words > original_words * 1.3 + 3:
                    logger.warning("AI added too many words (%d vs %d), using original", corrected_words, original_words)
                    return text
                logger.info("AI corrected: %r", corrected)
                return corrected
        except Exception:
            logger.exception("AI correction failed, using raw text")
            return text

    def transcribe_audio(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio,
            language=self.config.get("language", "de"),
            beam_size=1,
            vad_filter=True,
        )
        text = " ".join(s.text for s in segments).strip()
        logger.info("Transcribed: %r", text)
        return text

    def process_result(self, text: str) -> None:
        if not text:
            logger.info("Empty transcription, skipping")
            return

        if self.command_handler.handle(text):
            return

        if self.config.get("ai_correction", False):
            text = self._ai_correct(text)

        pyperclip.copy(text)
        logger.info("Text copied to clipboard")
        self._save_to_session(text)

        if self.config.get("auto_paste", False):
            import time
            for key in ("alt", "ctrl", "shift"):
                pyautogui.keyUp(key)
            time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")

        # Fallback-Popup immer anzeigen (Text bleibt in Zwischenablage)
        self.overlay_queue.put({"state": "result", "text": text})

    def run(self) -> None:
        while True:
            audio = self.transcriber_queue.get()
            text = ""
            try:
                text = self.transcribe_audio(audio)
                self.process_result(text)
            except Exception:
                logger.exception("Transcription error")
            finally:
                # Nur done wenn process_result kein result-Signal geschickt hat
                if not text:
                    self.overlay_queue.put({"state": "done"})
                self.recording_lock.clear()
