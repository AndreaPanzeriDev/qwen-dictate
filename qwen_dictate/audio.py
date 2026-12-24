from __future__ import annotations

import threading
import time
from typing import Callable

import numpy as np
import sounddevice as sd

from .config import SAMPLE_RATE


CLOSE_TIMEOUT = 2.0


class Recorder:
    """Thread-safe microphone recorder capturing float32 mono audio at 16 kHz."""

    def __init__(self) -> None:
        self._stream: sd.InputStream | None = None
        self._chunks: list[np.ndarray] = []
        self._started_at = 0.0
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self.stuck = False  # the audio system never came back from closing the microphone

    @property
    def is_recording(self) -> bool:
        return self._stream is not None

    def start(
        self,
        device: int | str | None = None,
        max_seconds: int = 300,
        on_max_reached: Callable[[], None] | None = None,
    ) -> None:
        with self._lock:
            if self._stream is not None:
                raise RuntimeError("Recording is already in progress")
            self._chunks = []

            def callback(indata, frames, time_info, status):  # noqa: ANN001
                # Keep the real-time audio callback non-blocking.
                self._chunks.append(indata[:, 0].copy())

            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                device=device,
                blocksize=1024,
                callback=callback,
            )
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            self._stream = stream
            self._started_at = time.monotonic()

            if max_seconds and max_seconds > 0 and on_max_reached is not None:
                self._timer = threading.Timer(max_seconds, on_max_reached)
                self._timer.daemon = True
                self._timer.start()

    def _close_stream_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._stream is not None:
            stream, self._stream = self._stream, None

            def close() -> None:
                try:
                    stream.stop()
                finally:
                    stream.close()

            # On macOS PortAudio can deadlock with CoreAudio here and never return. What was
            # recorded is already in self._chunks, so give up on the stream and carry on.
            closer = threading.Thread(target=close, daemon=True)
            closer.start()
            closer.join(CLOSE_TIMEOUT)
            self.stuck = closer.is_alive()

    def stop(self) -> tuple[np.ndarray, float]:
        with self._lock:
            if self._stream is None:
                raise RuntimeError("No active recording to stop")
            duration = time.monotonic() - self._started_at
            self._close_stream_locked()
            chunks = self._chunks
            self._chunks = []
        audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
        audio = np.clip(audio, -1.0, 1.0).astype(np.float32)
        return audio, duration

    def cancel(self) -> None:
        with self._lock:
            self._close_stream_locked()
            self._chunks = []


def list_input_devices() -> list[dict]:
    devices = []
    for idx, info in enumerate(sd.query_devices()):
        if info.get("max_input_channels", 0) > 0:
            devices.append(
                {
                    "index": idx,
                    "name": info["name"],
                    "max_input_channels": info["max_input_channels"],
                    "default_samplerate": info["default_samplerate"],
                }
            )
    return devices
