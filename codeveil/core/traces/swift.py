"""Swift stack traces: crash report frames, lldb `bt`, the Swift runtime
backtracer, `Fatal error` lines with their source path, and the crash report
header and Binary Images lines that name the app.

Apple and system frames (Foundation, UIKit, libswiftCore.dylib...) stay as
written. In the app's own frames the module, the type, method and label
names and the source file get aliases, as in a Swift block. Addresses,
offsets and line numbers stay. A mangled symbol ($s5MyApp4CartC...) in an
app frame is one word, so it gets one alias as a whole.
"""

from __future__ import annotations

import re

from .base import FIRST_SEGMENTS, TraceContext

# System modules and libraries of Apple platforms seen in traces.
PLATFORM_MODULES = frozenset((
    "Swift", "Foundation", "FoundationEssentials", "FoundationInternationalization",
    "UIKit", "UIKitCore", "SwiftUI", "SwiftUICore", "AppKit", "CoreFoundation",
    "CoreData", "CoreGraphics", "CoreText", "CoreAnimation", "QuartzCore", "Combine",
    "AttributeGraph", "GraphicsServices", "CFNetwork", "Network", "XCTest", "Testing",
    "SwiftData", "Observation", "WebKit", "MapKit", "AVFoundation", "Dispatch",
    "FrontBoardServices", "BaseBoard", "RunningBoardServices", "dyld", "dyld_sim",
    "???", "<unknown>"))
# Words of demangled symbols that are not names.
SYMBOL_WORDS = frozenset((
    "closure", "implicit", "in", "of", "for", "partial", "apply", "thunk", "reabstraction",
    "specialized", "generic", "merged", "protocol", "witness", "conformance", "getter",
    "setter", "modify", "read", "didset", "willset", "init", "deinit", "allocator",
    "unsafeMutableAddressor", "globalinit", "once", "async", "function", "pointer", "resume",
    "await", "suspend", "static", "objc", "nonobjc", "dynamic", "autoclosure", "main",
    "with", "unowned", "to", "inout", "some", "any", "Self", "self", "outlined", "copy",
    "consume", "destroy", "value", "table", "metadata", "accessor", "lazy", "cache",
    "variable", "type", "curried", "default", "argument", "key", "path", "extension",
    "where", "throws", "rethrows", "compiler", "generated", "back", "deployment",
    "distributed", "isolated", "nonisolated", "actor", "sending", "Error", "Never",
    "Swift"))
# Path folders that are not the user's or the project's.
PATH_WORDS = frozenset((
    "Users", "home", "Sources", "Source", "Tests", "Library", "Developer", "private", "var",
    "tmp", "Applications", "Volumes", "DerivedData", "Build", "Products", "Debug",
    "Release", "Xcode", "containers", "Bundle", "Application", "Data", "Containers",
    "CoreSimulator", "Devices", "usr", "lib", "System", "Frameworks", "swift", "app"))

_HEX = r"0x[0-9a-fA-F]+"
# "3   MyApp   0x0000000102f1c3a0 Cart.pay(amount:) + 52 (Cart.swift:42)"
_CRASH_FRAME_RE = re.compile(
    r"^(?P<lead>[ \t]*\d+[ \t]+)(?P<module>[^\s]+)(?P<gap>[ \t]+)(?P<addr>" + _HEX + r")"
    r"(?P<gap2>[ \t]+)(?P<symbol>.+?)"
    r"(?P<offset>[ \t]+\+[ \t]+\d+(?:[ \t]+\((?P<src>[^()\n]*)\))?)?[ \t]*$",
    re.MULTILINE)
# "  * frame #2: 0x0000000100003f20 MyApp`Cart.pay(amount:) at Cart.swift:42:9"
_LLDB_FRAME_RE = re.compile(
    r"^(?P<lead>[ \t*]*frame #\d+:[ \t]+" + _HEX + r"[ \t]+)(?P<module>[^`\s]+)`"
    r"(?P<symbol>.+?)(?:(?P<at>[ \t]+at[ \t]+)(?P<src>\S+))?[ \t]*$",
    re.MULTILINE)
# "1      0x0000000100003f20 Cart.pay(amount:) + 52 in MyApp at /src/Cart.swift:42:9"
_RUNTIME_FRAME_RE = re.compile(
    r"^(?P<lead>[ \t]*\d+[ \t]+(?:\[\w+\][ \t]+)?" + _HEX + r"[ \t]+)(?P<symbol>.+)"
    r"(?P<in>[ \t]+in[ \t]+)(?P<module>\S+)(?:(?P<at>[ \t]+at[ \t]+)(?P<src>\S+))?[ \t]*$",
    re.MULTILINE)
# "0x102f14000 - 0x102f2ffff MyApp arm64  <uuid> /private/var/.../MyApp.app/MyApp"
_IMAGE_RE = re.compile(
    r"^(?P<lead>[ \t]*" + _HEX + r"[ \t]+-[ \t]+" + _HEX + r"[ \t]+\+?)(?P<module>\S+)"
    r"(?P<mid>[ \t]+.*?)(?P<path>/\S+)[ \t]*$",
    re.MULTILINE)
# Crash report header: "Process: MyApp [812]", "Identifier: com.shop.app", "Path: /..."
_HEADER_RE = re.compile(
    r"^(?P<lead>(?:Process|Parent Process|Responsible Process|Identifier|Path)"
    r":[ \t]+)(?P<value>[^\[\n]*?)(?P<rest>[ \t]*(?:\[\d+\])?[ \t]*)$",
    re.MULTILINE)
