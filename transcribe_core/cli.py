"""Command-line entry point: `transcribe FILE_OR_URL [options]`."""
import argparse
import io
import json
import sys
from pathlib import Path

from transcribe_core import Transcriber, TranscriptionResult
from transcribe_core.config import load_doubao, load_deepseek
from transcribe_core.polish.base import PolishStyle
from transcribe_core.polish.deepseek import DeepseekPolish
from transcribe_core.stt.base import Utterance
from transcribe_core.stt.doubao import DoubaoSTT


def _force_utf8_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    else:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")


def _format_timestamp_srt(ms: int) -> str:
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _write_srt(utterances: list[Utterance], path: Path) -> None:
    lines: list[str] = []
    for i, u in enumerate(utterances, 1):
        lines.append(str(i))
        lines.append(f"{_format_timestamp_srt(u.start_ms)} --> {_format_timestamp_srt(u.end_ms)}")
        lines.append(u.text)
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _resolve_output_path(out_arg: str, source: str) -> Path:
    if out_arg == "auto":
        return Path(source).with_suffix(".txt")
    return Path(out_arg)


def main(argv: list[str] | None = None) -> int:
    _force_utf8_stdout()

    p = argparse.ArgumentParser(prog="transcribe",
        description="Transcribe an audio file (or URL) to text using Doubao ASR, "
                    "optionally polished by DeepSeek LLM.")
    p.add_argument("source", help="Local audio file path or http(s):// URL")
    p.add_argument("-o", "--output",
                   help="Write transcript to file. Use auto to write next to source as <name>.txt")
    p.add_argument("--srt", action="store_true",
                   help="Also write an .srt sidecar with sentence timestamps")
    p.add_argument("--json", dest="as_json", action="store_true",
                   help="Output a JSON object with full result instead of plain text")
    p.add_argument("-f", "--format",
                   help="Audio format override (e.g. mp3/wav/m4a). "
                        "Default: inferred from extension; mp3 for URLs.")
    p.add_argument("-q", "--quiet", action="store_true",
                   help="Suppress info logs; only emit the transcript")
    p.add_argument("--polish", nargs="?", const="dictation", default=None,
                   choices=["dictation", "meeting"],
                   help="LLM polish (DeepSeek). Default style: dictation. "
                        "Use --polish meeting for paragraph-style cleanup.")
    p.add_argument("--show-raw", action="store_true",
                   help="When --polish is set, also print the raw transcript before the polished one")
    args = p.parse_args(argv)

    log = (lambda *a, **k: None) if args.quiet else (lambda *a, **k: print(*a, **k, file=sys.stderr))

    try:
        cfg = load_doubao()
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    polish_backend = None
    polish_style = None
    if args.polish:
        try:
            polish_cfg = load_deepseek()
        except RuntimeError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        polish_backend = DeepseekPolish(polish_cfg)
        polish_style = PolishStyle(args.polish)
        log(f"[transcribe] polish enabled: {polish_style.value}")

    stt = DoubaoSTT(cfg)
    t = Transcriber(stt, polish=polish_backend)
    log(f"[transcribe] resource={cfg.resource_id}")

    is_url = args.source.startswith("http://") or args.source.startswith("https://")
    try:
        if is_url:
            fmt = args.format or "mp3"
            log(f"[transcribe] URL  fmt={fmt}")
            result: TranscriptionResult = t.transcribe_url(
                args.source, audio_format=fmt, polish_style=polish_style)
        else:
            src = Path(args.source)
            if not src.exists():
                print(f"error: file not found: {src}", file=sys.stderr)
                return 1
            log(f"[transcribe] FILE {src}  size={src.stat().st_size/1024:.1f} KB")
            result = t.transcribe_file(src, audio_format=args.format, polish_style=polish_style)
    except Exception as e:
        print(f"error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1

    raw = result.raw_text or ""
    polished = result.polished_text
    final_text = polished if polished is not None else raw

    if args.as_json:
        payload = {
            "raw_text": raw,
            "polished_text": polished,
            "utterances": [
                {"text": u.text, "start_ms": u.start_ms, "end_ms": u.end_ms}
                for u in result.stt.utterances
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if polished is not None and args.show_raw:
            print("--- raw ---")
            print(raw)
            print("--- polished ---")
            print(polished)
        else:
            print(final_text)

    if args.output:
        out_path = _resolve_output_path(args.output, args.source)
        out_path.write_text(
            final_text + ("\n" if final_text and not final_text.endswith("\n") else ""),
            encoding="utf-8")
        log(f"[transcribe] wrote {out_path}")

    if args.srt:
        if is_url:
            srt_path = (Path(args.output or "transcript").with_suffix(".srt")
                        if args.output else Path("transcript.srt"))
        else:
            srt_path = Path(args.source).with_suffix(".srt")
        if not result.stt.utterances:
            log("[transcribe] --srt requested but no utterances available")
        else:
            _write_srt(result.stt.utterances, srt_path)
            log(f"[transcribe] wrote {srt_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())