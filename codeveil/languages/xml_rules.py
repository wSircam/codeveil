"""Android XML rules: what is kept and what is obfuscated.

The rules are pure functions over a "sink" that does the map work: the
obfuscating one (xml_obfuscate.Obfuscator) returns aliases and the
scanning one (xml.Scanner) returns the same name and records it. That
way the pre-scan, the leaks and the obfuscation decide exactly the same.

Sink methods: resource(res_type, name), ident(name, kind),
package(name), string(body), comment(text), plugin_value(attribute,
body), keeps_package(path) and first_segments (first path segment that
is kept: com, org, ...).
"""

from __future__ import annotations

import re

from ..android import data, resources

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
REF_RE = re.compile(
    r"^@(\+?)(\*?)(?:([A-Za-z_][\w.]*):)?([a-z]+)/([A-Za-z_][A-Za-z0-9_.]*)$"
)
ATTR_REF_RE = re.compile(r"^\?(\*?)(?:([A-Za-z_][\w.]*):)?(attr/)?([A-Za-z_]\w*)$")
CLASS_RE = re.compile(r"^\.?[A-Za-z_]\w*(?:[.$][A-Za-z_]\w*)*$")
NUM_RE = re.compile(
    r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?(?:dp|dip|sp|px|pt|mm|in|%p|%|f)?$"
)
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{3,8}$")
RATIO_RE = re.compile(r"^(?:[HWhw],)?\s*\d+(?:\.\d+)?:\d+(?:\.\d+)?$")

# Namespace URLs that are kept (and that the leak scan exempts).
NS_URLS = frozenset((
    "http://schemas.android.com/apk/res/android",
    "http://schemas.android.com/apk/res-auto",
    "http://schemas.android.com/tools",
))
KNOWN_NS = frozenset(("android", "app", "tools"))
FRAMEWORK_NS = frozenset(("android", "tools"))
# Attributes whose value is a class (same Cls and pkg as in Kotlin).
CLASS_ATTRIBUTES = frozenset((
    "tools:context", "class", "android:name", "app:layoutManager",
    "app:layout_behavior", "android:targetClass", "app:actionViewClass",
    "app:actionProviderClass", "android:fragment", "app:argType",
))
# Tag of a values file -> resource type of its name="".
TAG_TYPE = {
    "string": "string", "color": "color", "dimen": "dimen",
    "style": "style", "integer": "integer", "bool": "bool",
    "plurals": "plurals", "string-array": "array", "integer-array": "array",
    "array": "array", "attr": "attr", "declare-styleable": "styleable",
    "drawable": "drawable", "fraction": "fraction",
}


def has_alnum(text: str) -> bool:
    return any(char.isalnum() for char in text)


def resource(res_type: str, name: str, sink) -> str:
    """Obfuscated resource name if appropriate (same decision as
    R.<type>.<name>: data.should_obfuscate)."""
    if not data.should_obfuscate(res_type, name):
        return name
    if "." in name and res_type != "style":
        return name
    return sink.resource(res_type, name)


def is_technical(body: str) -> bool:
    """Technical value that is kept: numbers, dimensions, colors, ratios
    and words from values.txt joined by | , or - (center_vertical|start)."""
    text = body.strip()
    if NUM_RE.match(text) or COLOR_RE.match(text) or RATIO_RE.match(text):
        return True
    words = data.values()
    parts = [part.strip() for part in re.split(r"[|,]", text)]
    if not any(parts):
        return False
    for part in parts:
        if not part or NUM_RE.match(part) or COLOR_RE.match(part):
            continue
        if not all(word in words for word in part.split("-")):
            return False
    return True


def class_path(value: str, sink) -> str:
    """Class with a package (com.x.ui.View, .cart.CartActivity): the same
    as a Kotlin import. The allowed first segment stays, the middle ones
    are pkg and the class (last one or next to $) is a normal IDENT."""
    relative = value.startswith(".")
    path = value[1:] if relative else value
    if not relative and sink.keeps_package(path):
        return value
    parts = re.split(r"([.$])", path)
    names, separators = parts[0::2], parts[1::2]
    out = []
    for index, name in enumerate(names):
        is_class = (
            index == len(names) - 1
            or separators[index] == "$"
            or (index > 0 and separators[index - 1] == "$")
        )
        if is_class:
            out.append(sink.ident(name, "Cls"))
        elif index == 0 and not relative and name in sink.first_segments:
            out.append(name)
        else:
            out.append(sink.package(name))
        if index < len(separators):
            out.append(separators[index])
    return ("." if relative else "") + "".join(out)


