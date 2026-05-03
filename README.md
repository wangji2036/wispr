# AJi Wispr

> 一个为自己造的 Whisper 风格中文听写工具 — 全局热键、实时流式 STT、LLM 润色、自定义词库。

A personal Chinese-first dictation tool with a global push-to-talk hotkey, real-time streaming ASR, optional LLM polish, and user vocabulary support.

## 特性 / Features

- **按住右 Ctrl 即时听写** —— 自动粘贴到当前光标位置
- **真·实时流式 ASR**(Doubao bigmodel WebSocket)—— 松开热键后约 0.5 秒出转写
- **LLM 润色**(DeepSeek)—— 去口癖、加标点、修同音字。短句自动跳过省时间
- **长录音模式**:`Ctrl+L` 进入,持续录音 → 自动保存 .txt + 复制剪贴板
- **专属词库** `vocab.txt` —— 修正 ASR 听错(`泰勒斯 -> Typeless`)+ 提示 LLM 用户领域词
- **系统托盘 + 录音浮条**(屏幕底部居中)
- **可分发安装包**(Inno Setup 生成 setup.exe,装到 Program Files)

## 架构 / Architecture

```
transcribe_core/         # 核心库 — 无 GUI 依赖,可被任意 Python 代码 import (例如机器人 brain)
├── stt/                 # 语音识别后端 (DoubaoSTT 文件 / DoubaoStreamingSTT 流式)
├── polish/              # LLM 润色后端 (DeepseekPolish)
├── vocab.py             # 用户词库解析
└── transcriber.py       # 对外主入口

apps/                    # 上层壳
├── dictation/           # CLI + 听写引擎(回调驱动)
└── dictation_gui/       # PySide6 GUI 壳(主窗口 + 系统托盘 + 录音浮条)
```

## 快速开始 / Quick Start

需要 Python 3.10+,Windows 平台(其他平台未测试)。

```powershell
git clone https://github.com/wangji2036/AJi_Wispr.git
cd AJi_Wispr
python -m pip install -e .

# 配置 API key
copy .env.example .env
# 编辑 .env,填入 DOUBAO_APP_KEY 和 DEEPSEEK_API_KEY

# 启动 GUI 听写工具
python -m apps.dictation_gui

# 或:文件转写 CLI
python -m transcribe_core "audio.m4a" --polish -o auto --srt
```

## 配置 / Configuration

`.env` 字段:

| 字段 | 说明 |
|---|---|
| `DOUBAO_APP_KEY` | 火山引擎豆包语音 API Key (https://console.volcengine.com/speech/app) |
| `DOUBAO_RESOURCE_ID` | 默认 `volc.bigasr.auc`(文件 API),流式自动用 `volc.bigasr.sauc.duration` |
| `DEEPSEEK_API_KEY` | DeepSeek API Key (https://platform.deepseek.com/) |
| `DICTATION_LONG_SAVE_DIR` | 长录音保存位置,留空 = `%USERPROFILE%\Documents\AJi_Wispr_长录音` |

`vocab.txt` 格式:

```
# 注释行
Typeless                # 单行词:作为热词提示给 polish
Doubao
泰勒斯 -> Typeless       # 修正对:无脑替换(慎用,左边永不出现的场合)
```

## 打包成 .exe 安装包 / Build a Windows Installer

```powershell
# 1) PyInstaller 生成单文件夹应用
python -m PyInstaller wispr.spec --noconfirm

# 2) 把 .env 拷到 dist
Copy-Item .env dist/AJi_Wispr/.env

# 3) Inno Setup 生成 setup.exe (需先装 Inno Setup 6)
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" wispr.iss
# -> installer_output/AJi_Wispr_Setup_X.X.X.exe
```

## 操作快捷键 / Hotkeys

| 操作 | 行为 |
|---|---|
| **按住右 Ctrl** | 推按式听写,松开自动粘贴到光标 |
| **右 Ctrl + L** | 进入长录音模式 |
| **长录音中按右 Ctrl** | 停止录音 → 保存 .txt + 复制到剪贴板 |

## 已知边界 / Known Limits

- 中英混合识别:孤立英文词在中文上下文里可能被音译为中文(例如 `Typeless` → `泰勒斯`)。用 `vocab.txt` 修正
- 短句(< 15 字)默认跳过 polish 以提速。要短句也享受 vocab,设 `--polish-min-chars 1`
- 默认热键(右 Ctrl)在某些游戏 / VC 软件里冲突,可改成 F8 / F9 等

## 致谢 / Acknowledgements

- [Volcengine Doubao Voice](https://www.volcengine.com/docs/6561) — STT
- [DeepSeek](https://platform.deepseek.com/) — LLM polish
- [PySide6](https://doc.qt.io/qtforpython-6/) — GUI
- [pynput](https://github.com/moses-palmer/pynput) — 全局热键
- [sounddevice](https://python-sounddevice.readthedocs.io/) — 麦克风采集
- 灵感来自 Typeless,但这个版本完全开源自托管

## License

Personal project. No license attached yet — fork freely for personal use.