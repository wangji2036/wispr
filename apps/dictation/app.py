"""CLI shell around the dictation engine."""
import argparse
import io
import os
import sys
import threading
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from apps.dictation.engine import DictationEngine, HOTKEY_MAP, DEFAULT_POLISH_MIN_CHARS


def make_handler():
    state = {"started": 0.0, "release": 0.0}

    def handler(name: str, data: dict):
        if name == "ready":
            polish = "ON" if data.get("polish") else "OFF"
            print(f"[ready] hotkey: {data['hotkey_name']}  polish: {polish}")
            print("[ready] Press Ctrl+C to quit.")
        elif name == "recording_start":
            state["started"] = time.monotonic()
            print("[rec] >>> recording (live stream)")
        elif name == "recording_stop":
            state["release"] = time.monotonic()
            d = data.get("duration_s", 0.0)
            print(f"[rec] {d:.2f}s held -> finalizing")
        elif name == "transcript":
            m = data.get("metrics", {})
            text = data["text"]
            polish_label = ("skipped" if data.get("polish_skipped")
                            else f"{m.get('polish_s', 0):.2f}s")
            stt = m.get("stt_finalize_s", 0)
            paste = m.get("paste_s", 0)
            total = (time.monotonic() - state["release"]) if state.get("release") else 0
            print(f"[rec] post-release {total:.2f}s | stt-finalize={stt:.2f}s "
                  f"polish={polish_label} paste={paste:.2f}s")
            if text:
                print(f"[rec] -> {text}")
            else:
                print("[rec] (no speech detected)")
        elif name == "error":
            print(f"[err] {data['message']}")

    return handler


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dictate",
        description="Push-to-talk dictation with real-time streaming STT + smart polish.")
    p.add_argument("--hotkey", default=os.environ.get("DICTATION_HOTKEY", "ctrl_r"),
                   choices=sorted(HOTKEY_MAP.keys()),
                   help="Push-to-talk key (default: ctrl_r)")
    p.add_argument("--no-polish", action="store_true",
                   help="Disable LLM polish entirely")
    p.add_argument("--polish-min-chars", type=int, default=DEFAULT_POLISH_MIN_CHARS,
                   help=f"Skip polish for transcripts shorter than this (default {DEFAULT_POLISH_MIN_CHARS})")
    args = p.parse_args(argv)

    engine = DictationEngine(
        hotkey_name=args.hotkey,
        polish=not args.no_polish,
        polish_min_chars=args.polish_min_chars,
        on_event=make_handler(),
    )
    engine.start()

    stop = threading.Event()
    try:
        stop.wait()
    except KeyboardInterrupt:
        print("\n[exit] bye.")
    finally:
        engine.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())