import logging
import queue
import threading

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "float32"
CHUNK_SIZE = 1024

logger = logging.getLogger(__name__)


class AudioRecorder:
    def __init__(
        self,
        recording_event: threading.Event,
        transcriber_queue: queue.Queue,
        overlay_queue: queue.Queue,
        recording_lock: threading.Event,
    ) -> None:
        self._recording_event = recording_event
        self._transcriber_queue = transcriber_queue
        self._overlay_queue = overlay_queue
        self._recording_lock = recording_lock

    def record_loop(self) -> None:
        while True:
            # Warte bis Taste gedrückt wird
            self._recording_event.wait()
            chunks: list[np.ndarray] = []
            logger.info("Recording started")

            try:
                with sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype=DTYPE,
                    blocksize=CHUNK_SIZE,
                ) as stream:
                    while self._recording_event.is_set():
                        data, overflowed = stream.read(CHUNK_SIZE)
                        if overflowed:
                            logger.warning("Audio overflow")
                        chunks.append(data.copy())
            except Exception:
                logger.exception("Error during audio capture")

            duration = len(chunks) * CHUNK_SIZE / SAMPLE_RATE
            logger.info("Recording stopped: %d chunks, %.2fs", len(chunks), duration)

            if chunks:
                audio = np.concatenate(chunks, axis=0).flatten()
                self._transcriber_queue.put(audio)
                self._overlay_queue.put({"state": "processing"})
            else:
                logger.warning("No audio captured — check microphone")
                self._overlay_queue.put({"state": "done"})
                self._recording_lock.clear()  # lock freigeben da kein Transcriber aufgerufen wird

    def run(self) -> None:
        self.record_loop()
