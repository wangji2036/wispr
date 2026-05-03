# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for AJi Wispr (dictation GUI app)."""

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

block_cipher = None

# sounddevice ships PortAudio DLLs that are loaded at runtime; collect them.
sd_binaries = collect_dynamic_libs("sounddevice")
sd_datas = collect_data_files("sounddevice")

# pynput has _win32 backend modules that can be missed by static analysis.
hidden = [
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "pyperclip",
]

a = Analysis(
    ["apps/dictation_gui/__main__.py"],
    pathex=["."],
    binaries=sd_binaries,
    datas=sd_datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Avoid mixing Qt bindings (PyInstaller refuses if both are installed)
        "PyQt5", "PyQt6", "PySide2",
        # Keep the bundle slimmer - we do not use these
        "tkinter",
        "matplotlib",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AJi_Wispr",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,             # GUI app - no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon="icon.ico",         # add later; using Qt programmatic icon for now
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AJi_Wispr",
)