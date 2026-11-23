"""Ofuscacion de bloques (04 D): obfuscate.

Recibe un InputDoc (prompt, bloques, terminos) y produce el documento
ofuscado. Orden de recorrido (determina los numeros de alias):
1) terminos sensibles (TERM_n en el orden dado), 2) por cada bloque:
primero el nombre de archivo y luego sus tokens de izquierda a derecha,
3) el prompt.

Reglas por token: IDENT se reemplaza por su alias (salvo allowlist y
NEW_); STRING con letras o digitos se reemplaza por "STR_n"; COMMENT se
elimina salvo los que empiezan con el marcador, que se procesan como
prosa; CHAR, NUMBER, PUNCT y WS quedan igual. package e import se
procesan como sentencia. Cada comentario eliminado deja un centinela;
las lineas que solo tenian centinelas desaparecen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import lenguajes
from .allowlist import Allowlist
from .android import codigo
from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_STRING
from .mapping import Mapping
from .report import scan_leaks
from .sentencias import (
    imported_kept_names,
    is_statement,
    kind_of,
    render_pkg_import,
    statement_end,
)
from .symbols import merge_symbols
from .textproc import Options, Report, _shape_kind, transform_prose

# Nombres de archivo reservados (03, seccion 1).
RESERVED_FILENAMES = frozenset(("prompt", "notes", "request"))
# Centinela que reemplaza a cada comentario eliminado (04 D).
SENTINEL = "\x00"

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ESCAPE_RE = re.compile(r"\\.")


@dataclass
class Block:
    """Un fragmento de codigo con su nombre de archivo (02)."""

    filename: str
    code: str


@dataclass
class InputDoc:
    """Documento de entrada: prompt, bloques y terminos (02)."""

    prompt: str
    blocks: list
    terms: list = field(default_factory=list)


@dataclass
class ObfuscationResult:
    """Resultado de obfuscate (02). El markdown llega en la etapa 7."""

    doc: "InputDoc"
    markdown: str
    mapping: "Mapping"
    report: Report


def _normalize(text: str) -> str:
    """Normaliza saltos de linea a \\n (02, regla 5)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _strip_backticks(text: str) -> str:
    """Quita backticks de los extremos de un IDENT."""
    if len(text) >= 2 and text.startswith("`") and text.endswith("`"):
        return text[1:-1]
    return text


def _is_identifier(text: str) -> bool:
    """True si text es un identificador simple valido."""
    return IDENT_RE.match(text) is not None


def _split_filename(filename: str):
    """Parte Stem.ext; sin extension la ext es .kt (04 D.6)."""
    index = filename.rfind(".")
    if index <= 0:
        return filename, ".kt"
    return filename[:index], filename[index:]


def _string_keep(body: str) -> bool:
    """True si el string se deja igual (04 D, regla de strings)."""
    if "$" in body:
        return False
    stripped = ESCAPE_RE.sub("", body)
    return not any(c.isalpha() or c.isdigit() for c in stripped)


def _add_once(items: list, value: str) -> None:
    """Agrega value si no esta (orden de primera aparicion)."""
    if value not in items:
        items.append(value)


def _add_kept(report: Report, allowlist, name: str) -> None:
    """Registra un nombre dejado sin ofuscar en report.kept."""
    category = allowlist.category_of(name)
    if not category or category == "keywords":
        return
    bucket = report.kept.setdefault(category, [])
    _add_once(bucket, name)


# ----------------------------------------------------------------------
# Cuerpo de un bloque (04 D.4, D.6 y reglas de strings y comentarios)
# ----------------------------------------------------------------------


def _render_string(text: str, mapping, report, lenguaje) -> str:
    """Aplica la regla de strings (04 D): conservar o reemplazar por STR_n.

    Un string con interpolacion (Kotlin $x y ${}, Swift \\( )) se
    reemplaza completo y se cuenta en strings_interpolated.
    """
    body = lenguajes.cuerpo_string(text)
    interpolated = lenguaje.interpolacion.search(body) is not None
    if _string_keep(body) and not interpolated:
        return text
    alias = mapping.ensure_string(text)
    if interpolated:
        report.strings_interpolated += 1
    report.strings_total += 1
    return '"%s"' % alias


