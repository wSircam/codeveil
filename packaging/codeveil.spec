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

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = os.path.abspath(os.path.join(SPECPATH, os.pardir))

datas = collect_data_files("codeveil")
hiddenimports = collect_submodules("codeveil")

# keyring (API keys in the system keychain). codeveil imports the backend of
# each OS explicitly (codeveil/providers/keystore.py), but keyring itself finds
# backends through entry points, so its metadata is bundled too.
# Release check on Windows, macOS and a desktop Linux session: the bundled
# `codeveil-cli --self-test` must print "keychain: <backend>" (WinVaultKeyring,
# Keyring), not "keychain: none, file fallback".
datas += copy_metadata("keyring")
hiddenimports += [
    "keyring.backends",
    "keyring.backends.fail",
    "keyring.backends.null",
    "keyring.backends.chainer",
    "jaraco.classes",
    "jaraco.functools",
    "jaraco.context",
]
if sys.version_info < (3, 12):
    hiddenimports.append("importlib_metadata")
if sys.platform == "win32":
    hiddenimports += [
        "keyring.backends.Windows",
        "win32ctypes.pywin32",
        "win32ctypes.pywin32.win32cred",
        "win32ctypes.core",
    ]
    # win32ctypes picks its ctypes or cffi implementation at runtime.
    hiddenimports += collect_submodules("win32ctypes.core")
elif sys.platform == "darwin":
    hiddenimports += ["keyring.backends.macOS", "keyring.backends.macOS.api"]
elif sys.platform.startswith("linux"):
    hiddenimports += [
        "keyring.backends.SecretService",
        "secretstorage",
        "jeepney",
        "jeepney.io.blocking",
    ]
    hiddenimports += collect_submodules("secretstorage")
    hiddenimports += collect_submodules("jeepney")
# CA certificates for HTTPS (see rthooks/ssl_certs.py). Required on macOS and
# Linux, where the bundled OpenSSL cannot find the system certificates.
if sys.platform != "win32":
    try:
        import certifi  # noqa: F401
    except ImportError:
        raise SystemExit("certifi is missing: python -m pip install certifi")
    hiddenimports.append("certifi")
    datas += collect_data_files("certifi")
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
    runtime_hooks=[os.path.join(SPECPATH, "rthooks", "ssl_certs.py")],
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
    sys.path.insert(0, ROOT)
    from codeveil import VERSION

    # BUNDLE inherits `console` from the last EXE in COLLECT (codeveil-cli,
    # console=True) and then writes LSBackgroundOnly=True into Info.plist.
    # macOS never activates a background-only app: the window shows and takes
    # clicks, but every key press goes to the previously active app. So the
    # GUI keys are set explicitly here. The release workflow checks them.
    app = BUNDLE(
        coll,
        name="codeveil.app",
        bundle_identifier="io.github.wsircam.codeveil",
        version=VERSION,
        info_plist={
            "CFBundleExecutable": "codeveil",
            "LSBackgroundOnly": False,
            "LSUIElement": False,
            "NSPrincipalClass": "NSApplication",
            "NSHighResolutionCapable": True,
        },
    )
