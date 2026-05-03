"""Smoke test: send 1 second of silent PCM via streaming ASR.
Expected: connect succeeds, server responds (likely with empty/silence result).
What we are validating: auth headers + binary protocol framing."""
import io
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from transcribe_core.config import load_doubao
from transcribe_core.stt.doubao_stream import DoubaoStreamingSTT


def make_silent_wav(seconds: float = 1.0, rate: int = 16000) -> bytes:
    nframes = int(seconds * rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * nframes)
    return buf.getvalue()


def main():
    cfg = load_doubao()
    print(f"[setup] resource_id={cfg.resource_id}  app_key prefix={cfg.app_key[:8]}")
    stt = DoubaoStreamingSTT(cfg)
    wav = make_silent_wav(1.0)
    print(f"[setup] sending {len(wav)} bytes silent WAV via streaming protocol")

    t0 = time.monotonic()
    try:
        result = stt.transcribe_bytes(wav, audio_format="wav")
        elapsed = time.monotonic() - t0
        print(f"[OK] elapsed {elapsed:.2f}s")
        print(f"[OK] text={result.text!r}")
        print(f"[OK] utterances={len(result.utterances)}")
        if result.raw:
            print(f"[OK] raw keys={list(result.raw.keys())}")
    except Exception as e:
        elapsed = time.monotonic() - t0
        print(f"[FAIL] elapsed {elapsed:.2f}s")
        print(f"[FAIL] {type(e).__name__}: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())