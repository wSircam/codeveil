"""JVM stack traces (Java, Kotlin, Android) and qualified names in prose."""

from __future__ import annotations

import re

from .base import FIRST_SEGMENTS, TraceContext, shape_kind

# Platform prefixes, frame and qualified-name patterns.
# Platform packages stay as written even when no block of their language is
# in the send (a trace pasted alone): the AI needs java.lang.Double.parseDouble.
_PLATFORM_PREFIXES = (
    "java.", "javax.", "jdk.", "sun.", "com.sun.", "android.", "androidx.",
    "com.android.", "dalvik.", "libcore.", "kotlin.", "kotlinx.", "org.jetbrains.",
    "com.google.", "com.squareup.", "okhttp3.", "okio.", "retrofit2.", "io.reactivex.",
    "org.junit.", "junit.", "org.mockito.")
# "	at module/pkg.Class$Inner.method(File.kt:12)" (also Unknown Source, Native Method).
_FRAME_RE = re.compile(
    r"^(?P<lead>[ \t>]*at[ \t]+)(?:(?P<module>[A-Za-z_][\w.@-]*)/)?"
    r"(?P<route>[A-Za-z_$][\w$]*(?:\.[A-Za-z_$<][\w$<>-]*)+)"
    r"\((?P<src>[^()\n]*)\)", re.MULTILINE)
# A qualified name with at least one class segment: java.lang.NumberFormatException,
# com.shop.cart.Cart (not a host: some segment after the first is capitalized).
_QUALIFIED_RE = re.compile(
    r"(?<![\w.$/@-])(?P<route>[a-z_][\w$]*(?:\.[A-Za-z_$][\w$]*)+)(?![\w$(])")
# Android logcat line prefixes, in front of the frames of a crash:
# "E/AndroidRuntime( 1234): ", "12-17 10:00:00.123  1234  1234 E AndroidRuntime: "
# and Android Studio's "2026-12-17 10:00:00.123  1234-1234  AndroidRuntime  com.shop.app  E  ".
_LOGCAT_RE = re.compile(
    r"^(?P<prefix>"
    r"[VDIWEFA]/[\w.$-]+\([ \t]*\d+\):[ \t]?"
    r"|(?:\d{4}-)?\d{2}-\d{2}[ \t]+\d{2}:\d{2}:\d{2}\.\d{3}[ \t]+\d+(?:-\d+|[ \t]+\d+)?[ \t]+"
    r"(?:[VDIWEFA][ \t]+[\w.$-]+[ \t]*:[ \t]?"
    r"|(?P<tag>[\w.$-]+)[ \t]+(?P<app>[a-z][\w]*(?:\.[\w]+)+(?::[\w.-]+)?|pid-\d+)[ \t]+[VDIWEFA][ \t]+)"
    r")(?P<rest>.*)$",
    re.MULTILINE)
# "Process: com.shop.app, PID: 1234" (the app id names the project).
_PROCESS_RE = re.compile(
    r"^(?P<lead>[ \t]*Process:[ \t]+)(?P<app>[a-z][\w]*(?:\.[\w]+)+)(?P<proc>:[\w.-]+)?"
    r"(?P<rest>,[ \t]*PID:)", re.MULTILINE)
_SOURCE_RE = re.compile(r"^(?P<stem>[A-Za-z_$][\w$]*)(?P<ext>\.[A-Za-z]+)(?P<rest>(?::\d+)?)$")


def _is_platform(route: str, allowlist) -> bool:
    candidate = route + "."
    return candidate.startswith(_PLATFORM_PREFIXES) or allowlist.keeps_package(route)


