# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: one-folder build of the codeveil desktop app (Qt Quick).

Run from the repository root:  pyinstaller packaging/codeveil.spec
Output: dist/codeveil/ with
  codeveil(.exe)      windowed GUI launcher (no console window on Windows)
  codeveil-cli(.exe)  same program with a console, for --version / --help / check-allowlist
macOS also gets dist/codeveil.app (windowed bundle).

collect_data_files("codeveil") bundles the QML files, i18n/*.json, templates and data.
PyInstaller's PySide6 hooks bundle the Qt plugins and QML modules that the code imports.
"""

import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))

datas = collect_data_files("codeveil")
hiddenimports = collect_submodules("codeveil")
excludes = ["tests", "bench", "tkinter", "unittest", "pydoc", "test", "lib2to3", "turtle"]

# CODE SIGNING (placeholder): set CODEVEIL_CODESIGN_IDENTITY in the release workflow once
# a macOS Developer ID exists, e.g. "Developer ID Application: <NAME> (<TEAMID>)".
# Windows is signed after the build (see release.yml), not here.
CODESIGN_IDENTITY = os.environ.get("CODEVEIL_CODESIGN_IDENTITY") or None

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

gui = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="codeveil",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    codesign_identity=CODESIGN_IDENTITY,
)

cli = EXE(
    pyz,
    a.scripts,
    [("u", None, "OPTION")],  # unbuffered stdout
    exclude_binaries=True,
    name="codeveil-cli",
    debug=False,
    strip=False,
    upx=False,
    console=True,
    codesign_identity=CODESIGN_IDENTITY,
)

coll = COLLECT(
    gui,
    cli,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="codeveil",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="codeveil.app",
        bundle_identifier="io.github.wsircam.codeveil",
        info_plist={"NSHighResolutionCapable": True},
    )