# A Swift source path in any line: "MyApp/Cart.swift:42", "file MyApp/Cart.swift, line 42".
_SWIFT_PATH_RE = re.compile(r"(?<![\w/.\ue000-\uf8ff-])(?P<path>(?:/|~/)?(?:[\w.-]+/)*[\w-]+\.swift)(?![\w])")
_SYMBOL_WORD_RE = re.compile(_HEX + r"|[A-Za-z_][A-Za-z0-9_]*")
_SOURCE_RE = re.compile(r"^(?P<path>.+?\.swift)(?P<rest>(?::\d+)*)$")
_MODULE_NAME_RE = re.compile(r"^[A-Za-z_][\w-]*$")
_BUNDLE_ID_RE = re.compile(r"^[A-Za-z][\w-]*(?:\.[A-Za-z][\w-]*)+$")


def _is_platform(module: str, ctx: TraceContext) -> bool:
    return (module in PLATFORM_MODULES or (module.startswith("lib") and module.endswith(".dylib"))
            or module.endswith(".framework") or ctx.allowlist.keeps(module))


def _alias_symbol(symbol: str, ctx: TraceContext) -> str:
    """Names of a demangled symbol get aliases; Swift's own words,
    allowlisted names, addresses and numbers stay."""

    def word(match):
        value = match.group(0)
        if value.startswith("0x") or value in SYMBOL_WORDS:
            return value
        return ctx.alias(value, "Cls" if value[:1].isupper() else "fn")

    return _SYMBOL_WORD_RE.sub(word, symbol)


def _alias_path(path: str, ctx: TraceContext) -> str:
    """Folders become pkg aliases (system folders stay), a file stem its
    shape alias, the extension stays."""
    parts = path.split("/")
    out = []
    for position, part in enumerate(parts):
        if not part or part in ("~", ".", "..") or part in PATH_WORDS or part.isdigit():
            out.append(part)
            continue
        if position == len(parts) - 1 or part.endswith((".app", ".framework", ".appex")):
            stem, dot, ext = part.partition(".")
            out.append(ctx.alias(stem) + dot + ext if stem else part)
        else:
            out.append(ctx.alias(part, "pkg"))
    return "/".join(out)


def _alias_source(src: str, ctx: TraceContext) -> str:
    match = _SOURCE_RE.match(src)
    if not match:
        return src
    return _alias_path(match.group("path"), ctx) + match.group("rest")


def _alias_bundle_id(value: str, ctx: TraceContext) -> str:
    if value.startswith("com.apple."):
        return value
    segments = value.split(".")
    return ".".join(s if (i == 0 and s in FIRST_SEGMENTS) else ctx.alias(s, "pkg")
                    for i, s in enumerate(segments))


class SwiftFormat:
    """Swift and Apple platform traces."""

    name = "swift"

    def apply(self, text: str, ctx: TraceContext) -> str:
        protect = ctx.protect

        def module_of(module):
            return module if _is_platform(module, ctx) else ctx.alias(module, "pkg")

        def crash(match):
            module = match.group("module")
            tail = match.group(0)[match.start("addr") - match.start():]
            if _is_platform(module, ctx):
                return match.group("lead") + protect(module + match.group("gap") + tail.rstrip())
            offset = match.group("offset") or ""
            if match.group("src"):
                src_start = match.start("src") - match.start("offset")
                offset = (offset[:src_start] + _alias_source(match.group("src"), ctx)
                          + offset[src_start + len(match.group("src")):])
            shown = (module_of(module) + match.group("gap") + match.group("addr")
                     + match.group("gap2") + _alias_symbol(match.group("symbol"), ctx) + offset)
            return match.group("lead") + protect(shown)

        def lldb(match):
            module = match.group("module")
            if _is_platform(module, ctx):
                return match.group("lead") + protect(match.group(0)[len(match.group("lead")):].rstrip())
            shown = module_of(module) + "`" + _alias_symbol(match.group("symbol"), ctx)
            if match.group("src"):
                shown += match.group("at") + _alias_source(match.group("src"), ctx)
            return match.group("lead") + protect(shown)

        def runtime(match):
            module = match.group("module")
            if _is_platform(module, ctx):
                return match.group("lead") + protect(match.group(0)[len(match.group("lead")):].rstrip())
            shown = (_alias_symbol(match.group("symbol"), ctx) + match.group("in")
                     + module_of(module))
            if match.group("src"):
                shown += match.group("at") + _alias_source(match.group("src"), ctx)
            return match.group("lead") + protect(shown)

        def image(match):
            module = match.group("module")
            if _is_platform(module, ctx) or match.group("path").startswith(("/System/", "/usr/")):
                return match.group(0)
            return (match.group("lead") + protect(module_of(module)) + match.group("mid")
                    + protect(_alias_path(match.group("path"), ctx)))

        def header(match):
            value = match.group("value")
            if not value:
                return match.group(0)
            if value.startswith("/"):
                shown = _alias_path(value, ctx)
            elif _BUNDLE_ID_RE.match(value):
                shown = _alias_bundle_id(value, ctx)
            elif _MODULE_NAME_RE.match(value):
                shown = module_of(value)
            else:
                return match.group(0)
            return match.group("lead") + protect(shown) + match.group("rest")

        def path(match):
            return protect(_alias_path(match.group("path"), ctx))

        if "0x" in text:
            text = _CRASH_FRAME_RE.sub(crash, text)
            text = _LLDB_FRAME_RE.sub(lldb, text)
            text = _RUNTIME_FRAME_RE.sub(runtime, text)
            text = _IMAGE_RE.sub(image, text)
        text = _HEADER_RE.sub(header, text)
        if ".swift" in text:
            text = _SWIFT_PATH_RE.sub(path, text)
        return text
