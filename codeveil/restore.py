"""Restauracion y desofuscacion (04 G): restore_code, restore_prose y
restore_filename.

restore_code tokeniza el texto de la IA y restaura token por token:
alias de simbolos -> nombre original (con backticks si no es
identificador simple), strings STR_n -> literal original completo,
comentarios conservados por palabras completas. Los NEW_ se cuentan y
quedan igual; un alias con forma de alias que no esta en el mapa va a
unknown_aliases; un identificador mas largo que contiene un alias
conocido va a suspicious con sugerencia (no se aplica sola). Nunca lanza
excepcion por contenido de la IA y el espacio en blanco se conserva
exacto.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import lenguajes
from .android import acceso_vistas
from .android.codigo import tabla_restaurar
from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_STRING
from .mapping import Mapping, _alias_parse

NEW_PREFIX = "NEW_"
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
FULL_STR_RE = re.compile(r'^"STR_\d+"$')
STR_INNER_RE = re.compile(r"\bSTR_\d+\b")
DUP_MARKER_RE = re.compile(r" #\d+$")
DUP_SUFFIX_RE = re.compile(r"__\d+$")
# Comentarios que delatan codigo incompleto (04 G).
INCOMPLETE_COMMENTS = frozenset(("...", "resto igual", "existing code", "sin cambios"))

_alias_shape = _alias_parse


@dataclass
class RestoreResult:
    """Resultado de restore_code y restore_prose (02)."""

    text: str = ""
    new_names: dict = field(default_factory=dict)
    unknown_aliases: list = field(default_factory=list)
    suspicious: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def _normalize(text: str) -> str:
    """Normaliza saltos de linea a \\n (02, regla 5)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _strip_backticks(text: str) -> str:
    """Quita backticks de los extremos de un IDENT."""
    if len(text) >= 2 and text.startswith("`") and text.endswith("`"):
        return text[1:-1]
    return text


def _add_once(items: list, value) -> None:
    """Agrega value si no esta (orden de primera aparicion)."""
    if value not in items:
        items.append(value)


def _display(name: str) -> str:
    """Nombre original listo para codigo: backticks si no es simple."""
    if IDENT_RE.match(name):
        return name
    return "`%s`" % name


def _alias_tables(mapping: Mapping):
    """Mapas alias -> original construidos una sola vez (deterministas)."""
    symbols = {}
    for name in sorted(mapping.symbols):
        symbols[mapping.symbols[name]["alias"]] = name
    terms = {}
    for term in sorted(mapping.terms):
        terms[mapping.terms[term]] = term
    # Recursos de Android y sus formas derivadas (04_I); vacio sin recursos.
    for alias, original in tabla_restaurar(mapping).items():
        symbols.setdefault(alias, original)
    strings = dict(mapping.strings)
    return symbols, terms, strings


def _by_lower(symbols: dict, terms: dict) -> dict:
    """Indice alias en minusculas -> (alias real, nombre original)."""
    by_lower = {}
    for alias, original in list(symbols.items()) + list(terms.items()):
        by_lower.setdefault(alias.lower(), (alias, original))
    return by_lower


def _file_original(mapping: Mapping, obfuscated: str):
    """Nombre original de un nombre de archivo ofuscado; None si no esta."""
    for original in sorted(mapping.files):
        if mapping.files[original] == obfuscated:
            return original
    return None


class _EmbeddedIndex:
    """Indice de alias en minuscula para buscar alias dentro de un
    identificador mas largo. Se arma una vez por contenido del mapa.

    Camino rapido (todo ASCII): una regex de alternancia descarta de un
    golpe los nombres que no contienen ningun alias, y los que si, se
    resuelven con str.find solo sobre los alias que aparecen. Camino
    lento (alguna clave no ASCII o vacia): la busqueda original con
    re.finditer por alias. Ambos dan el mismo resultado.
    """

    def __init__(self, items: tuple):
        self.by_lower = dict(items)
        self.keys = sorted(self.by_lower, key=lambda item: (-len(item), item))
        self.fast = bool(self.keys) and all(
            key and key.isascii() for key in self.keys
        )
        self.screen = None
        if self.fast:
            self.screen = re.compile(
                "|".join(re.escape(key) for key in self.keys), re.IGNORECASE
            )
        self.memo = {}

    def lookup(self, name: str):
        """(alias, original, inicio, fin) del candidato mas largo o None."""
        if not self.keys:
            return None
        found = self.memo.get(name, False)
        if found is not False:
            return found
        if self.fast and name.isascii():
            found = self._lookup_fast(name)
        else:
            found = self._lookup_slow(name)
        if len(self.memo) >= _MEMO_LIMIT:
            self.memo.clear()
        self.memo[name] = found
        return found

    def _accept(self, name: str, key: str, start: int, end: int):
        """Resultado si el match cumple las reglas; None si se descarta."""
        if end < len(name) and name[end].isdigit():
            return None
        if start == 0 and end == len(name):
            return None
        alias, original = self.by_lower[key]
        return alias, original, start, end

    def _lookup_fast(self, name: str):
        if self.screen.search(name) is None:
            return None
        lowered = name.lower()
        for key in self.keys:
            position = lowered.find(key)
            while position != -1:
                end = position + len(key)
                hit = self._accept(name, key, position, end)
                if hit is not None:
                    return hit
                position = lowered.find(key, end)
        return None

    def _lookup_slow(self, name: str):
        for key in self.keys:
            for match in re.finditer(re.escape(key), name, re.IGNORECASE):
                hit = self._accept(name, key, match.start(), match.end())
                if hit is not None:
                    return hit
        return None


