from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Utterance:
    text: str
    start_ms: int
    end_ms: int


@dataclass
class STTResult:
    text: str
    utterances: list[Utterance] = field(default_factory=list)
    raw: dict | None = None


class STTBackend(ABC):
    @abstractmethod
    def transcribe_url(self, audio_url: str, audio_format: str = "mp3") -> STTResult:
        ...

    @abstractmethod
    def transcribe_bytes(self, audio_bytes: bytes, audio_format: str) -> STTResult:
        ...