def _render_comment(text, marker, mapping, allowlist, options, report, lenguaje) -> str:
    """Comentario: prosa si empieza con el marcador; centinela si no."""
    line_prefix = lenguaje.comentario_linea + marker
    opening, closing = lenguaje.comentario_bloque
    block_prefix = opening + marker
    if text.startswith(line_prefix):
        body = text[len(line_prefix):]
        return line_prefix + transform_prose(
            body, mapping, allowlist, options, report
        )
    if text.startswith(block_prefix):
        body = text[len(block_prefix):]
        if body.endswith(closing):
            inner = transform_prose(
                body[:-len(closing)], mapping, allowlist, options, report
            )
            return block_prefix + inner + closing
        return block_prefix + transform_prose(body, mapping, allowlist, options, report)
    return SENTINEL


def _clean_sentinels(text: str) -> str:
    """Elimina lineas solo con centinelas y limpia las demas (04 D)."""
    if SENTINEL not in text:
        return text
    kept = []
    for line in text.split("\n"):
        if SENTINEL in line:
            if not line.replace(SENTINEL, "").strip():
                continue
            line = line.replace(SENTINEL, "").rstrip()
        kept.append(line)
    return "\n".join(kept)


def _obfuscate_code(tokens, mapping, allowlist, options, report, symbols, lenguaje,
                    ctx=None) -> str:
    """Ofusca los tokens de un bloque uno por uno (04 D.4 a D.6).

    ctx (contexto de Android, 04_I) agrega R.<tipo>.<nombre> y los plugins
    de acceso a vistas en los lenguajes con android=True.
    """
    out = []
    index = 0
    total = len(tokens)
    android = codigo.Kotlin(ctx) if ctx is not None and lenguaje.android else None
    hook = android.ident_import if android is not None else None
    while index < total:
        token = tokens[index]
        if is_statement(tokens, index, lenguaje):
            end = statement_end(tokens, index)
            out.append(
                render_pkg_import(
                    tokens, index, end, mapping, allowlist, symbols, lenguaje, hook
                )
            )
            index = end
            continue
        if token.type == TOKEN_IDENT and android is not None:
            done = android.ident(tokens, index)
            if done is not None:
                out.append(done[0])
                index = done[1]
                continue
        if token.type == TOKEN_IDENT:
            name = _strip_backticks(token.text)
            if not name:
                out.append(token.text)
            elif allowlist.keeps(name):
                out.append(token.text)
                _add_kept(report, allowlist, name)
            else:
                out.append(mapping.ensure_symbol(name, kind_of(symbols, name)))
        elif token.type == TOKEN_STRING:
            out.append(_render_string(token.text, mapping, report, lenguaje))
        elif token.type == TOKEN_COMMENT:
            out.append(
                _render_comment(
                    token.text, options.comment_marker, mapping, allowlist,
                    options, report, lenguaje,
                )
            )
        else:
            out.append(token.text)
        index += 1
    return _clean_sentinels("".join(out))


# ----------------------------------------------------------------------
# Nombres de archivo (04 D.6)
# ----------------------------------------------------------------------


def _obfuscate_filename(filename, mapping, allowlist, symbols) -> str:
    """Nombre de archivo ofuscado: alias.ext o File_n.ext (04 D.6)."""
    stem, ext = _split_filename(filename)
    # Un mapa viejo ya guardo el nombre: se respeta tal cual (no se migra).
    existing = mapping.files.get(filename)
    if existing is not None:
        return existing
    if _is_identifier(stem):
        if allowlist.keeps(stem):
            return filename
        entry = symbols.get(stem)
        # Solo si el archivo se llama como una clase declarada se reutiliza
        # el alias de la clase (Cls1.kt); si no, el archivo tiene su propio
        # alias FileN y no consume un alias de simbolo (prop8.kt).
        if entry is not None and entry[0] >= 4 and entry[1] == "Cls":
            obfuscated = mapping.ensure_symbol(stem, "Cls") + ext
            return mapping.ensure_file(filename, obfuscated)
    obfuscated = mapping.next_file_alias() + ext
    return mapping.ensure_file(filename, obfuscated)