_MEMO_LIMIT = 50000
_INDEX_CACHE = {}
_INDEX_CACHE_LIMIT = 8


def _embedded_index(by_lower: dict) -> _EmbeddedIndex:
    """Indice cacheado por el contenido de by_lower."""
    key = tuple(by_lower.items())
    index = _INDEX_CACHE.get(key)
    if index is None:
        if len(_INDEX_CACHE) >= _INDEX_CACHE_LIMIT:
            _INDEX_CACHE.clear()
        index = _EmbeddedIndex(key)
        _INDEX_CACHE[key] = index
    return index


def _embedded_alias(name: str, by_lower: dict):
    """Busca un alias conocido como subcadena de un identificador mas
    largo. Devuelve (alias, original, inicio, fin) del candidato mas largo
    cuyo match no termina en digito (fn1 no muerde dentro de fn10); None
    si no hay."""
    return _embedded_index(by_lower).lookup(name)


def _android_form(name: str):
    """Forma derivada de un plugin de acceso a vistas: "alias" (resId3),
    "nuevo" (NEWTvAviso, de NEW_tv_aviso) o None. Solo consulta los
    plugins si el nombre empieza como esas formas (04_I)."""
    if name[:3] not in ("NEW", "res", "Res") or name.startswith(NEW_PREFIX):
        return None
    return acceso_vistas.forma(name)


def _restore_ident(token, by_word: dict, index, result, line: int) -> str:
    """Reglas de IDENT (04 G): alias -> original, NEW_, desconocidos y
    compuestos sospechosos (y las formas derivadas de 04_I)."""
    name = _strip_backticks(token.text)
    if not name:
        return token.text
    if name in by_word:
        return _display(by_word[name])
    if name.startswith(NEW_PREFIX):
        result.new_names[name] = result.new_names.get(name, 0) + 1
        return token.text
    android = _android_form(name)
    if android == "nuevo":
        result.new_names[name] = result.new_names.get(name, 0) + 1
        return token.text
    if _alias_shape(name) is not None or android == "alias":
        _add_once(result.unknown_aliases, name)
        return token.text
    hit = index.lookup(name)
    if hit is not None:
        alias, original, start, end = hit
        result.suspicious.append(
            {
                "token": name,
                "suggestion": name[:start] + original + name[end:],
                "where": line,
            }
        )
    return token.text


def _restore_string(token, strings: dict, result, lenguaje) -> str:
    """Reglas de STRING (04 G): literal completo o cuerpo insertado."""

    def repl(match):
        alias = match.group(0)
        literal = strings.get(alias)
        if literal is None:
            _add_once(result.unknown_aliases, alias)
            return alias
        if literal.startswith('"""'):
            _add_once(
                result.warnings, "string restaurado dentro de otro (literal raw)"
            )
        body = lenguajes.cuerpo_string(literal)
        if lenguaje.interpolacion.search(body):
            _add_once(
                result.warnings,
                "string restaurado dentro de otro (interpolacion)",
            )
        return body

    text = token.text
    if FULL_STR_RE.match(text):
        alias = text[1:-1]
        literal = strings.get(alias)
        if literal is None:
            _add_once(result.unknown_aliases, alias)
            return text
        return literal
    if "STR_" not in text:
        return text
    return STR_INNER_RE.sub(repl, text)


def _restore_comment(text: str, by_word: dict, strings: dict, result) -> str:
    """Comentario conservado: palabras completas alias -> original."""

    def repl(match):
        word = match.group(0)
        if word in by_word:
            return by_word[word]
        if not STR_INNER_RE.fullmatch(word):
            return word
        literal = strings.get(word)
        if literal is None:
            _add_once(result.unknown_aliases, word)
            return word
        return literal

    return WORD_RE.sub(repl, text)


