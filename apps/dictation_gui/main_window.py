"""Main window: status, controls, last transcript."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMainWindow, QPushButton,
                                QTextEdit, QVBoxLayout, QWidget)

from apps.dictation_gui.tray import _build_mic_icon


class MainWindow(QMainWindow):
    """Main control window. Closing minimizes to tray (does not quit)."""

    def __init__(self, hotkey_name: str, on_toggle_engine, on_minimize, on_quit,
                 on_open_vocab=None, on_open_settings=None):
        super().__init__()
        self.setWindowTitle("AJi Wispr — 听写")
        self.setWindowIcon(_build_mic_icon(64))
        self.resize(420, 360)

        self._on_toggle = on_toggle_engine
        self._on_minimize = on_minimize
        self._on_quit = on_quit
        self._on_open_vocab = on_open_vocab
        self._on_open_settings = on_open_settings
        self._engine_active = True

        central = QWidget()
        self.setCentralWidget(central)
        v = QVBoxLayout(central)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        title = QLabel("AJi Wispr")
        f = QFont("Microsoft YaHei UI", 16)
        f.setBold(True)
        title.setFont(f)
        v.addWidget(title)

        self.status = QLabel(f"按住 {hotkey_name.replace('_', ' ').upper()} 开始录音")
        self.status.setStyleSheet("color: #66b3ff;")
        v.addWidget(self.status)

        h = QHBoxLayout()
        self.btn_toggle = QPushButton("暂停听写")
        self.btn_toggle.clicked.connect(self._toggle_clicked)
        self.btn_min = QPushButton("最小化到托盘")
        self.btn_min.clicked.connect(lambda: self._on_minimize())
        self.btn_quit = QPushButton("退出")
        self.btn_quit.clicked.connect(lambda: self._on_quit())
        for b in (self.btn_toggle, self.btn_min, self.btn_quit):
            b.setMinimumHeight(32)
        h.addWidget(self.btn_toggle)
        h.addWidget(self.btn_min)
        h.addWidget(self.btn_quit)
        v.addLayout(h)

        # Vocab + settings row
        h2 = QHBoxLayout()
        self.btn_vocab = QPushButton("📝 打开词库 (vocab.txt)")
        self.btn_vocab.setMinimumHeight(28)
        self.btn_vocab.clicked.connect(lambda: self._on_open_vocab() if self._on_open_vocab else None)
        self.btn_settings = QPushButton("⚙️ 设置 (API Key 等)")
        self.btn_settings.setMinimumHeight(28)
        self.btn_settings.clicked.connect(lambda: self._on_open_settings() if self._on_open_settings else None)
        h2.addWidget(self.btn_vocab)
        h2.addWidget(self.btn_settings)
        v.addLayout(h2)

        v.addWidget(QLabel("最近一次转写:"))
        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setFont(QFont("Microsoft YaHei UI", 11))
        v.addWidget(self.transcript, 1)

        self.log = QLabel("就绪")
        self.log.setStyleSheet("color: #888;")
        v.addWidget(self.log)

    def _toggle_clicked(self):
        self._on_toggle()

    def set_engine_active(self, active: bool):
        self._engine_active = active
        self.btn_toggle.setText("暂停听写" if active else "启动听写")
        self.status.setStyleSheet("color: #66b3ff;" if active else "color: #888;")

    def set_status(self, text: str):
        self.status.setText(text)

    def set_log(self, text: str):
        self.log.setText(text)

    def push_transcript(self, text: str):
        if not text:
            return
        cursor = self.transcript.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if self.transcript.toPlainText():
            cursor.insertText("\n")
        cursor.insertText(text)
        self.transcript.setTextCursor(cursor)
        # Auto-scroll
        self.transcript.verticalScrollBar().setValue(
            self.transcript.verticalScrollBar().maximum())

    def closeEvent(self, event):
        # Closing the main window minimizes to tray (does not quit).
        event.ignore()
        self._on_minimize()