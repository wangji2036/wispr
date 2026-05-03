"""GUI dictation app: wires engine events into overlay + tray + main window."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from apps.dictation.engine import DictationEngine, HOTKEY_MAP, DEFAULT_POLISH_MIN_CHARS
from transcribe_core.vocab import ensure_vocab_file
from apps.dictation_gui.main_window import MainWindow
from apps.dictation_gui.overlay import RecordingOverlay
from apps.dictation_gui.settings_dialog import SettingsDialog
from apps.dictation_gui.tray import Tray


class EngineBridge(QObject):
    sig_ready = Signal(str, bool, str)
    sig_recording_start = Signal()
    sig_recording_stop = Signal(float)
    sig_recording_discarded = Signal(float)
    sig_transcribing = Signal(bool)
    sig_transcript = Signal(str, dict)
    sig_long_mode_start = Signal()
    sig_long_mode_stop = Signal(float)
    sig_long_transcript = Signal(str, str, dict)  # text, saved_path, metrics
    sig_error = Signal(str)

    def handle(self, name: str, data: dict):
        if name == "ready":
            self.sig_ready.emit(data.get("hotkey_name", ""),
                                bool(data.get("polish")),
                                data.get("long_save_dir", ""))
        elif name == "recording_start":
            self.sig_recording_start.emit()
        elif name == "recording_stop":
            self.sig_recording_stop.emit(float(data.get("duration_s", 0.0)))
        elif name == "recording_discarded":
            self.sig_recording_discarded.emit(float(data.get("duration_s", 0.0)))
        elif name == "transcribing":
            self.sig_transcribing.emit(bool(data.get("long")))
        elif name == "transcript":
            self.sig_transcript.emit(data.get("text", "") or "",
                                     data.get("metrics", {}) or {})
        elif name == "long_mode_start":
            self.sig_long_mode_start.emit()
        elif name == "long_mode_stop":
            self.sig_long_mode_stop.emit(float(data.get("duration_s", 0.0)))
        elif name == "long_transcript":
            self.sig_long_transcript.emit(
                data.get("text", "") or "",
                data.get("saved_path", "") or "",
                data.get("metrics", {}) or {})
        elif name == "error":
            self.sig_error.emit(data.get("message", "unknown"))


class DictationGuiApp:
    def __init__(self, hotkey_name: str = "ctrl_r", polish: bool = True,
                 polish_min_chars: int = DEFAULT_POLISH_MIN_CHARS):
        self.qt = QApplication.instance() or QApplication(sys.argv)
        self.qt.setQuitOnLastWindowClosed(False)

        self.bridge = EngineBridge()
        self.overlay = RecordingOverlay()
        self.window = MainWindow(
            hotkey_name=hotkey_name,
            on_toggle_engine=self._toggle_engine,
            on_minimize=self._minimize_to_tray,
            on_quit=self._quit,
            on_open_vocab=self._open_vocab_file,
            on_open_settings=self._open_settings,
        )
        self.tray = Tray(
            on_show_main=self._show_main,
            on_toggle_engine=self._toggle_engine,
            on_quit=self._quit,
        )
        self.tray.show()

        self.engine = DictationEngine(
            hotkey_name=hotkey_name, polish=polish,
            polish_min_chars=polish_min_chars,
            on_event=self.bridge.handle,
        )
        self._engine_active = False
        self._long_save_dir = ""

        self.bridge.sig_ready.connect(self._on_ready)
        self.bridge.sig_recording_start.connect(self._on_recording_start)
        self.bridge.sig_recording_stop.connect(self._on_recording_stop)
        self.bridge.sig_recording_discarded.connect(self._on_recording_discarded)
        self.bridge.sig_transcribing.connect(self._on_transcribing)
        self.bridge.sig_transcript.connect(self._on_transcript)
        self.bridge.sig_long_mode_start.connect(self._on_long_mode_start)
        self.bridge.sig_long_mode_stop.connect(self._on_long_mode_stop)
        self.bridge.sig_long_transcript.connect(self._on_long_transcript)
        self.bridge.sig_error.connect(self._on_error)

    # --- engine control -----------------------------------------------------
    def _start_engine(self):
        if self._engine_active:
            return
        self.engine.start()
        self._engine_active = True
        self.tray.set_engine_active(True)
        self.window.set_engine_active(True)

    def _stop_engine(self):
        if not self._engine_active:
            return
        self.engine.stop()
        self._engine_active = False
        self.tray.set_engine_active(False)
        self.window.set_engine_active(False)
        self.window.set_status("听写已暂停")

    def _toggle_engine(self):
        if self._engine_active: self._stop_engine()
        else: self._start_engine()

    def _open_settings(self):
        dlg = SettingsDialog(parent=self.window)
        dlg.exec()

    def _open_vocab_file(self):
        """Create vocab.txt with template if missing, then open in default editor."""
        try:
            p = ensure_vocab_file()
            os.startfile(str(p))
            self.window.set_log(f"已打开 {p}")
            # Engine will pick up edits on next recording (auto-reload).
        except Exception as e:
            self.window.set_log(f"打开词库失败: {type(e).__name__}: {e}")

    # --- window/tray --------------------------------------------------------
    def _show_main(self):
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _minimize_to_tray(self):
        self.window.hide()
        self.tray.notify("AJi Wispr", "已最小化到托盘,听写仍在运行")

    def _quit(self):
        self._stop_engine()
        self.tray.hide()
        self.qt.quit()

    # --- engine event handlers (GUI thread) ---------------------------------
    def _on_ready(self, hotkey_name: str, polish: bool, long_save_dir: str):
        polish_label = "ON" if polish else "OFF"
        self._long_save_dir = long_save_dir
        self.window.set_status(
            f"按住 {hotkey_name.replace('_', ' ').upper()} 听写  ·  {hotkey_name.replace('_', ' ').upper()}+L 进入长录音  ·  polish: {polish_label}")
        self.window.set_log(f"长录音保存位置: {long_save_dir}")

    def _on_recording_start(self):
        self.overlay.show_recording()
        self.window.set_log("● 录音中")

    def _on_recording_stop(self, duration_s: float):
        self.overlay.show_transcribing(long=False)
        self.window.set_log(f"识别中 ({duration_s:.1f}s 录音)")

    def _on_recording_discarded(self, duration_s: float):
        # A short tap (< 0.25s). Hide overlay; might be the first tap of a double-click.
        self.overlay.hide_overlay()
        self.window.set_log(f"短按 {duration_s*1000:.0f}ms - 等待第二次?")

    def _on_transcribing(self, long: bool):
        self.overlay.show_transcribing(long=long)

    def _on_transcript(self, text: str, metrics: dict):
        self.overlay.hide_overlay()
        if not text:
            self.window.set_log("没识别到语音")
            return
        self.window.push_transcript(text)
        bits = []
        if "stt_finalize_s" in metrics: bits.append(f"stt {metrics['stt_finalize_s']:.2f}s")
        if "polish_s" in metrics: bits.append(f"polish {metrics['polish_s']:.2f}s")
        if "paste_s" in metrics: bits.append(f"paste {metrics['paste_s']:.2f}s")
        self.window.set_log(" | ".join(bits) if bits else "完成")

    def _on_long_mode_start(self):
        self.overlay.show_long_recording()
        self.window.set_log("⬤ 长录音中 — 再按右 Ctrl 结束")

    def _on_long_mode_stop(self, duration_s: float):
        self.overlay.show_transcribing(long=True)
        self.window.set_log(f"长录音 {duration_s:.1f}s — 识别中…")

    def _on_long_transcript(self, text: str, saved_path: str, metrics: dict):
        self.overlay.hide_overlay()
        if not text:
            self.window.set_log("长录音没识别到语音")
            return
        self.window.push_transcript(f"[长录音] {text}")
        bits = []
        if "duration_s" in metrics: bits.append(f"录音 {metrics['duration_s']:.1f}s")
        if "stt_finalize_s" in metrics: bits.append(f"stt {metrics['stt_finalize_s']:.2f}s")
        if "polish_s" in metrics: bits.append(f"polish {metrics['polish_s']:.2f}s")
        if metrics.get("clipboard"): bits.append("剪贴板✓")
        self.window.set_log(" | ".join(bits))
        # Tray balloon: tell user where it was saved.
        if saved_path:
            self.tray.notify("长录音已保存", f"{saved_path}\n(已复制到剪贴板)", 4000)

    def _on_error(self, message: str):
        self.overlay.hide_overlay()
        self.window.set_log(f"错误: {message}")

    def run(self) -> int:
        self._start_engine()
        self.window.show()
        return self.qt.exec()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="dictate-gui",
        description="GUI dictation app: hotkey, recording overlay, system tray.")
    p.add_argument("--hotkey", default=os.environ.get("DICTATION_HOTKEY", "ctrl_r"),
                   choices=sorted(HOTKEY_MAP.keys()))
    p.add_argument("--no-polish", action="store_true")
    p.add_argument("--polish-min-chars", type=int, default=DEFAULT_POLISH_MIN_CHARS)
    args = p.parse_args(argv)

    try:
        app = DictationGuiApp(
            hotkey_name=args.hotkey,
            polish=not args.no_polish,
            polish_min_chars=args.polish_min_chars,
        )
    except RuntimeError as e:
        QApplication([])
        QMessageBox.critical(None, "AJi Wispr 启动失败", str(e))
        return 1
    return app.run()


if __name__ == "__main__":
    sys.exit(main())