def _scan_incomplete(text: str, warnings: list, line_comment: str = "//") -> None:
    """Advertencias de codigo incompleto (04 G)."""
    for number, line in enumerate(text.split("\n"), 1):
        stripped = line.strip()
        if stripped == "...":
            _add_once(warnings, "codigo incompleto (linea %d): ..." % number)
        elif (
            stripped.startswith(line_comment)
            and stripped[len(line_comment):].strip() in INCOMPLETE_COMMENTS
        ):
            _add_once(
                warnings,
                "codigo incompleto (linea %d): comentario de codigo omitido" % number,
            )
        elif "(...)" in stripped:
            _add_once(warnings, "codigo incompleto (linea %d): (...)" % number)


def restore_code(text: str, mapping: Mapping, lenguaje=None) -> RestoreResult:
    """Restaura el codigo de la IA token por token (04 G).

    lenguaje (objeto Language; Kotlin por defecto) elige el lexer.
    """
    result = RestoreResult()
    if not text:
        return result
    lenguaje = lenguaje or lenguajes.defecto()
    if lenguaje.restaurar_bloque is not None:
        return lenguaje.restaurar_bloque(text, mapping)
    symbols, terms, strings = _alias_tables(mapping)
    by_word = dict(symbols)
    by_word.update(terms)
    index = _embedded_index(_by_lower(symbols, terms))
    out = []
    line = 1
    for token in lenguaje.tokenize(_normalize(text)):
        if token.type == TOKEN_IDENT:
            out.append(_restore_ident(token, by_word, index, result, line))
        elif token.type == TOKEN_STRING:
            out.append(_restore_string(token, strings, result, lenguaje))
        elif token.type == TOKEN_COMMENT:
            out.append(_restore_comment(token.text, by_word, strings, result))
        else:
            out.append(token.text)
        line += token.text.count("\n")
    result.text = "".join(out)
    _scan_incomplete(result.text, result.warnings, lenguaje.comentario_linea)
    return result


def _prose_word(word, counter, by_word, index, strings, result) -> str:
    """Decision para una palabra de prosa (04 G). Un NEW_ bautizado ya
    es un alias del mapa (bautizo.py) y se restaura antes de contarlo."""
    if word in by_word:
        return by_word[word]
    if word.startswith(NEW_PREFIX):
        result.new_names[word] = result.new_names.get(word, 0) + 1
        return word
    if word in strings:
        return strings[word]
    if _alias_shape(word) is not None:
        _add_once(result.unknown_aliases, word)
        return word
    hit = index.lookup(word)
    if hit is not None:
        alias, original, start, end = hit
        result.suspicious.append(
            {
                "token": word,
                "suggestion": word[:start] + original + word[end:],
                "where": counter["line"],
            }
        )
    return word


def restore_prose(text: str, mapping: Mapping) -> RestoreResult:
    """Restaura prosa (notas, pedidos, texto fuera de bloques): palabras
    completas que son alias -> nombre real; STR_n -> literal original."""
    result = RestoreResult()
    if not text:
        return result
    symbols, terms, strings = _alias_tables(mapping)
    by_word = dict(symbols)
    by_word.update(terms)
    index = _embedded_index(_by_lower(symbols, terms))
    out_lines = []
    for number, line_text in enumerate(_normalize(text).split("\n"), 1):
        counter = {"line": number}

        def repl(match):
            return _prose_word(
                match.group(0), counter, by_word, index, strings, result
            )

        out_lines.append(WORD_RE.sub(repl, line_text))
    result.text = "\n".join(out_lines)
    return result


def restore_filename(alias_filename: str, mapping: Mapping, warnings: list | None = None):
    """Traduce un nombre de archivo ofuscado al original (04 G).

    Devuelve el nombre original, el mismo nombre si empieza con NEW_
    (archivo nuevo) o None si el archivo es desconocido. Los marcadores
    de bloque duplicado (` #n`) y de version (`__n`) se quitan para
    buscar y se anotan en warnings si se pasa una lista.
    """
    name = (alias_filename or "").strip()
    if name.startswith(NEW_PREFIX):
        # NEW_Validador.kt con NEW_Validador bautizado -> Validador.kt.
        stem, dot, ext = name.partition(".")
        real = mapping.bautizados().get(stem)
        return (real + dot + ext) if real else name
    original = _file_original(mapping, name)
    if original is None:
        base = DUP_MARKER_RE.sub("", name)
        had_marker = base != name
        stem, ext = base, ""
        index = base.rfind(".")
        if index > 0:
            stem, ext = base[:index], base[index:]
        had_suffix = DUP_SUFFIX_RE.search(stem) is not None
        original = _file_original(mapping, DUP_SUFFIX_RE.sub("", stem) + ext)
        if original is not None and warnings is not None:
            if had_marker:
                _add_once(warnings, "marcador de bloque duplicado quitado: %s" % name)
            if had_suffix:
                _add_once(warnings, "sufijo de version quitado: %s" % name)
    if original is None:
        if warnings is not None:
            _add_once(warnings, "archivo desconocido: %s" % (alias_filename or ""))
        return None
    return original
