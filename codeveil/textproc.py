"""Reemplazo de palabras en prosa: prompt y comentarios conservados (04 E).

transform_prose procesa texto en lenguaje natural (el prompt del humano y
los comentarios que empiezan con el marcador). A diferencia del codigo,
aqui SI se usa regex con limites de palabra (02, regla 3): la prosa no es
codigo y el lexer no aplica.

Reglas (04 E):
1. Los tramos entre backticks simples marcan palabras "en backticks".
2. Terminos sensibles, ANTES del paso de palabras: reemplazo sin
   distinguir mayusculas por TERM_n, primero los terminos mas largos. Un
   termino con largo < 3 o con forma de alias es un error y no se aplica.
   Asi un termino CamelCase (p.ej. un nombre de empresa) queda como TERM_n
   y no como Cls_n; los TERM_n ya tienen forma de alias y el paso de
   palabras no los reprocesa.
3. Cada palabra [A-Za-z_][A-Za-z0-9_]* se decide asi:
   - Si ya es un alias (Cls1, STR_3, TERM_1, ...) no se reprocesa.
   - keeps(w) -> se deja (incluye NEW_ y allowlist).
   - Si esta en el mapa: se reemplaza por su alias si empieza con
     mayuscula, o tiene forma de identificador, o esta en backticks, o va
     seguida de "("; si no (palabra en minuscula que tambien es palabra
     comun), se deja y se agrega a plain_words_matching.
   - Si no esta en el mapa pero tiene forma de identificador, o esta en
     backticks con largo >= 3: se agrega al mapa (kind por forma), se
     reemplaza y se agrega a new_in_prompt.
   - Cualquier otra palabra: se deja.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
BACKTICK_RE = re.compile(r"`([^`]*)`")
# Forma de identificador: minuscula o digito seguido de mayuscula
# (camelCase o PascalCase compuesto), o contiene guion bajo.
CAMEL_RE = re.compile(r"[a-z0-9][A-Z]")
CONST_SHAPE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


@dataclass
class Options:
    """Opciones de ofuscacion de un documento (02)."""

    keep_short_names: bool = True
    max_short_len: int = 2
    comment_marker: str = "@ia"
    extra_keep: frozenset = frozenset()
    force_obfuscate: frozenset = frozenset()


@dataclass
class Report:
    """Datos del reporte de revision (02); lo completa obfuscate en 3b."""

    kept: dict = field(default_factory=dict)
    strings_total: int = 0
    strings_interpolated: int = 0
    new_in_prompt: list = field(default_factory=list)
    plain_words_matching: list = field(default_factory=list)
    declared_but_kept: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)


def _add_once(items: list, value: str) -> None:
    """Agrega value a la lista si no esta (orden de primera aparicion)."""
    if value not in items:
        items.append(value)


def _has_ident_shape(word: str) -> bool:
    """True si la palabra parece un identificador compuesto (04 E.2)."""
    if "_" in word:
        return True
    return CAMEL_RE.search(word) is not None


def _shape_kind(word: str) -> str:
    """Kind por forma, sin contexto de codigo (decision simple)."""
    if "_" in word and CONST_SHAPE_RE.match(word):
        return "CONST"
    if word[:1].isupper():
        return "Cls"
    return "prop"


def _split_backtick_segments(text: str) -> list:
    """Parte el texto en (segmento, in_backticks); los backticks se conservan."""
    segments = []
    position = 0
    for match in BACKTICK_RE.finditer(text):
        if match.start() > position:
            segments.append((text[position:match.start()], False))
        segments.append(("`", None))  # backtick de apertura, se conserva
        segments.append((match.group(1), True))
        segments.append(("`", None))  # backtick de cierre, se conserva
        position = match.end()
    if position < len(text):
        segments.append((text[position:], False))
    return segments


def _replace_words(text: str, mapping, allowlist, report) -> str:
    """Paso de palabras (04 E.2 y E.3) sobre todo el texto."""
    segments = _split_backtick_segments(text)
    out = []
    for segment, in_backticks in segments:
        if in_backticks is None or not segment:
            out.append(segment)
            continue
        out.append(
            _replace_words_in_segment(
                segment, bool(in_backticks), mapping, allowlist, report
            )
        )
    return "".join(out)


def _replace_words_in_segment(
    segment: str, in_backticks: bool, mapping, allowlist, report
) -> str:
    """Aplica la decision de palabras a un segmento de prosa."""
    out = []
    position = 0
    for match in WORD_RE.finditer(segment):
        out.append(segment[position:match.start()])
        word = match.group(0)
        out.append(
            _decide_word(
                segment, match.end(), word, in_backticks, mapping, allowlist, report
            )
        )
        position = match.end()
    out.append(segment[position:])
    return "".join(out)


def _decide_word(
    segment: str, end: int, word: str, in_backticks: bool, mapping, allowlist, report
) -> str:
    """Decision para una palabra de prosa segun 04 E.2 y E.3."""
    if mapping.is_alias(word):
        return word
    if allowlist.keeps(word):
        return word
    alias = mapping.alias_of(word)
    if alias is not None:
        followed = end < len(segment) and segment[end] == "("
        # Un nombre del codigo con mayuscula inicial (Payment, Foo) se
        # reemplaza siempre: dejarlo seria una fuga (04 F).
        capitalized = word[:1].isupper()
        if capitalized or _has_ident_shape(word) or in_backticks or followed:
            return alias
        _add_once(report.plain_words_matching, word)
        return word
    if _has_ident_shape(word) or (in_backticks and len(word) >= 3):
        new_alias = mapping.ensure_symbol(word, _shape_kind(word))
        _add_once(report.new_in_prompt, word)
        return new_alias
    return word


def _valid_terms(mapping, allowlist, report) -> list:
    """Terminos validos, deduplicados, del mas largo al mas corto.

    Un termino con largo < 3 o con forma de alias se reporta como error
    y se omite. El mensaje nunca cita el termino.
    """
    unique = []
    for term in allowlist.terms:
        if term and term not in unique:
            unique.append(term)
    valid = []
    for term in unique:
        if len(term) < 3:
            report.errors.append(
                "termino sensible invalido: largo %d (minimo 3)" % len(term)
            )
            continue
        if mapping.is_alias(term):
            report.errors.append("termino sensible invalido: tiene forma de alias")
            continue
        valid.append(term)
    return sorted(valid, key=lambda item: (-len(item), item))


def _apply_terms(text: str, mapping, allowlist, report) -> str:
    """Paso de terminos sensibles (04 E.4): case-insensitive, largo primero."""
    # Los alias TERM_n se asignan en el orden dado de los terminos (04 D);
    # el reemplazo usa la alternancia ordenada de mas largo a mas corto.
    given = []
    for term in allowlist.terms:
        if term and term not in given:
            given.append(term)
    terms = _valid_terms(mapping, allowlist, report)
    if not terms:
        return text
    aliases = {term: mapping.ensure_term(term) for term in given}
    # Alternancia de mas largo a mas corto; limite de palabra en ambos lados.
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(term) for term in terms) + r")\b",
        re.IGNORECASE,
    )
    lowered = [term.lower() for term in terms]

    def replace(match):
        matched = match.group(0).lower()
        for index, term in enumerate(lowered):
            if matched == term:
                return aliases[terms[index]]
        return match.group(0)

    return pattern.sub(replace, text)


def transform_prose(text: str, mapping, allowlist, options, report) -> str:
    """Ofusca un texto en prosa (prompt o comentario conservado).

    Aplica primero el paso de terminos sensibles (tienen prioridad) y
    despues el paso de palabras, que no reprocesa los TERM_n. Los
    backticks se conservan. Devuelve el texto transformado y llena
    report.new_in_prompt, report.plain_words_matching y report.errors.
    """
    if not text:
        return text
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    without_terms = _apply_terms(normalized, mapping, allowlist, report)
    return _replace_words(without_terms, mapping, allowlist, report)
