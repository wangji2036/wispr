"""Doubao Streaming ASR via WebSocket.

Two modes:
  - batch: transcribe_bytes(audio_bytes) - full audio in, result out (sync)
  - live:  LiveASRSession - push chunks while recording, finish() on release

Wire format:
  byte 0: (version=1)<<4 | header_size=1   (=> 4-byte header)
  byte 1: msg_type<<4 | flag
  byte 2: serialization<<4 | compression
  byte 3: reserved (0x00)
  [int32 BE sequence when flag is PositiveSeq or NegativeSeq]
  uint32 BE payload_size
  payload bytes (gzip-compressed when compression=Gzip)

Flag bit 1 (=2) = "last package"; bit 0 (=1) = "has sequence number".
"""
from __future__ import annotations

import asyncio
import gzip
import io
import json
import struct
import threading
import uuid
import wave

import websockets
from websockets.exceptions import WebSocketException

from transcribe_core.config import DoubaoConfig
from transcribe_core.stt.base import STTBackend, STTResult, Utterance

ASR_URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel"
RESOURCE_ID = "volc.bigasr.sauc.duration"

MSG_FULL_CLIENT_REQUEST = 0b0001
MSG_AUDIO_ONLY_CLIENT = 0b0010
MSG_FULL_SERVER_RESPONSE = 0b1001
MSG_ERROR = 0b1111

FLAG_NO_SEQ = 0b0000
FLAG_POS_SEQ = 0b0001
FLAG_LAST_NO_SEQ = 0b0010
FLAG_NEG_SEQ = 0b0011

SER_JSON = 0b0001
COMP_GZIP = 0b0001


def _build_frame(msg_type: int, flag: int, *, sequence: int = 0,
                 payload: bytes = b"") -> bytes:
    out = bytearray()
    out.append((1 << 4) | 1)
    out.append((msg_type << 4) | flag)
    out.append((SER_JSON << 4) | COMP_GZIP)
    out.append(0x00)
    if flag in (FLAG_POS_SEQ, FLAG_NEG_SEQ):
        out += struct.pack(">i", sequence)
    out += struct.pack(">I", len(payload))
    out += payload
    return bytes(out)


def _parse_frame(data: bytes) -> dict:
    if len(data) < 4:
        raise ValueError(f"frame too short: {len(data)} bytes")
    msg_type = data[1] >> 4
    flag = data[1] & 0x0F
    comp = data[2] & 0x0F
    header_size = (data[0] & 0x0F) * 4
    pos = header_size
    sequence = 0
    error_code = 0
    if msg_type == MSG_ERROR:
        error_code = struct.unpack(">I", data[pos:pos+4])[0]
        pos += 4
    elif flag in (FLAG_POS_SEQ, FLAG_NEG_SEQ):
        sequence = struct.unpack(">i", data[pos:pos+4])[0]
        pos += 4
    payload_size = struct.unpack(">I", data[pos:pos+4])[0]
    pos += 4
    payload = data[pos:pos+payload_size]
    if comp == COMP_GZIP and payload:
        payload = gzip.decompress(payload)
    return {"type": msg_type, "flag": flag, "sequence": sequence,
            "error_code": error_code, "payload": payload}


def _wav_to_pcm16_16k_mono(wav_bytes: bytes, expected_rate: int = 16000) -> bytes:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError("Streaming ASR requires mono 16-bit WAV input")
        if w.getframerate() != expected_rate:
            raise ValueError(
                f"Streaming ASR expects {expected_rate}Hz audio, got {w.getframerate()}")
        return w.readframes(w.getnframes())


def _build_init_payload(sample_rate: int) -> dict:
    return {
        "user": {"uid": "transcribe-core"},
        "audio": {
            "format": "pcm", "codec": "raw",
            "rate": sample_rate, "bits": 16, "channel": 1,
        },
        "request": {
            "model_name": "bigmodel",
            "enable_itn": True, "enable_punc": True, "enable_ddc": True,
            "show_utterances": True, "enable_nonstream": False,
        },
    }


def _build_headers(app_key: str) -> dict[str, str]:
    # Send all common header forms; server picks what it understands.
    return {
        "X-Api-Key": app_key,
        "X-Api-App-Key": app_key,
        "X-Api-App-Id": app_key,
        "X-Api-Access-Key": app_key,
        "X-Api-Resource-Id": RESOURCE_ID,
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Connect-Id": str(uuid.uuid4()),
    }


def _result_from_payload(payload: dict, prev_text: str, prev_utts: list) -> tuple[str, list, dict]:
    result = payload.get("result") or {}
    if not isinstance(result, dict):
        return prev_text, prev_utts, payload
    text = result.get("text") or prev_text
    utts = result.get("utterances") or prev_utts
    return text, utts, payload


