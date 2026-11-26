# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: single-file console build of codeveil.

Run from the repository root:  pyinstaller packaging/codeveil.spec
"""

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))

datas = collect_data_files("codeveil")
hiddenimports = collect_submodules("codeveil")

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tests", "bench", "tkinter", "unittest", "pydoc", "test", "lib2to3", "turtle"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [("u", None, "OPTION")],  # unbuffered stdout: the launch URL shows up at once
    name="codeveil",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=True,
)
