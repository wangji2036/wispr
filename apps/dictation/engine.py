"""Headless dictation engine.

Hotkey behavior:
  - Hold right Ctrl:           push-to-talk -> auto-paste at cursor
  - Right Ctrl + tap L:        enter long recording mode
  - In long mode, tap right Ctrl alone: stop, save to file, copy clipboard

Events emitted via on_event(name, data):
  ready, recording_start, recording_stop, recording_discarded,
  transcribing, transcript, error,
  long_mode_start, long_mode_stop, long_transcript
"""
import asyncio
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import pyperclip
from pynput import keyboard

from transcribe_core.config import load_dictation, load_doubao, load_deepseek
from transcribe_core.vocab import (Vocabulary, apply_corrections, ensure_vocab_file,
                                    find_existing_vocab, load_vocab)
from transcribe_core.polish.base import PolishStyle
from transcribe_core.polish.deepseek import DeepseekPolish
from transcribe_core.stt.doubao_stream import LiveASRSession

from apps.dictation.injector import inject_text
from apps.dictation.recorder import AudioRecorder

DEFAULT_POLISH_MIN_CHARS = 15
MIN_RECORDING_S = 0.25
GRACE_PERIOD_S = 0.3   # ignore exit-long-mode press right after entering

HOTKEY_MAP = {
    "ctrl_r": keyboard.Key.ctrl_r, "ctrl_l": keyboard.Key.ctrl_l,
    "alt_r": keyboard.Key.alt_r, "alt_l": keyboard.Key.alt_l,
    "shift_r": keyboard.Key.shift_r, "shift_l": keyboard.Key.shift_l,
    "f1": keyboard.Key.f1, "f2": keyboard.Key.f2, "f3": keyboard.Key.f3,
    "f4": keyboard.Key.f4, "f5": keyboard.Key.f5, "f6": keyboard.Key.f6,
    "f7": keyboard.Key.f7, "f8": keyboard.Key.f8, "f9": keyboard.Key.f9,
    "f10": keyboard.Key.f10, "f11": keyboard.Key.f11, "f12": keyboard.Key.f12,
    "scroll_lock": keyboard.Key.scroll_lock, "pause": keyboard.Key.pause,
}

LONG_MODE_TRIGGER_CHAR = "l"   # Ctrl + this letter enters long mode


