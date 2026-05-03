"""User vocabulary loaded from vocab.txt.

Format:
    # comments start with hash
    Typeless                # plain term -> hotword (boost via polish prompt)
    NU17112
    掼蛋

    # corrections: ASR-mishearing -> what you really meant
    泰勒斯 -> Typeless
    灌篮 -> 掼蛋
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

VOCAB_FILENAME = "vocab.txt"

VOCAB_TEMPLATE = """\
# AJi Wispr 专属词库
# 每行一个词 = 让 ASR/polish 优先使用这个写法
# "错的 -> 对的" 形式 = 当 ASR 听成左边时,自动改成右边
# # 开头是注释,留空行 OK

# === 你常用的词(热词)===
Typeless
Doubao
DeepSeek

# === ASR 常见误识别修正 ===
泰勒斯 -> Typeless
灌篮 -> 掼蛋
"""


@dataclass(frozen=True)
class Vocabulary:
    hotwords: tuple[str, ...] = ()
    corrections: tuple[tuple[str, str], ...] = ()
    source_path: Path | None = None

    @property
    def is_empty(self) -> bool:
        return not self.hotwords and not self.corrections


def parse_vocab_lines(lines: Iterable[str]) -> tuple[list[str], list[tuple[str, str]]]:
    hotwords: list[str] = []
    corrections: list[tuple[str, str]] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "->" in line:
            left, _, right = line.partition("->")
            l, r = left.strip(), right.strip()
            if l and r:
                corrections.append((l, r))
                if r not in hotwords:
                    hotwords.append(r)
        else:
            if line not in hotwords:
                hotwords.append(line)
    return hotwords, corrections


def load_vocab(path: Path) -> Vocabulary:
    if not path.exists():
        return Vocabulary(source_path=path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return Vocabulary(source_path=path)
    hotwords, corrections = parse_vocab_lines(text.splitlines())
    return Vocabulary(hotwords=tuple(hotwords),
                      corrections=tuple(corrections),
                      source_path=path)


def apply_corrections(text: str, vocab: Vocabulary) -> str:
    """Replace each wrong->right pair. Longer keys first so overlaps don't bite."""
    if not text or not vocab.corrections:
        return text
    pairs = sorted(vocab.corrections, key=lambda p: -len(p[0]))
    for wrong, right in pairs:
        if wrong in text:
            text = text.replace(wrong, right)
    return text


def default_user_config_dir() -> Path:
    """Where a new vocab.txt / .env should be created.

    Frozen exe -> %APPDATA%\\AJi_Wispr
    Dev        -> cwd
    """
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "AJi_Wispr"
    return Path.cwd()


def find_existing_vocab() -> Path | None:
    """Search the same dirs as .env for an existing vocab.txt. None if not found."""
    from transcribe_core.config import _env_search_dirs
    for d in _env_search_dirs():
        p = d / VOCAB_FILENAME
        if p.exists():
            return p
    return None


def ensure_vocab_file() -> Path:
    """Return the path of the vocab file. If none exists, create one with the template
    in the user-config dir (APPDATA when frozen, cwd in dev)."""
    p = find_existing_vocab()
    if p is not None:
        return p
    target = default_user_config_dir() / VOCAB_FILENAME
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        target.write_text(VOCAB_TEMPLATE, encoding="utf-8")
    return target