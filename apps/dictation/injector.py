"""Inject text at the current cursor position via clipboard + Ctrl+V."""
import time

import pyperclip
from pynput.keyboard import Controller, Key

_kbd = Controller()


def inject_text(text: str, restore_clipboard: bool = True,
                paste_delay_s: float = 0.05) -> None:
    if not text:
        return
    old = None
    if restore_clipboard:
        try:
            old = pyperclip.paste()
        except Exception:
            old = None

    pyperclip.copy(text)
    time.sleep(paste_delay_s)

    _kbd.press(Key.ctrl)
    _kbd.press("v")
    _kbd.release("v")
    _kbd.release(Key.ctrl)

    if restore_clipboard and old is not None:
        time.sleep(0.15)  # let the paste consume the clipboard before we restore
        try:
            pyperclip.copy(old)
        except Exception:
            pass