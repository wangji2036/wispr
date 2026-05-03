"""Floating recording-status overlay (bottom-center, frameless, translucent)."""
from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QWidget


class RecordingOverlay(QWidget):
    WIDTH = 260
    HEIGHT = 56
    BOTTOM_OFFSET = 90

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.resize(self.WIDTH, self.HEIGHT)
        self._mode = "idle"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 8, 20, 8)
        lay.setSpacing(12)

        self._dot = QLabel("●")
        f = QFont(); f.setPointSize(14)
        self._dot.setFont(f)
        self._dot.setStyleSheet("color: #ff4d4d;")

        self._label = QLabel("正在录音")
        self._label.setFont(QFont("Microsoft YaHei UI", 11))
        self._label.setStyleSheet("color: white;")

        lay.addWidget(self._dot)
        lay.addWidget(self._label)
        lay.addStretch()

        self._blink_on = True
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._blink)

    def _blink(self):
        self._blink_on = not self._blink_on
        if self._mode == "long_recording":
            color = "#ffaa33" if self._blink_on else "#5a3a10"
        else:
            color = "#ff4d4d" if self._blink_on else "#5a1f1f"
        self._dot.setStyleSheet(f"color: {color};")

    def _reposition(self):
        screen = QApplication.primaryScreen().availableGeometry()
        x = screen.x() + (screen.width() - self.WIDTH) // 2
        y = screen.y() + screen.height() - self.HEIGHT - self.BOTTOM_OFFSET
        self.move(QPoint(x, y))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(2, 2, self.width() - 4, self.height() - 4, 18, 18)
        p.fillPath(path, QColor(20, 22, 28, 230))
        p.setPen(QColor(80, 80, 90, 200))
        p.drawPath(path)

    def show_recording(self):
        self._mode = "recording"
        self._dot.setText("●")
        self._dot.setStyleSheet("color: #ff4d4d;")
        self._label.setText("正在录音")
        self._reposition()
        self._timer.start()
        self.show()
        self.raise_()

    def show_long_recording(self):
        self._mode = "long_recording"
        self._dot.setText("⬤")
        self._dot.setStyleSheet("color: #ffaa33;")
        self._label.setText("长录音中 — 按右 Ctrl 结束")
        self._reposition()
        self._timer.start()
        self.show()
        self.raise_()

    def show_transcribing(self, long: bool = False):
        self._mode = "transcribing"
        self._timer.stop()
        self._dot.setText("◌")
        self._dot.setStyleSheet("color: #80b3ff;")
        self._label.setText("正在识别长录音…" if long else "正在识别…")
        self.show()

    def hide_overlay(self):
        self._timer.stop()
        self._mode = "idle"
        self.hide()