class DictationEngine:
    def __init__(self, *, hotkey_name: str = "ctrl_r", polish: bool = True,
                 polish_min_chars: int = DEFAULT_POLISH_MIN_CHARS,
                 on_event: Optional[Callable[[str, dict], None]] = None,
                 paste: bool = True):
        if hotkey_name not in HOTKEY_MAP:
            raise ValueError(f"Unknown hotkey: {hotkey_name}")
        self._hotkey_name = hotkey_name
        self._hotkey = HOTKEY_MAP[hotkey_name]
        self._cfg = load_doubao()
        self._dictation_cfg = load_dictation()

        self._polish_backend = None
        if polish:
            try:
                self._polish_backend = DeepseekPolish(load_deepseek())
            except RuntimeError:
                self._polish_backend = None
        self._polish_min_chars = polish_min_chars
        self._paste_enabled = paste

        self._recorder = AudioRecorder()
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._loop_thread.start()

        self._listener: keyboard.Listener | None = None

        # State
        self._hotkey_pressed = False     # is the configured hotkey physically held?
        self._recording = False          # a short push-to-talk recording is active
        self._busy = False               # a transcription job is in flight (any mode)
        self._press_time = 0.0
        self._current_session: LiveASRSession | None = None
        self._long_mode = False
        self._long_mode_entered_at = 0.0
        self._long_press_time = 0.0
        self._vocab_path = find_existing_vocab()  # may be None (no vocab file yet)
        self._vocab = load_vocab(self._vocab_path) if self._vocab_path else Vocabulary()
        self._on_event = on_event or (lambda name, data: None)

    @property
    def hotkey_name(self) -> str:
        return self._hotkey_name

    @property
    def polish_enabled(self) -> bool:
        return self._polish_backend is not None

    @property
    def long_save_dir(self) -> Path:
        return self._dictation_cfg.long_save_dir

    def start(self) -> None:
        if self._listener is not None:
            return
        self._listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)
        self._listener.start()
        self._emit("ready", {"hotkey_name": self._hotkey_name,
                              "polish": self.polish_enabled,
                              "long_save_dir": str(self._dictation_cfg.long_save_dir)})

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    @property
    def vocab(self) -> Vocabulary:
        return self._vocab

    def reload_vocab(self) -> Vocabulary:
        """Reread vocab.txt from disk. Engine reloads automatically before each
        finalize(), so callers usually don't need to invoke this manually."""
        self._vocab_path = find_existing_vocab() or self._vocab_path
        self._vocab = load_vocab(self._vocab_path) if self._vocab_path else Vocabulary()
        return self._vocab

    def _emit(self, name: str, data: dict) -> None:
        try:
            self._on_event(name, data)
        except Exception:
            pass

    # ------------- key handlers --------------------------------------------
    @staticmethod
    def _is_long_mode_trigger(key) -> bool:
        """Return True if `key` is the L key, however pynput represents it.

        Under Ctrl, pynput often delivers the control char (\\x0c) or sets only `vk`.
        """
        vk = getattr(key, "vk", None)
        if vk == 0x4C:           # Windows VK_L
            return True
        char = getattr(key, "char", None)
        if char and char.lower() == "l":
            return True
        if char == "\x0c":       # Ctrl+L control character
            return True
        return False

    def _on_press(self, key):
        # Debug trace (enabled when DICTATION_DEBUG_KEYS=1) - shows what pynput delivers
        import os
        if os.environ.get("DICTATION_DEBUG_KEYS", "").strip() in ("1", "true", "yes"):
            print(f"[dbg] press key={key!r} char={getattr(key, 'char', None)!r} "
                  f"vk={getattr(key, 'vk', None)} hotkey_held={self._hotkey_pressed} "
                  f"long_mode={self._long_mode}", flush=True)
        # ---- main hotkey (right Ctrl) --------------------------------------
        if key == self._hotkey:
            if self._hotkey_pressed:
                return  # dedupe Windows KEY_DOWN auto-repeat
            self._hotkey_pressed = True

            # If in long mode, a hotkey-alone press exits (after grace period).
            if self._long_mode:
                if time.monotonic() - self._long_mode_entered_at < GRACE_PERIOD_S:
                    return
                self._end_long_mode()
                return

            if self._recording or self._busy:
                return

            # Begin push-to-talk
            self._recording = True
            self._press_time = time.monotonic()
            try:
                self._current_session = LiveASRSession(self._cfg, self._loop)
                self._current_session.open()
                self._recorder.start_with_callback(self._current_session.push)
            except Exception as e:
                self._recording = False
                self._current_session = None
                self._emit("error", {"message": f"start failed: {e}", "exception": e})
                return
            self._emit("recording_start", {})
            return

        # ---- L key (with main hotkey held) -> enter long mode --------------
        if self._is_long_mode_trigger(key) and self._hotkey_pressed:
            if self._long_mode:
                return
            if self._recording:
                # Abort the just-started PTT and switch to long mode
                self._abort_short_recording()
            if self._busy:
                return
            self._enter_long_mode()
            return

    def _on_release(self, key):
        if key != self._hotkey:
            return
        self._hotkey_pressed = False
        if not self._recording:
            return

        self._recording = False
        try:
            self._recorder.stop_recording()
        except Exception as e:
            self._emit("error", {"message": f"stop failed: {e}", "exception": e})

        duration = time.monotonic() - self._press_time
        session = self._current_session
        self._current_session = None

        if duration < MIN_RECORDING_S:
            threading.Thread(target=self._discard, args=(session,), daemon=True).start()
            self._emit("recording_discarded", {"duration_s": duration})
            return

        self._emit("recording_stop", {"duration_s": duration})
        self._busy = True
        self._emit("transcribing", {})
        threading.Thread(target=self._finalize_short, args=(session,), daemon=True).start()

    # ------------- helpers --------------------------------------------------
    def _abort_short_recording(self) -> None:
        """User pressed Ctrl+L while a PTT recording was in flight. Cancel it."""
        self._recording = False
        try:
            self._recorder.stop_recording()
        except Exception:
            pass
        sess = self._current_session
        self._current_session = None
        threading.Thread(target=self._discard, args=(sess,), daemon=True).start()
        self._emit("recording_discarded", {"duration_s": 0.0})

    def _discard(self, session: LiveASRSession | None) -> None:
        if session is None:
            return
        try:
            session.finish()
        except Exception:
            pass

    # ------------- short PTT finalize --------------------------------------
    def _finalize_short(self, session: LiveASRSession) -> None:
        if session is None:
            self._busy = False
            return
        metrics = {}
        try:
            t0 = time.monotonic()
            stt_result = session.finish()
            metrics["stt_finalize_s"] = time.monotonic() - t0
            raw_orig = stt_result.text or ""
            # Reload vocab on every finalize so user edits are picked up without restart.
            self.reload_vocab()
            raw = apply_corrections(raw_orig, self._vocab)
            if not raw:
                self._emit("transcript", {"text": "", "raw_text": "", "polished": None,
                                          "polish_skipped": False, "metrics": metrics})
                return

            text = raw
            polish_skipped = False
            polished = None
            if self._polish_backend is not None:
                if len(raw.strip()) < self._polish_min_chars:
                    polish_skipped = True
                else:
                    t1 = time.monotonic()
                    try:
                        polished = self._polish_backend.polish(
                            raw, style=PolishStyle.DICTATION, vocabulary=self._vocab)
                        text = polished
                        metrics["polish_s"] = time.monotonic() - t1
                    except Exception as e:
                        self._emit("error", {"message": f"polish failed: {e}", "exception": e})
                        text = raw

            if self._paste_enabled and text:
                t2 = time.monotonic()
                try:
                    inject_text(text)
                    metrics["paste_s"] = time.monotonic() - t2
                except Exception as e:
                    self._emit("error", {"message": f"paste failed: {e}", "exception": e})

            self._emit("transcript", {"text": text, "raw_text": raw, "polished": polished,
                                      "polish_skipped": polish_skipped, "metrics": metrics})
        except Exception as e:
            self._emit("error", {"message": str(e), "exception": e})
        finally:
            self._busy = False

    # ------------- long mode -----------------------------------------------
    def _enter_long_mode(self) -> None:
        self._long_mode = True
        self._busy = True
        self._long_press_time = time.monotonic()
        self._long_mode_entered_at = time.monotonic()
        try:
            self._current_session = LiveASRSession(self._cfg, self._loop)
            self._current_session.open()
            self._recorder.start_with_callback(self._current_session.push)
        except Exception as e:
            self._long_mode = False
            self._busy = False
            self._current_session = None
            self._emit("error", {"message": f"long mode start failed: {e}", "exception": e})
            return
        self._emit("long_mode_start", {})

    def _end_long_mode(self) -> None:
        if not self._long_mode:
            return
        self._long_mode = False
        try:
            self._recorder.stop_recording()
        except Exception:
            pass
        duration = time.monotonic() - self._long_press_time
        session = self._current_session
        self._current_session = None
        self._emit("long_mode_stop", {"duration_s": duration})
        if duration < MIN_RECORDING_S:
            threading.Thread(target=self._discard, args=(session,), daemon=True).start()
            self._busy = False
            return
        self._emit("transcribing", {"long": True})
        threading.Thread(target=self._finalize_long, args=(session, duration),
                         daemon=True).start()

    def _finalize_long(self, session: LiveASRSession, duration: float) -> None:
        metrics = {"duration_s": duration}
        try:
            t0 = time.monotonic()
            stt_result = session.finish()
            metrics["stt_finalize_s"] = time.monotonic() - t0
            raw_orig = stt_result.text or ""
            self.reload_vocab()
            raw = apply_corrections(raw_orig, self._vocab)
            if not raw:
                self._emit("long_transcript", {"text": "", "raw_text": "", "saved_path": None,
                                                "metrics": metrics})
                return

            text = raw
            polished = None
            if self._polish_backend is not None:
                t1 = time.monotonic()
                try:
                    polished = self._polish_backend.polish(
                        raw, style=PolishStyle.MEETING, vocabulary=self._vocab)
                    text = polished
                    metrics["polish_s"] = time.monotonic() - t1
                except Exception as e:
                    self._emit("error", {"message": f"polish failed (raw saved): {e}",
                                          "exception": e})
                    text = raw

            saved_path = None
            try:
                save_dir = self._dictation_cfg.long_save_dir
                save_dir.mkdir(parents=True, exist_ok=True)
                stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
                p = save_dir / f"{stamp}.txt"
                p.write_text(text, encoding="utf-8")
                saved_path = str(p)
            except Exception as e:
                self._emit("error", {"message": f"save failed: {e}", "exception": e})

            try:
                pyperclip.copy(text)
                metrics["clipboard"] = True
            except Exception as e:
                self._emit("error", {"message": f"clipboard copy failed: {e}", "exception": e})

            self._emit("long_transcript", {"text": text, "raw_text": raw,
                                            "polished": polished,
                                            "saved_path": saved_path,
                                            "metrics": metrics})
        except Exception as e:
            self._emit("error", {"message": str(e), "exception": e})
        finally:
            self._busy = False