def _block_filename(block, lenguaje, tokens, ctx, mapping, allowlist, symbols) -> str:
    """Nombre ofuscado de un bloque: el del lenguaje (XML: alias del
    recurso, 04_I) o el general de 04 D.6."""
    if lenguaje.ofuscar_nombre is not None:
        return lenguaje.ofuscar_nombre(block.filename, tokens, ctx)
    return _obfuscate_filename(block.filename, mapping, allowlist, symbols)


# ----------------------------------------------------------------------
# obfuscate (04 D, pasos 1 a 6)
# ----------------------------------------------------------------------


def _valid_terms(terms, mapping, report) -> list:
    """Terminos validos deduplicados; los invalidos dan error una vez."""
    unique = []
    for term in terms:
        term = (term or "").strip()
        if term and term not in unique:
            unique.append(term)
    valid = []
    for term in unique:
        if len(term) < 3:
            message = "termino sensible invalido: largo %d (minimo 3)" % len(term)
            if message not in report.errors:
                report.errors.append(message)
            continue
        if mapping.is_alias(term):
            message = "termino sensible invalido: tiene forma de alias"
            if message not in report.errors:
                report.errors.append(message)
            continue
        valid.append(term)
    return valid


def _validate_blocks(doc, report):
    """Normaliza y valida los bloques (04 D.1); asigna lenguaje a cada uno.

    Un nombre invalido o una extension sin lenguaje dan error y el bloque
    no se ofusca (nunca a ciegas).
    """
    valid_blocks = []
    langs = []
    for block in doc.blocks:
        filename = (block.filename or "").strip()
        if not filename or filename.lower() in RESERVED_FILENAMES:
            report.errors.append("bloque con nombre de archivo invalido")
            continue
        lenguaje = lenguajes.por_nombre_archivo(filename)
        if lenguaje is None:
            _add_once(report.errors, lenguajes.mensaje_no_soportada(filename))
            continue
        valid_blocks.append(Block(filename, _normalize(block.code or "")))
        langs.append(lenguaje)
    return valid_blocks, langs


def _activate(allowlist, langs):
    """Allowlist con los lenguajes del envio activos (mas los explicitos)."""
    ids = list(allowlist.lenguajes_explicitos)
    for lenguaje in langs:
        if lenguaje.id not in ids:
            ids.append(lenguaje.id)
    if not ids:
        return allowlist
    return allowlist.con_lenguajes(ids)


def _scan_blocks(valid_blocks, langs, all_tokens) -> dict:
    """Escaneo previo de todos los bloques mas los stems (04 D.2)."""
    symbols = {}
    for block, lenguaje, tokens in zip(valid_blocks, langs, all_tokens):
        found = lenguaje.scan_symbols(tokens)
        symbols = merge_symbols(symbols, found)
        stem, _ = _split_filename(block.filename)
        if _is_identifier(stem):
            symbols = merge_symbols(symbols, {stem: (1, _shape_kind(stem))})
    return symbols


def _reserve(mapping, allowlist, symbols, valid_blocks, all_tokens, prompt) -> None:
    """Reserva: IDENT que keeps, nombres originales y keeps del prompt."""
    reserved = set(symbols.keys())
    for block, tokens in zip(valid_blocks, all_tokens):
        for token in tokens:
            if token.type != TOKEN_IDENT:
                continue
            name = _strip_backticks(token.text)
            if allowlist.keeps(name):
                reserved.add(name)
        stem, _ = _split_filename(block.filename)
        if allowlist.keeps(stem):
            reserved.add(stem)
    for word in WORD_RE.findall(prompt):
        if allowlist.keeps(word):
            reserved.add(word)
    mapping.reserve(sorted(reserved))


def _finish_report(report, mapping, initial_counters, initial_resources) -> None:
    """Reporte final: kept ordenado y conteos por tipo de alias (los de
    recursos de Android como res_<tipo>, 04_I)."""
    for category in sorted(report.kept):
        report.kept[category] = sorted(report.kept[category])
    counts = {}
    for prefix in sorted(mapping.counters):
        delta = mapping.counters[prefix] - initial_counters.get(prefix, 0)
        if delta > 0:
            counts[prefix] = delta
    for tipo in sorted(mapping.recursos.contadores):
        delta = mapping.recursos.contadores[tipo] - initial_resources.get(tipo, 0)
        if delta > 0:
            counts["res_" + tipo] = delta
    report.counts = counts


