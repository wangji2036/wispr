"""Settings dialog: edit API keys, paths via a form (no Notepad needed)."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                                QLabel, QLineEdit, QMessageBox, QPushButton,
                                QSpinBox, QVBoxLayout, QWidget)

from transcribe_core.vocab import default_user_config_dir


def write_env(path: Path, values: dict[str, str]) -> None:
    """Write key=value pairs to .env. Preserves existing comments and ordering;
    overwrites values of known keys; appends new keys at the end."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    seen: set[str] = set()
    out: list[str] = []
    for line in existing:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            out.append(line)
            continue
        if "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in values:
                out.append(f"{k}={values[k]}")
                seen.add(k)
                continue
        out.append(line)

    new_keys = [k for k in values if k not in seen]
    if new_keys:
        if out and out[-1].strip():
            out.append("")
        for k in new_keys:
            out.append(f"{k}={values[k]}")

    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "=" in stripped:
                k, _, v = stripped.partition("=")
                result[k.strip()] = v.strip()
    except OSError:
        pass
    return result


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AJi Wispr 设置")
        self.setModal(True)
        self.resize(560, 320)

        self._env_path = default_user_config_dir() / ".env"
        self._existing = read_env(self._env_path)

        v = QVBoxLayout(self)
        v.setContentsMargins(20, 20, 20, 16)
        v.setSpacing(14)

        # Header / hint
        header = QLabel("API 密钥和保存路径会写入下面这个配置文件:")
        header.setStyleSheet("color: #cccccc;")
        v.addWidget(header)
        path_label = QLabel(str(self._env_path))
        path_label.setStyleSheet("color: #888888; font-family: Consolas, monospace; font-size: 11px;")
        path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(path_label)

        # Form
        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight)

        self.ed_doubao = QLineEdit()
        self.ed_doubao.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.ed_doubao.setText(self._existing.get("DOUBAO_APP_KEY", ""))
        self.ed_doubao.setPlaceholderText("a10d04d9-9784-4fd9-952c-... (火山引擎控制台)")
        form.addRow("Doubao APP Key:", self.ed_doubao)

        self.ed_deepseek = QLineEdit()
        self.ed_deepseek.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        self.ed_deepseek.setText(self._existing.get("DEEPSEEK_API_KEY", ""))
        self.ed_deepseek.setPlaceholderText("sk-... (DeepSeek 平台)")
        form.addRow("DeepSeek API Key:", self.ed_deepseek)

        # Long save dir + browse
        sd = QWidget()
        sd_h = QHBoxLayout(sd)
        sd_h.setContentsMargins(0, 0, 0, 0)
        self.ed_save_dir = QLineEdit()
        self.ed_save_dir.setText(self._existing.get("DICTATION_LONG_SAVE_DIR", ""))
        self.ed_save_dir.setPlaceholderText("留空 = %USERPROFILE%\\Documents\\AJi_Wispr_长录音")
        btn_browse = QPushButton("浏览…")
        btn_browse.clicked.connect(self._browse)
        sd_h.addWidget(self.ed_save_dir, 1)
        sd_h.addWidget(btn_browse)
        form.addRow("长录音保存位置:", sd)

        v.addLayout(form)
        v.addStretch(1)

        # Buttons
        buttons = QHBoxLayout()
        hint = QLabel("保存后请退出并重启 AJi Wispr 让设置生效。")
        hint.setStyleSheet("color: #ffaa55; font-size: 11px;")
        buttons.addWidget(hint)
        buttons.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("保存")
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._save)
        buttons.addWidget(btn_cancel)
        buttons.addWidget(btn_save)
        v.addLayout(buttons)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "选择长录音保存位置",
                                              self.ed_save_dir.text() or "")
        if d:
            self.ed_save_dir.setText(d)

    def _save(self):
        new_values = dict(self._existing)  # preserve unknown keys
        new_values["DOUBAO_APP_KEY"] = self.ed_doubao.text().strip()
        new_values["DOUBAO_RESOURCE_ID"] = self._existing.get(
            "DOUBAO_RESOURCE_ID", "volc.bigasr.auc")
        new_values["DEEPSEEK_API_KEY"] = self.ed_deepseek.text().strip()
        new_values["DICTATION_LONG_SAVE_DIR"] = self.ed_save_dir.text().strip()

        if not new_values["DOUBAO_APP_KEY"]:
            QMessageBox.warning(self, "Doubao APP Key 必填",
                                "至少要填写 Doubao APP Key,否则识别功能无法工作。")
            return

        try:
            write_env(self._env_path, new_values)
        except Exception as e:
            QMessageBox.critical(self, "保存失败", f"{type(e).__name__}: {e}")
            return

        QMessageBox.information(self, "已保存",
            f"设置已写入:\n{self._env_path}\n\n请退出 AJi Wispr 然后从开始菜单或托盘重新启动,使设置生效。")
        self.accept()