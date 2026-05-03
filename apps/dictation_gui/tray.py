"""System tray icon + menu."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


def _build_mic_icon(size: int = 32, color: str = "#3aa9ff") -> QIcon:
    """Programmatically paint a tiny microphone-ish icon — no asset files needed."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    # mic body (rounded rect)
    body_w = size * 0.40
    body_h = size * 0.55
    body_x = (size - body_w) / 2
    body_y = size * 0.14
    path = QPainterPath()
    path.addRoundedRect(body_x, body_y, body_w, body_h, body_w/2, body_w/2)
    p.drawPath(path)
    # base arc
    p.setBrush(Qt.NoBrush)
    pen = p.pen()
    pen.setColor(QColor(color))
    pen.setWidthF(size * 0.07)
    p.setPen(pen)
    arc_w = size * 0.55
    arc_h = size * 0.30
    p.drawArc(int((size - arc_w)/2), int(size * 0.50),
              int(arc_w), int(arc_h), 0, -180 * 16)
    # stand
    pen.setWidthF(size * 0.07)
    p.setPen(pen)
    p.drawLine(size//2, int(size * 0.78), size//2, int(size * 0.92))
    p.end()
    return QIcon(pm)


class Tray(QSystemTrayIcon):
    def __init__(self, on_show_main, on_toggle_engine, on_quit, parent=None):
        super().__init__(_build_mic_icon(), parent)
        self.setToolTip("AJi Wispr — 听写")
        self._on_toggle_engine = on_toggle_engine

        menu = QMenu()
        self.act_show = QAction("显示主窗口", menu)
        self.act_show.triggered.connect(on_show_main)
        self.act_toggle = QAction("暂停听写", menu)  # text flips based on state
        self.act_toggle.triggered.connect(on_toggle_engine)
        self.act_quit = QAction("退出", menu)
        self.act_quit.triggered.connect(on_quit)
        menu.addAction(self.act_show)
        menu.addSeparator()
        menu.addAction(self.act_toggle)
        menu.addSeparator()
        menu.addAction(self.act_quit)
        self.setContextMenu(menu)

        self.activated.connect(self._on_activated)

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            # Double-click toggles main window via the same callback
            self.contextMenu().actions()[0].trigger()

    def set_engine_active(self, active: bool):
        self.act_toggle.setText("暂停听写" if active else "启动听写")

    def notify(self, title: str, body: str, msecs: int = 2000):
        self.showMessage(title, body, _build_mic_icon(), msecs)