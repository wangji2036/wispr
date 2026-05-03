"""Microphone capture with two modes:
- batch: start() + stop() returning a complete WAV
- live:  start_with_callback(on_chunk) emits ~200ms PCM frames as they arrive.
"""
import io
import wave
from threading import Lock
from typing import Callable

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"
SAMPLE_WIDTH = 2  # bytes/sample for int16
LIVE_BLOCKSIZE_FRAMES = int(SAMPLE_RATE * 0.2)  # 200 ms per chunk


class AudioRecorder:
    def __init__(self, sample_rate: int = SAMPLE_RATE):
        self._sample_rate = sample_rate
        self._chunks: list[np.ndarray] = []
        self._stream: sd.InputStream | None = None
        self._lock = Lock()
        self._on_chunk: Callable[[bytes], None] | None = None

    # --- batch mode ---------------------------------------------------------
    def start(self) -> None:
        with self._lock:
            self._chunks = []
            self._on_chunk = None

            def callback(indata, frames, time_info, status):
                with self._lock:
                    self._chunks.append(indata.copy())

            self._stream = sd.InputStream(
                samplerate=self._sample_rate,
                channels=CHANNELS,
                dtype=DTYPE,
                callback=callback,
            )
            self._stream.start()

    def stop(self) -> bytes:
        with self._lock:
            stream = self._stream
            self._stream = None
        if stream is not None:
            stream.stop()
            stream.close()
        with self._lock:
            chunks = self._chunks
            self._chunks = []
        if not chunks:
            return b""
        audio = np.concatenate(chunks, axis=0)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(CHANNELS)
            w.setsampwidth(SAMPLE_WIDTH)
            w.setframerate(self._sample_rate)
            w.writeframes(audio.tobytes())
        return buf.getvalue()

    # --- live mode ----------------------------------------------------------
    def start_with_callback(self, on_chunk: Callable[[bytes], None]) -> None:
        """Emit raw PCM16 mono bytes via on_chunk every ~200 ms.
        on_chunk runs on the PortAudio thread - keep it fast (queue.put_nowait/etc)."""
        with self._lock:
            self._on_chunk = on_chunk

            def callback(indata, frames, time_info, status):
                cb = self._on_chunk
                if cb is None:
                    return
                # indata: numpy int16 shape (frames, 1) -> raw PCM16 LE bytes.
                cb(indata.tobytes())

            self._stream = sd.InputStream(
                samplerate=self._sample_rate,
                channels=CHANNELS,
                dtype=DTYPE,
                blocksize=LIVE_BLOCKSIZE_FRAMES,
                callback=callback,
            )
            self._stream.start()

    def stop_recording(self) -> None:
        """Stop live recording. No return value (chunks already streamed)."""
        with self._lock:
            stream = self._stream
            self._stream = None
            self._on_chunk = None
        if stream is not None:
            stream.stop()
            stream.close()