class DoubaoStreamingSTT(STTBackend):
    """Batch-mode streaming ASR: send full audio, get result."""

    def __init__(self, config: DoubaoConfig, *, sample_rate: int = 16000,
                 segment_duration_ms: int = 200, timeout_s: float = 30.0):
        self._config = config
        self._sample_rate = sample_rate
        self._segment_bytes = sample_rate * 2 * segment_duration_ms // 1000
        self._timeout_s = timeout_s

    def transcribe_url(self, audio_url: str, audio_format: str = "mp3") -> STTResult:
        raise NotImplementedError(
            "Streaming STT does not support URL input. Use DoubaoSTT for URLs.")

    def transcribe_bytes(self, audio_bytes: bytes, audio_format: str) -> STTResult:
        fmt = audio_format.lower()
        if fmt == "wav":
            pcm = _wav_to_pcm16_16k_mono(audio_bytes, self._sample_rate)
        elif fmt in ("pcm", "raw"):
            pcm = audio_bytes
        else:
            raise ValueError(
                f"Streaming ASR requires wav or pcm input, got {audio_format!r}")
        return asyncio.run(self._stream(pcm))

    async def _stream(self, pcm: bytes) -> STTResult:
        try:
            ws = await asyncio.wait_for(
                websockets.connect(
                    ASR_URL, additional_headers=_build_headers(self._config.app_key),
                    max_size=16 * 1024 * 1024, open_timeout=self._timeout_s,
                    ping_interval=20, ping_timeout=20, proxy=None,
                ),
                timeout=self._timeout_s,
            )
        except (asyncio.TimeoutError, WebSocketException, OSError) as e:
            raise RuntimeError(f"Streaming ASR connect failed: {type(e).__name__}: {e}") from e

        try:
            init_bytes = gzip.compress(
                json.dumps(_build_init_payload(self._sample_rate),
                           ensure_ascii=False).encode("utf-8"))
            await ws.send(_build_frame(MSG_FULL_CLIENT_REQUEST, FLAG_POS_SEQ,
                                       sequence=1, payload=init_bytes))

            chunks = [pcm[i:i+self._segment_bytes]
                      for i in range(0, len(pcm), self._segment_bytes)]
            if not chunks:
                chunks = [b""]
            seq = 1
            for i, chunk in enumerate(chunks):
                seq += 1
                is_last = i == len(chunks) - 1
                flag = FLAG_NEG_SEQ if is_last else FLAG_POS_SEQ
                sequence = -seq if is_last else seq
                await ws.send(_build_frame(MSG_AUDIO_ONLY_CLIENT, flag,
                                           sequence=sequence,
                                           payload=gzip.compress(chunk)))

            final_text, utts, raw = "", [], None
            while True:
                data = await asyncio.wait_for(ws.recv(), timeout=self._timeout_s)
                if isinstance(data, str):
                    continue
                msg = _parse_frame(data)
                if msg["type"] == MSG_ERROR:
                    body = msg["payload"].decode("utf-8", errors="replace") if msg["payload"] else ""
                    raise RuntimeError(
                        f"Streaming ASR error code={msg['error_code']} body={body[:300]}")
                if msg["payload"]:
                    try:
                        payload = json.loads(msg["payload"].decode("utf-8"))
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        continue
                    final_text, utts, raw = _result_from_payload(payload, final_text, utts)
                    is_final = bool((payload.get("result") or {}).get("is_final"))
                    if is_final or (msg["flag"] & 0b0010):
                        break
                elif msg["flag"] & 0b0010:
                    break
        finally:
            try:
                await ws.close()
            except Exception:
                pass

        return STTResult(
            text=final_text,
            utterances=[Utterance(text=u.get("text",""),
                                  start_ms=int(u.get("start_time",0)),
                                  end_ms=int(u.get("end_time",0)))
                       for u in (utts or [])],
            raw=raw,
        )