def _alias_name(part: str, kind: str, mapping, allowlist) -> str:
    """One name of a frame: kept by the allowlist, else its alias ($-parts
    such as Outer$1 or lambda$onClick$0 one by one)."""
    if "$" in part:
        return "$".join(_alias_name(p, kind, mapping, allowlist) if p else p
                        for p in part.split("$"))
    if (not part or part.isdigit() or part in ("<init>", "<clinit>", "lambda", "access")
            or allowlist.keeps(part)):
        return part
    if mapping.is_alias(part):
        return part
    return mapping.ensure_symbol(part, kind if kind != "shape" else shape_kind(part))


def _alias_route(route: str, mapping, allowlist, method: bool) -> str:
    """A project route: package segments become pkg aliases (a known first
    segment stays), the class and an optional trailing method their aliases,
    as in a code block."""
    segments = route.split(".")
    out = []
    seen_class = False
    for position, segment in enumerate(segments):
        last = position == len(segments) - 1
        if not seen_class and segment[:1].islower() and not (method and last):
            if position == 0 and segment in FIRST_SEGMENTS:
                out.append(segment)
            elif mapping.is_alias(segment):
                out.append(segment)
            else:
                out.append(mapping.ensure_symbol(segment, "pkg"))
            continue
        if segment[:1].isupper() or segment[:1] == "$":
            seen_class = True
            out.append(_alias_name(segment, "shape", mapping, allowlist))
        else:
            out.append(_alias_name(segment, "fn", mapping, allowlist))
    return ".".join(out)


class JvmFormat:
    """Java, Kotlin and Android traces (Throwable.printStackTrace), also
    as logcat lines."""

    name = "jvm"

    def apply(self, text: str, ctx: TraceContext) -> str:
        """Stack frames and qualified names: platform routes (java.lang...,
        android.view...) are protected from the word pass as written; project
        routes (com.shop.Cart.pay, its source file Cart.kt) get the aliases of
        the code blocks, so the project package does not travel in a trace.
        Line numbers stay."""

        mapping, allowlist, protect = ctx.mapping, ctx.allowlist, ctx.protect

        def frame(match):
            route = match.group("route")
            lead = match.group("lead") + ((match.group("module") + "/") if match.group("module") else "")
            src = match.group("src")
            if _is_platform(route, allowlist):
                return lead + protect(route + "(" + src + ")")
            shown = _alias_route(route, mapping, allowlist, method=True)
            source = _SOURCE_RE.match(src)
            if source:
                stem = source.group("stem")
                stem_alias = _alias_name(stem, "shape", mapping, allowlist)
                src = stem_alias + source.group("ext") + source.group("rest")
            return lead + protect(shown + "(" + src + ")")

        def qualified(match):
            route = match.group("route")
            segments = route.split(".")
            if len(segments) < 2 or not any(s[:1].isupper() for s in segments[1:]):
                return route
            if _is_platform(route, allowlist):
                return protect(route)
            if segments[0] not in FIRST_SEGMENTS and not any(
                    mapping.alias_of(s) for s in segments if s[:1].islower()):
                return route
            return protect(_alias_route(route, mapping, allowlist, method=False))

        def app_id(app):
            route, colon, process = app.partition(":")
            if _is_platform(route, allowlist):
                return app
            shown = _alias_route(route, mapping, allowlist, method=False)
            return shown + colon + (_alias_name(process, "pkg", mapping, allowlist) if process else "")

        def process_line(match):
            app = match.group("app") + (match.group("proc") or "")
            return match.group("lead") + protect(app_id(app)) + match.group("rest")

        def body(part):
            part = _PROCESS_RE.sub(process_line, part)
            part = _FRAME_RE.sub(frame, part)
            return _QUALIFIED_RE.sub(qualified, part)

        def logcat(match):
            prefix = match.group("prefix")
            app = match.group("app")
            if app and not app.startswith("pid-"):
                start = match.start("app") - match.start("prefix")
                prefix = prefix[:start] + app_id(app) + prefix[start + len(app):]
            return protect(prefix) + body(match.group("rest"))

        text = _LOGCAT_RE.sub(logcat, text)
        return body(text)
