from dataclasses import dataclass
from pathlib import Path

from transcribe_core.polish.base import PolishBackend, PolishStyle
from transcribe_core.stt.base import STTBackend, STTResult


@dataclass
class TranscriptionResult:
    raw_text: str
    polished_text: str | None
    stt: STTResult


EXT_TO_FORMAT = {
    ".mp3": "mp3", ".wav": "wav", ".m4a": "m4a", ".mp4": "mp4",
    ".ogg": "ogg", ".flac": "flac", ".raw": "raw",
}


class Transcriber:
    def __init__(self, stt: STTBackend, polish: PolishBackend | None = None):
        self._stt = stt
        self._polish = polish

    def transcribe_url(self, audio_url: str, audio_format: str = "mp3",
                       polish_style: PolishStyle | None = None) -> TranscriptionResult:
        stt_result = self._stt.transcribe_url(audio_url, audio_format=audio_format)
        return self._maybe_polish(stt_result, polish_style)

    def transcribe_file(self, path: str | Path, audio_format: str | None = None,
                        polish_style: PolishStyle | None = None) -> TranscriptionResult:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(p)
        fmt = audio_format or EXT_TO_FORMAT.get(p.suffix.lower())
        if not fmt:
            raise ValueError(f"Unrecognized audio extension: {p.suffix}. Pass audio_format= explicitly.")
        audio_bytes = p.read_bytes()
        stt_result = self._stt.transcribe_bytes(audio_bytes, audio_format=fmt)
        return self._maybe_polish(stt_result, polish_style)

    def transcribe_bytes(self, audio_bytes: bytes, audio_format: str,
                         polish_style: PolishStyle | None = None) -> TranscriptionResult:
        stt_result = self._stt.transcribe_bytes(audio_bytes, audio_format=audio_format)
        return self._maybe_polish(stt_result, polish_style)

    def _maybe_polish(self, stt_result: STTResult,
                      polish_style: PolishStyle | None) -> TranscriptionResult:
        polished = None
        if polish_style is not None and self._polish is not None and stt_result.text:
            polished = self._polish.polish(stt_result.text, style=polish_style)
        return TranscriptionResult(raw_text=stt_result.text, polished_text=polished, stt=stt_result)