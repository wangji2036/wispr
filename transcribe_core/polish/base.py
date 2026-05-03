from abc import ABC, abstractmethod
from enum import Enum


class PolishStyle(str, Enum):
    DICTATION = "dictation"
    MEETING = "meeting"


class PolishBackend(ABC):
    @abstractmethod
    def polish(self, raw_text: str, style: PolishStyle = PolishStyle.DICTATION) -> str:
        """Clean up filler words, fix punctuation, normalize homophones."""
        ...