import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class DoubaoConfig:
    app_key: str
    resource_id: str = "volc.bigasr.auc"


@dataclass(frozen=True)
class DeepseekConfig:
    api_key: str
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"


@dataclass(frozen=True)
class DictationConfig:
    long_save_dir: Path


def _env_search_dirs() -> list[Path]:
    """Where to look for .env, in priority order.

    Frozen (PyInstaller .exe): same dir as the executable, then APPDATA, then cwd.
    Dev: cwd, then APPDATA.
    """
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent)
    dirs.append(Path.cwd())
    appdata = os.environ.get("APPDATA")
    if appdata:
        dirs.append(Path(appdata) / "AJi_Wispr")
    return dirs


def _load_env() -> None:
    for d in _env_search_dirs():
        p = d / ".env"
        if p.exists():
            load_dotenv(p, override=False)
            return  # first hit wins


def load_doubao() -> DoubaoConfig:
    _load_env()
    app_key = os.environ.get("DOUBAO_APP_KEY", "").strip()
    if not app_key:
        searched = " | ".join(str(d) for d in _env_search_dirs())
        raise RuntimeError(
            f"DOUBAO_APP_KEY not set. Searched for .env in: {searched}")
    resource_id = os.environ.get("DOUBAO_RESOURCE_ID", "volc.bigasr.auc").strip()
    return DoubaoConfig(app_key=app_key, resource_id=resource_id)


def load_deepseek() -> DeepseekConfig:
    _load_env()
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY not set")
    return DeepseekConfig(api_key=api_key)


def load_dictation() -> DictationConfig:
    _load_env()
    raw = os.environ.get("DICTATION_LONG_SAVE_DIR", "").strip()
    if raw:
        save_dir = Path(os.path.expandvars(os.path.expanduser(raw)))
    else:
        save_dir = Path(os.path.expandvars("%USERPROFILE%")) / "Documents" / "AJi_Wispr_长录音"
    return DictationConfig(long_save_dir=save_dir)