"""Fictional and reproducible Kotlin corpus to measure performance.

Generates N files with a fixed seed: an invented domain (pet shop), few
unique names repeated many times, plus library names that the allowlist
leaves unobfuscated. It uses no real code.
"""

from __future__ import annotations

import random

BASES = (
    "Pet", "Breed", "Owner", "Appointment", "Vaccine", "Shop", "Order", "Invoice",
    "Customer", "Food", "Toy", "Cage", "Collar", "Vet", "Shift",
    "Prescription", "Weight", "Age", "History", "Report",
)
PARTS = (
    "List", "Search", "Save", "Delete", "Load", "Validate", "Calculate",
    "Send", "Filter", "Sort", "Count", "Map", "Open", "Close",
    "Measure", "Weigh", "Sell", "Reserve",
)
LAYERS = ("Service", "Repository", "Model", "View", "Manager", "Adapter")
LIBRARY = (
    "println", "listOf", "mapOf", "String", "Int", "Long", "Boolean", "List",
    "Map", "filter", "map", "forEach", "size", "isEmpty", "toString", "let",
    "also", "apply", "first", "sum",
)


def _names(rng, class_count, fn_count, prop_count):
    """Three pools of unique names (classes, functions, properties)."""
    classes = [base + layer for base in BASES for layer in LAYERS]
    funs = [part.lower() + base for part in PARTS for base in BASES]
    props = [base[:1].lower() + base[1:] + part for base in BASES for part in PARTS]
    rng.shuffle(classes)
    rng.shuffle(funs)
    rng.shuffle(props)
    return classes[:class_count], funs[:fn_count], props[:prop_count]


def _body_line(rng, funs, props, classes) -> str:
    """A function body line with names from the pool and from the library."""
    prop = rng.choice(props)
    fun = rng.choice(funs)
    cls = rng.choice(classes)
    lib = rng.choice(LIBRARY)
    number = rng.randint(1, 99)
    templates = (
        "val %s = %s(%s.%s(), %d)" % (prop, fun, prop, lib, number),
        'println(%s.%s() + "%s ready")' % (prop, fun, prop),
        "return %s(%s).%s { it -> %s }" % (cls, prop, lib, fun),
        "if (%s.%s()) %s(%s) else %s()" % (prop, lib, fun, prop, fun),
        "// note about %s and %s" % (prop, fun),
        'val %s: %s = %s.%s("key%d")' % (prop, cls, cls, fun, number),
    )
    return "        " + rng.choice(templates)


def _class(rng, name, funs, props, classes) -> str:
    """A class with properties and functions."""
    lines = ["class %s(private val %s: %s) {" % (
        name, rng.choice(props), rng.choice(classes))]
    for _ in range(4):
        lines.append('    val %s: String = "value%d"' % (
            rng.choice(props), rng.randint(1, 50)))
    for _ in range(6):
        lines.append("    fun %s(%s: Int): Int {" % (
            rng.choice(funs), rng.choice(props)))
        for _ in range(6):
            lines.append(_body_line(rng, funs, props, classes))
        lines.append("        return %d" % rng.randint(0, 9))
        lines.append("    }")
    lines.append("}")
    return "\n".join(lines)


def generate(files=30, target_bytes=350000, symbols=300, seed=12345):
    """Returns [(file_name, code)] with a total size close to the target."""
    rng = random.Random(seed)
    classes, funs, props = _names(rng, symbols // 6, symbols // 3, symbols // 2)
    per_file = target_bytes // files
    result = []
    for number in range(files):
        name = classes[number % len(classes)]
        parts = ["package com.shop.pets.module%d\n" % (number % 5)]
        parts.append("import java.util.Date\n")
        while sum(len(p) + 1 for p in parts) < per_file:
            cls = classes[rng.randrange(len(classes))]
            parts.append(_class(rng, cls, funs, props, classes))
        result.append(("%s%d.kt" % (name, number), "\n".join(parts) + "\n"))
    return result