def obfuscate(doc, options, mapping=None, allowlist=None):
    """Ofusca un documento completo (04 D). Devuelve ObfuscationResult.

    Si mapping es None se crea uno nuevo; si se pasa uno existente, los
    alias existentes se conservan y los contadores continuan. Si
    allowlist es None se carga la por defecto con las opciones dadas.
    Cada bloque usa el lexer y la clasificacion del lenguaje de su
    extension; la allowlist activa los lenguajes de todos los bloques.
    """
    if mapping is None:
        mapping = Mapping()
    report = Report()
    if options is None:
        options = Options()
    if allowlist is None:
        allowlist = Allowlist.load_default(
            terms=tuple(doc.terms),
            extra_keep=options.extra_keep,
            force_obfuscate=options.force_obfuscate,
            keep_short_names=options.keep_short_names,
            max_short_len=options.max_short_len,
        )
    initial_counters = dict(mapping.counters)
    initial_resources = dict(mapping.recursos.contadores)

    # 1. Normaliza saltos de linea y valida nombres de bloque (04 D.1).
    prompt = _normalize(doc.prompt or "")
    valid_blocks, langs = _validate_blocks(doc, report)
    allowlist = _activate(allowlist, langs)

    # 2 y 3. Escaneo previo y reserva de nombres.
    # Cada bloque se tokeniza una sola vez y los tokens se reutilizan.
    all_tokens = [
        lenguaje.tokenize(block.code) for block, lenguaje in zip(valid_blocks, langs)
    ]
    allowlist = codigo.ampliar_allowlist(allowlist, langs, all_tokens)
    # Un import conservado por prefijo de paquete deja su nombre igual en el cuerpo.
    allowlist = allowlist.con_extra(
        "import", imported_kept_names(all_tokens, langs, allowlist)
    )
    symbols = _scan_blocks(valid_blocks, langs, all_tokens)
    _reserve(mapping, allowlist, symbols, valid_blocks, all_tokens, prompt)
    ctx = codigo.crear_contexto(
        mapping, allowlist, symbols, options, report, valid_blocks, langs, all_tokens
    )

    # 1 del orden de recorrido: terminos sensibles en el orden dado.
    for term in _valid_terms(doc.terms, mapping, report):
        mapping.ensure_term(term)

    # 4 a 6. Por cada bloque: nombre de archivo y luego tokens.
    obfuscated_blocks = []
    seen_filenames = {}
    for block, lenguaje, tokens in zip(valid_blocks, langs, all_tokens):
        obfuscated_name = _block_filename(
            block, lenguaje, tokens, ctx, mapping, allowlist, symbols
        )
        seen = seen_filenames.get(block.filename, 0) + 1
        seen_filenames[block.filename] = seen
        if seen > 1:
            obfuscated_name = "%s #%d" % (obfuscated_name, seen)
        obfuscated_code = (
            lenguaje.ofuscar_bloque(tokens, ctx) if lenguaje.ofuscar_bloque
            else _obfuscate_code(
                tokens, mapping, allowlist, options, report, symbols, lenguaje, ctx
            )
        )
        obfuscated_blocks.append(Block(obfuscated_name, obfuscated_code))

    # 3 del orden de recorrido: el prompt al final.
    obfuscated_prompt = transform_prose(
        prompt, mapping, allowlist, options, report
    )
    for word in WORD_RE.findall(prompt):
        if allowlist.keeps(word):
            _add_kept(report, allowlist, word)

    # declared_but_kept: declaraciones (class/fun) dejadas por allowlist.
    for name, entry in sorted(symbols.items()):
        if entry[0] == 4 and allowlist.keeps(name):
            _add_once(report.declared_but_kept, name)

    _finish_report(report, mapping, initial_counters, initial_resources)

    result_doc = InputDoc(
        prompt=obfuscated_prompt, blocks=obfuscated_blocks, terms=list(doc.terms)
    )

    # Escaneo de fugas y advertencias sobre el texto final (04 F).
    original_doc = InputDoc(
        prompt=prompt, blocks=valid_blocks, terms=list(doc.terms)
    )
    scan_leaks(original_doc, result_doc, mapping, allowlist, report, all_tokens)

    return ObfuscationResult(
        doc=result_doc, markdown="", mapping=mapping, report=report
    )
