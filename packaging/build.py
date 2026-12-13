"""Local release build for codeveil (stdlib only).

Usage (from anywhere):  python packaging/build.py [--skip-installer]

Produces, in dist/release/:
  Windows: codeveil-<version>-windows-x64.zip and, if Inno Setup is found,
           codeveil-<version>-windows-x64-setup.exe
  macOS:   codeveil-<version>-macos-<arm64|x86_64>.dmg (macOS builds must run on a Mac; they contain codeveil.app)
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import platform
import shutil
import subprocess
import time
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / "packaging"
DIST = ROOT / "dist"
BUILD = ROOT / "build"
RELEASE = DIST / "release"

sys.path.insert(0, str(ROOT))
from codeveil import VERSION  # noqa: E402


def run(cmd, **kwargs):
    print("+ " + " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kwargs)


def check_pyinstaller() -> None:
    if importlib.util.find_spec("PyInstaller") is None:
        sys.exit(
            "PyInstaller is not installed. Install it with:\n"
            "    python -m pip install pyinstaller"
        )


def build_binary() -> Path:
    run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--distpath", DIST, "--workpath", BUILD, PACKAGING / "codeveil.spec"],
        cwd=ROOT,
    )
    exe = DIST / "codeveil" / ("codeveil-cli.exe" if os.name == "nt" else "codeveil-cli")
    if not exe.exists():
        sys.exit("PyInstaller finished but %s was not produced." % exe)
    return exe


def find_iscc():
    found = shutil.which("iscc")
    if found:
        return found
    candidates = []
    for var in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if not base:
            continue
        candidates.append(Path(base) / "Inno Setup 6" / "ISCC.exe")
        candidates.append(Path(base) / "Programs" / "Inno Setup 6" / "ISCC.exe")
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def build_windows(exe: Path, skip_installer: bool) -> None:
    folder = DIST / "codeveil"
    zip_path = RELEASE / ("codeveil-%s-windows-x64.zip" % VERSION)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, Path("codeveil") / path.relative_to(folder))
    print("Wrote", zip_path)
    if skip_installer:
        print("Skipping the installer (--skip-installer).")
        return
    iscc = find_iscc()
    if not iscc:
        print("Inno Setup (iscc) not found: only the zip was produced. "
              "Install Inno Setup 6 to build the installer.")
        return
    run([iscc, "/DAppVersion=" + VERSION, PACKAGING / "windows" / "codeveil.iss"], cwd=ROOT)


def build_macos(exe: Path) -> None:
    arch = platform.machine().lower()
    arch = "arm64" if arch in ("arm64", "aarch64") else "x86_64"
    staging = BUILD / "dmg"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    shutil.copytree(DIST / "codeveil.app", staging / "codeveil.app", symlinks=True)
    shutil.copy2(PACKAGING / "macos" / "README.txt", staging / "README.txt")
    dmg = RELEASE / ("codeveil-%s-macos-%s.dmg" % (VERSION, arch))
    if dmg.exists():
        dmg.unlink()
    cmd = ["hdiutil", "create", "-volname", "codeveil", "-srcfolder", staging,
           "-ov", "-format", "UDZO", dmg]
    # hdiutil fails now and then with "Resource busy" while macOS still scans
    # the fresh bundle (seen on CI runners): wait and try again.
    for attempt in range(1, 6):
        try:
            run(cmd)
            break
        except subprocess.CalledProcessError:
            if attempt == 5:
                raise
            print("hdiutil failed (attempt %d of 5), retrying" % attempt, flush=True)
            time.sleep(10 * attempt)
    print("Wrote", dmg)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build codeveil release binaries.")
    parser.add_argument("--skip-installer", action="store_true",
                        help="Windows: skip the Inno Setup installer.")
    args = parser.parse_args()

    check_pyinstaller()
    if RELEASE.exists():
        shutil.rmtree(RELEASE)
    RELEASE.mkdir(parents=True)
    exe = build_binary()
    system = platform.system()
    if system == "Windows":
        build_windows(exe, args.skip_installer)
    elif system == "Darwin":
        build_macos(exe)
    else:
        target = RELEASE / ("codeveil-%s-linux-%s" % (VERSION, platform.machine()))
        shutil.make_archive(str(target), "gztar", DIST, "codeveil")
        print("No installer for this platform; wrote a tar.gz to", target)
    print("Done. Output in", RELEASE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
