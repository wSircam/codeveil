"""Obfuscation of an Android XML block.

The Obfuscator sink does the map work for the xml_rules rules: resources
-> res_<type>_<n>, classes and methods -> the same Cls/fn as in Kotlin,
package segments -> pkgN, text -> STR_n (with the same double-quoted
literal as a Kotlin string, so "Hello" has a single alias on both
sides). Comments are removed except those starting with the marker
(<!--@ai ... -->), which are processed as prose.

The file name of a layout (activity_cart.xml) is obfuscated with the
alias of the resource (res_layout_2.xml), the same one as R.layout.
"""

from __future__ import annotations

from ..android.resources import STANDARD_FILES
from ..core.obfuscate import SENTINEL, _clean_sentinels
from ..core.textproc import transform_prose
from . import xml_traversal
from .xml_rules import IDENT_RE

# Root tag -> resource type of the file (the folder does not travel).
ROOT_TYPE = {
    "menu": "menu", "navigation": "navigation", "selector": "drawable",
    "shape": "drawable", "vector": "drawable", "layer-list": "drawable",
    "ripple": "drawable", "animated-vector": "drawable", "inset": "drawable",
    "bitmap": "drawable", "level-list": "drawable", "transition": "drawable",
    "animated-selector": "drawable", "clip": "drawable", "scale": "drawable",
    "rotate": "drawable", "nine-patch": "drawable", "adaptive-icon": "mipmap",
    "font-family": "font", "set": "anim", "objectAnimator": "animator",
    "PreferenceScreen": "xml", "paths": "xml", "MotionScene": "xml",
    "network-security-config": "xml",
}
MANIFEST = "androidmanifest.xml"


class Obfuscator:
    """Sink that obfuscates with the chat map."""

    def __init__(self, ctx, language):
        self.ctx = ctx
        self.first_segments = language.first_segments

    def keeps_package(self, path: str) -> bool:
        return self.ctx.allowlist.keeps_package(path)

    def resource(self, res_type: str, name: str) -> str:
        return self.ctx.resource(res_type, name)

    def ident(self, name: str, kind: str) -> str:
        if self.ctx.allowlist.keeps(name):
            return name
        entry = self.ctx.symbols.get(name)
        return self.ctx.mapping.ensure_symbol(name, entry[1] if entry else kind)

    def package(self, name: str) -> str:
        return self.ctx.mapping.ensure_symbol(name, "pkg")

    def string(self, body: str) -> str:
        self.ctx.report.strings_total += 1
        return self.ctx.mapping.ensure_string('"%s"' % body)

    def comment(self, text: str) -> str:
        prefix = "<!--" + self.ctx.options.comment_marker
        if not text.startswith(prefix):
            return SENTINEL
        body = text[len(prefix):]
        closing = "-->" if body.endswith("-->") else ""
        if closing:
            body = body[:-3]
        ctx = self.ctx
        return prefix + transform_prose(
            body, ctx.mapping, ctx.allowlist, ctx.options, ctx.report
        ) + closing

    def plugin_value(self, attribute, body):
        for plugin in self.ctx.plugins:
            done = plugin.obfuscate_xml_value(attribute, body, self.ctx)
            if done is not None:
                return done
        return None


def obfuscate(tokens, ctx, language) -> str:
    """Obfuscated text of an XML block."""
    text = xml_traversal.traverse(tokens, Obfuscator(ctx, language))
    return _clean_sentinels(text)


def file_type(tokens):
    """Resource type of the file according to its root; None if it is a values file."""
    root = xml_traversal.root(tokens)
    if root == "resources":
        return None
    return ROOT_TYPE.get(root, "layout")


def obfuscate_name(filename: str, tokens, ctx):
    """Obfuscated file name of an XML block."""
    index = filename.rfind(".")
    stem, ext = (filename[:index], filename[index:]) if index > 0 else (filename, ".xml")
    if filename.lower() == MANIFEST or stem.startswith("NEW_"):
        return filename
    res_type = file_type(tokens)
    if res_type is None and stem in STANDARD_FILES:
        return filename
    if res_type is None or not IDENT_RE.match(stem):
        obfuscated = ctx.mapping.next_file_alias() + ext
    else:
        obfuscated = ctx.resource(res_type, stem) + ext
    return ctx.mapping.ensure_file(filename, obfuscated)
