import base64
import time
import uuid

# httpx (not requests/urllib3): openspeech.bytedance.com closes the TLS handshake
# against urllib3 default cipher list. httpx works.
import httpx

from transcribe_core.config import DoubaoConfig
from transcribe_core.stt.base import STTBackend, STTResult, Utterance

SUBMIT_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/submit"
QUERY_URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/query"

STATUS_SUCCESS = "20000000"
STATUS_PROCESSING = "20000001"
STATUS_QUEUED = "20000002"
STATUS_SILENT = "20000003"


class DoubaoSTT(STTBackend):
    def __init__(self, config: DoubaoConfig, *, poll_interval_s: float = 0.3,
                 timeout_s: float = 600.0):
        # poll_interval_s defaults to 0.3 because dictation audio is typically
        # short (<10s) and the server returns results within 1-2s — fast polling
        # cuts perceived latency by ~1s on average.
        self._config = config
        self._poll_interval_s = poll_interval_s
        self._timeout_s = timeout_s

    def _headers(self, request_id: str, sequence: str = "-1") -> dict[str, str]:
        return {
            "X-Api-Key": self._config.app_key,
            "X-Api-Resource-Id": self._config.resource_id,
            "X-Api-Request-Id": request_id,
            "X-Api-Sequence": sequence,
            "Content-Type": "application/json",
        }

    def transcribe_url(self, audio_url: str, audio_format: str = "mp3") -> STTResult:
        return self._submit_and_poll({"format": audio_format, "url": audio_url})

    def transcribe_bytes(self, audio_bytes: bytes, audio_format: str) -> STTResult:
        # audio.data (base64) is undocumented but supported - verified by experiment.
        # Skips any external object-storage step for local files.
        b64 = base64.b64encode(audio_bytes).decode("ascii")
        return self._submit_and_poll({"format": audio_format, "data": b64})

    def _submit_and_poll(self, audio_field: dict) -> STTResult:
        request_id = str(uuid.uuid4())
        body = {
            "user": {"uid": "transcribe-core"},
            "audio": audio_field,
            "request": {"model_name": "bigmodel", "enable_itn": True},
        }
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(SUBMIT_URL, headers=self._headers(request_id), json=body)
            status = resp.headers.get("X-Api-Status-Code", "")
            if status != STATUS_SUCCESS:
                message = resp.headers.get("X-Api-Message", "")
                raise RuntimeError(
                    f"Doubao submit failed: status={status} message={message} body={resp.text}")
            return self._poll_until_done(client, request_id)

    def _poll_until_done(self, client: httpx.Client, request_id: str) -> STTResult:
        deadline = time.monotonic() + self._timeout_s
        while True:
            resp = client.post(QUERY_URL, headers=self._headers(request_id), json={})
            status = resp.headers.get("X-Api-Status-Code", "")
            if status == STATUS_SUCCESS:
                return self._parse_result(resp.json())
            if status == STATUS_SILENT:
                payload = resp.json() if resp.text else {}
                return self._parse_result(payload)
            if status in (STATUS_PROCESSING, STATUS_QUEUED):
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Doubao transcription timed out after {self._timeout_s}s")
                time.sleep(self._poll_interval_s)
                continue
            message = resp.headers.get("X-Api-Message", "")
            raise RuntimeError(
                f"Doubao query failed: status={status} message={message} body={resp.text}")

    @staticmethod
    def _parse_result(payload: dict) -> STTResult:
        result = payload.get("result", {}) or {}
        text = result.get("text", "")
        utterances = [
            Utterance(text=u.get("text", ""),
                      start_ms=int(u.get("start_time", 0)),
                      end_ms=int(u.get("end_time", 0)))
            for u in result.get("utterances", []) or []
        ]
        return STTResult(text=text, utterances=utterances, raw=payload)