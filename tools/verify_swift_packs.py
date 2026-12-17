"""Developer tool (macOS only): checks the Swift library packs against the SDK.

For each Swift pack (codeveil/data/libs) it reads the public interface that
Xcode ships for the pack's modules: the .swiftinterface files of the
modules and, for Objective-C frameworks such as XCTest, their headers. It
reports the pack names that the interface does not declare. A name counts
as declared when it is a type, protocol, macro, function, property, enum
case, associated type or argument label of a public declaration.

    python3 tools/verify_swift_packs.py                 # the selected Xcode
    python3 tools/verify_swift_packs.py --all-xcodes    # every /Applications/Xcode*.app
    python3 tools/verify_swift_packs.py --check         # exit 1 on a missing name

The version is the Xcode version (xcodebuild -version), which is what the
@verified header of a Swift pack records. This is not part of the shipped
package.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from codeveil.languages import libraries  # noqa: E402

# The modules whose interface counts for each pack: the module the pack
# turns on with, then the modules its names come from.
MODULES = {
    "observation": ("Observation",),
    "regexbuilder": ("RegexBuilder", "_StringProcessing"),
    "swift-testing": ("Testing",),
    "swiftdata": ("SwiftData", "_SwiftData_SwiftUI", "Foundation"),
    "synchronization": ("Synchronization",),
    "xctest": ("XCTest", "XCUIAutomation"),
}

IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
SWIFT_DECL_RE = re.compile(
    r"\b(?:class|struct|enum|protocol|actor|typealias|func|var|let|case|macro"
    r"|associatedtype|init|subscript)\s+`?(" + IDENT + r")`?")
# Argument labels: "(label name: Type" or ", label: Type".
LABEL_RE = re.compile(r"[(,]\s*`?(" + IDENT + r")`?(?:\s+`?" + IDENT + r"`?)?\s*:")
CASE_LIST_RE = re.compile(r"\bcase\s+([^}\n]+)")
# A method whose name ends with the type of its first parameter loses that
# word in Swift ("omit needless words"): measureBlock:(void (^)(void))
# is measure(_:), appendString:(NSString *) is append(_:).
OBJC_SELECTOR_RE = re.compile(
    r"^\s*[-+]\s*\([^)]*\)\s*(" + IDENT + r")([A-Z][a-z]+):\s*\(([^)]*\)?[^)]*)\)")
OBJC_RE = (
    re.compile(r"@(?:interface|protocol|class)\s+(" + IDENT + r")"),
    re.compile(r"^\s*[-+]\s*\([^)]*\)\s*(" + IDENT + r")"),
    re.compile(r"@property\s*(?:\([^)]*\))?[^;]*?\b(" + IDENT + r")\s*(?:\w+\([^)]*\)\s*)*;"),
    re.compile(r"^\s*#define\s+(" + IDENT + r")"),
    # Names that Swift sees instead of the Objective-C ones.
    re.compile(r"NS_SWIFT_NAME\(\s*(?:" + IDENT + r"\.)?(" + IDENT + r")"),
    re.compile(r"\bgetter\s*=\s*(" + IDENT + r")"),
)


def run(command, env=None) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True, env=env).stdout


def xcode_version(env) -> str:
    """"16.4" from "Xcode 16.4"."""
    first = run(["xcodebuild", "-version"], env).splitlines()[0]
    return first.split()[-1]


def search_roots(env) -> list:
    developer = run(["xcode-select", "-p"], env).strip() if "DEVELOPER_DIR" not in env else (
        env["DEVELOPER_DIR"])
    sdk = run(["xcrun", "--sdk", "macosx", "--show-sdk-path"], env).strip()
    swift = run(["xcrun", "-f", "swift"], env).strip()
    toolchain_lib = os.path.normpath(os.path.join(os.path.dirname(swift), "..", "lib", "swift"))
    platform = os.path.join(developer, "Platforms", "MacOSX.platform", "Developer")
    return [sdk, toolchain_lib, platform]


def interface_files(module: str, roots) -> list:
    """One .swiftinterface per module (arm64 preferred) and its headers."""
    found = []
    for root in roots:
        interfaces = sorted(glob.glob(
            os.path.join(root, "**", module + ".swiftmodule", "*.swiftinterface"), recursive=True))
        interfaces = [path for path in interfaces if not path.endswith(".private.swiftinterface")]
        if interfaces:
            preferred = [path for path in interfaces if "arm64" in os.path.basename(path)]
            found.append((preferred or interfaces)[0])
        found.extend(glob.glob(
            os.path.join(root, "**", module + ".framework", "Headers", "*.h"), recursive=True))
        if found:
            break
    return found


def declared_names(paths) -> set:
    names = set()
    for path in paths:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        if path.endswith(".h"):
            for line in text.splitlines():
                for regex in OBJC_RE:
                    names.update(regex.findall(line))
                match = OBJC_SELECTOR_RE.match(line)
                if match:
                    stem, word, param = match.groups()
                    if word in param or (word == "Block" and "^" in param):
                        names.add(stem)
            continue
        names.update(SWIFT_DECL_RE.findall(text))
        for line in text.splitlines():
            if re.search(r"\b(?:func|init|subscript|macro|case)\b", line):
                names.update(LABEL_RE.findall(line))
            for match in CASE_LIST_RE.finditer(line):
                for part in match.group(1).split(","):
                    head = re.match(r"\s*`?(" + IDENT + r")", part)
                    if head:
                        names.add(head.group(1))
    return names


def check(env) -> dict:
    roots = search_roots(env)
    packs = {pack.id: pack for pack in libraries.builtin_packs()}
    report = {"xcode": xcode_version(env), "packs": {}}
    for pack_id, modules in sorted(MODULES.items()):
        paths = []
        for module in modules:
            paths.extend(interface_files(module, roots))
        declared = declared_names(paths)
        # The module names themselves (import SwiftData) are declared by
        # the module, not inside it.
        declared.update(packs[pack_id].modules)
        missing = sorted(name for name in packs[pack_id].names if name not in declared)
        report["packs"][pack_id] = {"files": len(paths), "missing": missing}
    return report


def xcode_envs(all_xcodes: bool) -> list:
    if not all_xcodes:
        return [dict(os.environ)]
    envs = []
    for app in sorted(glob.glob("/Applications/Xcode*.app")):
        if os.path.islink(app):
            continue
        env = dict(os.environ)
        env["DEVELOPER_DIR"] = os.path.join(app, "Contents", "Developer")
        envs.append(env)
    return envs


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--all-xcodes", action="store_true")
    parser.add_argument("--check", action="store_true", help="exit 1 on a missing name")
    parser.add_argument("--json", help="write the report to this file")
    args = parser.parse_args(argv)
    reports = []
    failed = False
    for env in xcode_envs(args.all_xcodes):
        try:
            report = check(env)
        except (subprocess.CalledProcessError, OSError) as error:
            print("skipped one Xcode: %s" % error, file=sys.stderr)
            continue
        reports.append(report)
        print("Xcode %s" % report["xcode"])
        for pack_id, result in report["packs"].items():
            print("  %s: %d files, missing %d: %s" % (
                pack_id, result["files"], len(result["missing"]),
                " ".join(result["missing"]) or "-"))
            failed = failed or bool(result["missing"]) or not result["files"]
    if args.json:
        with open(args.json, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(reports, handle, indent=2)
    return 1 if args.check and (failed or not reports) else 0


if __name__ == "__main__":
    sys.exit(main())