def _package_path(path: str, sink) -> str:
    """Package of a reference @com.x:type/name."""
    if sink.keeps_package(path + ".R"):
        return path
    parts = path.split(".")
    out = []
    for index, name in enumerate(parts):
        if index == 0 and name in sink.first_segments:
            out.append(name)
        else:
            out.append(sink.package(name))
    return ".".join(out)


def reference(body: str, sink):
    """@[+][package:]type/name and ?[package:][attr/]name; None if it is not one."""
    found = REF_RE.match(body)
    if found is not None:
        plus, star, package, res_type, name = found.groups()
        if res_type not in resources.TYPES:
            return None
        if package == "android":
            return body
        prefix = _package_path(package, sink) + ":" if package else ""
        return "@%s%s%s%s/%s" % (plus, star, prefix, res_type, resource(res_type, name, sink))
    found = ATTR_REF_RE.match(body)
    if found is None:
        return None
    star, package, attr, name = found.groups()
    if package == "android":
        return body
    prefix = _package_path(package, sink) + ":" if package else ""
    return "?%s%s%s%s" % (star, prefix, attr or "", resource("attr", name, sink))


def attribute_name(name: str, sink) -> str:
    """Name of an attribute: android: and tools: stay; an unknown app: (or
    another namespace) is obfuscated as an attr resource."""
    namespace, _, local = name.rpartition(":")
    if not IDENT_RE.match(local):
        return name
    if namespace == "xmlns":
        return name if local in KNOWN_NS else "xmlns:" + sink.package(local)
    if namespace in FRAMEWORK_NS:
        return name
    if not namespace:
        if local in data.attributes() or resources.is_new(local):
            return name
        return sink.ident(local, "prop")
    if not IDENT_RE.match(namespace):
        return name
    out_namespace = namespace if namespace in KNOWN_NS else sink.package(namespace)
    if local.startswith("layout_"):
        return out_namespace + ":" + local
    return out_namespace + ":" + resource("attr", local, sink)


def tag_name(name: str, sink) -> str:
    """Tag: without a dot it belongs to the framework (TextView, include,
    merge); with a dot it is a class (androidx.x.View or com.x.ui.CustomView)."""
    if "." not in name or not CLASS_RE.match(name):
        return name
    return class_path(name, sink)


def _name_in_values(body, tag, parent, attributes, sink):
    """name="..." of a values file (<string name>, <item type>)."""
    if tag == "item":
        res_type = attributes.get("type")
        if res_type in resources.TYPES and resources.is_name(body):
            return resource(res_type, body, sink)
        if parent == "style":
            return attribute_name(body, sink) if ":" in body else resource("attr", body, sink)
        return None
    res_type = TAG_TYPE.get(tag)
    if res_type is None or not resources.is_name(body):
        return None
    if res_type == "attr" and ":" in body:
        return body
    return resource(res_type, body, sink)


def _special(body, attribute, tag, parent, attributes, sink):
    """Values that depend on the attribute; None if it does not apply."""
    if attribute.startswith("xmlns:") or attribute == "xmlns":
        return body if body in NS_URLS else sink.string(body)
    if attribute in CLASS_ATTRIBUTES and CLASS_RE.match(body):
        return class_path(body, sink)
    if attribute == "android:onClick" and IDENT_RE.match(body):
        return sink.ident(body, "fn")
    if attribute == "name":
        return _name_in_values(body, tag, parent, attributes, sink)
    if attribute == "parent" and tag == "style" and resources.is_name(body):
        return resource("style", body, sink)
    return None


def value(body, attribute, tag, parent, attributes, sink) -> str:
    """Value of an attribute (namespaced attribute) or text between tags
    (attribute None), already obfuscated and without quotes."""
    if not has_alnum(body):
        return body
    done = sink.plugin_value(attribute, body)
    if done is not None:
        return done
    if attribute is not None:
        done = _special(body, attribute, tag, parent, attributes, sink)
        if done is not None:
            return done
    if body in ("@null", "@empty"):
        return body
    if body[:1] in "@?":
        done = reference(body, sink)
        if done is not None:
            return done
    if is_technical(body):
        return body
    return sink.string(body)