# ---------------------------------------------------------------------------
# Live session: push chunks as you record, finish() on release.
# ---------------------------------------------------------------------------
class LiveASRSession:
    """A single push-to-talk streaming session.

    Lifecycle:
      session = LiveASRSession(config, loop)
      session.open()                # starts WS handshake in background
      session.push(pcm_chunk_bytes) # call from any thread, repeatedly
      result = session.finish()     # blocks until final result arrives
    """

    def __init__(self, config: DoubaoConfig, loop: asyncio.AbstractEventLoop, *,
                 sample_rate: int = 16000, timeout_s: float = 30.0):
        self._config = config
        self._loop = loop
        self._sample_rate = sample_rate
        self._timeout_s = timeout_s
        # Created inside the loop in _async_run() so they belong to that loop
        self._send_queue: asyncio.Queue | None = None
        self._queue_ready = threading.Event()
        self._final_result: STTResult | None = None
        self._error: BaseException | None = None
        self._done = threading.Event()
        self._connect_done = threading.Event()  # set when WS handshake completes (success OR fail)

    def open(self) -> None:
        """Start async session in the loop. Returns immediately."""
        asyncio.run_coroutine_threadsafe(self._async_run(), self._loop)

    def push(self, chunk_bytes: bytes) -> None:
        """Enqueue a PCM chunk. Thread-safe (callable from PortAudio callback)."""
        if not chunk_bytes:
            return
        # Wait briefly for queue to be created in the loop (tiny race after open()).
        if not self._queue_ready.is_set():
            if not self._queue_ready.wait(timeout=2.0):
                return  # session never started; drop
        asyncio.run_coroutine_threadsafe(self._send_queue.put(chunk_bytes), self._loop)

    def finish(self) -> STTResult:
        """Signal end-of-audio and block until final result is ready."""
        if self._queue_ready.is_set():
            asyncio.run_coroutine_threadsafe(self._send_queue.put(None), self._loop)
        if not self._done.wait(timeout=self._timeout_s + 5):
            raise TimeoutError(f"Live ASR session did not finish in {self._timeout_s}s")
        if self._error:
            raise self._error
        return self._final_result or STTResult(text="", utterances=[], raw=None)

    async def _async_run(self) -> None:
        # Create the asyncio.Queue inside this loop so .put() is loop-bound.
        self._send_queue = asyncio.Queue()
        self._queue_ready.set()

        try:
            ws = await asyncio.wait_for(
                websockets.connect(
                    ASR_URL, additional_headers=_build_headers(self._config.app_key),
                    max_size=16 * 1024 * 1024, open_timeout=self._timeout_s,
                    ping_interval=20, ping_timeout=20, proxy=None,
                ),
                timeout=self._timeout_s,
            )
        except (asyncio.TimeoutError, WebSocketException, OSError) as e:
            self._error = RuntimeError(f"ASR connect failed: {type(e).__name__}: {e}")
            self._connect_done.set()
            self._done.set()
            return
        self._connect_done.set()

        try:
            init_bytes = gzip.compress(
                json.dumps(_build_init_payload(self._sample_rate),
                           ensure_ascii=False).encode("utf-8"))
            await ws.send(_build_frame(MSG_FULL_CLIENT_REQUEST, FLAG_POS_SEQ,
                                       sequence=1, payload=init_bytes))

            await asyncio.gather(self._sender(ws), self._receiver(ws))
        except BaseException as e:
            self._error = e
        finally:
            try:
                await ws.close()
            except Exception:
                pass
            self._done.set()

    async def _sender(self, ws) -> None:
        seq = 1
        while True:
            chunk = await self._send_queue.get()
            if chunk is None:
                seq += 1
                await ws.send(_build_frame(MSG_AUDIO_ONLY_CLIENT, FLAG_NEG_SEQ,
                                           sequence=-seq,
                                           payload=gzip.compress(b"")))
                return
            seq += 1
            await ws.send(_build_frame(MSG_AUDIO_ONLY_CLIENT, FLAG_POS_SEQ,
                                       sequence=seq,
                                       payload=gzip.compress(chunk)))

    async def _receiver(self, ws) -> None:
        final_text, utts, raw = "", [], None
        while True:
            data = await asyncio.wait_for(ws.recv(), timeout=self._timeout_s)
            if isinstance(data, str):
                continue
            msg = _parse_frame(data)
            if msg["type"] == MSG_ERROR:
                body = msg["payload"].decode("utf-8", errors="replace") if msg["payload"] else ""
                raise RuntimeError(
                    f"Streaming ASR error code={msg['error_code']} body={body[:300]}")
            if msg["payload"]:
                try:
                    payload = json.loads(msg["payload"].decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                final_text, utts, raw = _result_from_payload(payload, final_text, utts)
                is_final = bool((payload.get("result") or {}).get("is_final"))
                if is_final or (msg["flag"] & 0b0010):
                    break
            elif msg["flag"] & 0b0010:
                break
        self._final_result = STTResult(
            text=final_text,
            utterances=[Utterance(text=u.get("text",""),
                                  start_ms=int(u.get("start_time",0)),
                                  end_ms=int(u.get("end_time",0)))
                       for u in (utts or [])],
            raw=raw,
        )