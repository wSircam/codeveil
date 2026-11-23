"""Escaneo de fugas y chequeo de ida y vuelta (04 F y 04 H).

Despues de ofuscar, scan_leaks revisa el texto final (prompt + bloques,
sin plantilla) buscando fugas: nombres originales que debieron ofuscar,
terminos sensibles que sobrevivieron y datos de red (URLs, correos, IPs
y hosts con TLD conocido). Tambien agrega advertencias al reporte. Los
identificadores NEW_ se ignoran en todos los escaneos.

check_roundtrip restaura un fragmento ofuscado con restore_code y lo
compara token por token con el original (sin WS ni COMMENT). Si algo no
coincide, el mensaje indica el numero del primer token distinto y su
tipo, nunca el texto; el envio no se puede forzar (04 H).

Los mensajes nunca citan el nombre original ni el codigo: solo alias,
longitudes y el tipo de fuga (02, regla 4).
"""

from __future__ import annotations

import re

from . import lenguajes
from .lexer import TOKEN_COMMENT, TOKEN_IDENT, TOKEN_WS
from .restore import restore_code
from .sentencias import is_statement, keeps_verbatim, route_parts, statement_end

# Identificadores NEW_: se ignoran en todos los escaneos (04 F).
NEW_WORD_RE = re.compile(r"\bNEW_[A-Za-z0-9_]*")
# Correo simple: local@dominio.con.algun.punto.
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
# IPv4: cuatro grupos de 1 a 3 digitos separados por puntos.
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
# Host con alguno de los TLD buscados (04 F).
HOST_RE = re.compile(r"\b(?:[A-Za-z0-9-]+\.)+(?:com|mx|net|org)\b")
# URLs de namespace de Android que se eximen del escaneo de red (04_I):
# solo estas tres, completas y seguidas de un delimitador.
NS_URL_RE = re.compile(
    r"http://schemas\.android\.com/(?:apk/res/android|apk/res-auto|tools)"
    r"(?=[\"'\s<>]|$)"
)
# Secuencia de 8 o mas digitos (advertencia, 04 F).
DIGITS_RE = re.compile(r"\d{8,}")
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# Tiras maximales de caracteres de palabra (para buscar palabras completas).
WORDS_RE = re.compile(r"\w+")

MSG_NAME = "fuga: nombre original en la salida"
MSG_TERM = "fuga: termino sensible en la salida"
MSG_URL = "fuga: URL en la salida"
MSG_EMAIL = "fuga: correo en la salida"
MSG_IP = "fuga: direccion IP en la salida"
MSG_HOST = "fuga: nombre de host en la salida"
MSG_ROUNDTRIP = (
    "error de ida y vuelta: primer token distinto en la posicion %d (tipo %s)"
)
# Tokens que se descartan al comparar (04 H).
ROUNDTRIP_IGNORED = frozenset((TOKEN_WS, TOKEN_COMMENT))
WARN_DIGITS = "advertencia: secuencia de 8 o mas digitos"
WARN_NEW_PROMPT = "advertencia: nombres nuevos en el prompt (new_in_prompt)"
WARN_PLAIN = (
    "advertencia: palabras simples que coinciden con identificadores"
    " (plain_words_matching)"
)
WARN_DECLARED = (
    "advertencia: nombres declarados dejados por la allowlist"
    " (declared_but_kept)"
)
WARN_INTERP = "advertencia: strings con interpolacion reemplazados completos"


def _add_once(items: list, value: str) -> None:
    """Agrega value si no esta (sin duplicados, 04 F)."""
    if value not in items:
        items.append(value)


def _strip_backticks(text: str) -> str:
    """Quita backticks de los extremos de un IDENT."""
    if len(text) >= 2 and text.startswith("`") and text.endswith("`"):
        return text[1:-1]
    return text


def _split_filename(filename: str):
    """Parte Stem.ext; sin extension la ext es .kt (igual que 04 D.6)."""
    index = filename.rfind(".")
    if index <= 0:
        return filename, ".kt"
    return filename[:index], filename[index:]


def _lenguaje(lenguaje):
    """Lenguaje dado como objeto o id; Kotlin si no hay o no se conoce."""
    if isinstance(lenguaje, lenguajes.Language):
        return lenguaje
    return lenguajes.por_id(lenguaje) or lenguajes.defecto()


def _is_candidate(name: str, allowlist) -> bool:
    """True si name es un nombre original a vigilar (04 F)."""
    if len(name) < 3:
        return False
    if name.startswith("NEW_"):
        return False
    return not allowlist.keeps(name)


def final_text(doc) -> str:
    """Texto final a escanear: prompt, nombres de archivo y codigo (04 F)."""
    parts = [doc.prompt or ""]
    for block in doc.blocks:
        parts.append(block.filename or "")
        parts.append(block.code or "")
    text = "\n".join(parts)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _mask_kept_paths(code: str, lenguaje, allowlist) -> str:
    """Quita del codigo final la ruta de los package e import que la
    allowlist deja a proposito (prefijo de paquete o modulo permitido).

    Un segmento como `view` de `import android.view.View` es parte del
    framework: no cuenta como aparicion de un nombre del usuario. Lo que
    sigue a la ruta (el alias de `as`) y todo el resto del codigo se
    conserva y se escanea.
    """
    if "import" not in code and "package" not in code:
        return code
    tokens = lenguaje.tokenize(code)
    out = []
    index = 0
    total = len(tokens)
    while index < total:
        if not is_statement(tokens, index, lenguaje):
            out.append(tokens[index].text)
            index += 1
            continue
        end = statement_end(tokens, index)
        _, _, route_end, segments, dotted = route_parts(tokens, index, end, lenguaje)
        if keeps_verbatim(dotted, segments, tokens, allowlist, lenguaje):
            out.append(tokens[index].text + " ")
            index_rest = route_end
        else:
            index_rest = index
        out.extend(token.text for token in tokens[index_rest:end])
        index = end
    return "".join(out)


def names_scan_text(doc, allowlist) -> str:
    """Texto final para el escaneo de nombres: como final_text, sin las
    rutas de package e import que la allowlist conserva a proposito."""
    parts = [doc.prompt or ""]
    for block in doc.blocks:
        lenguaje = lenguajes.por_nombre_archivo(block.filename or "") or lenguajes.defecto()
        parts.append(block.filename or "")
        parts.append(_mask_kept_paths(block.code or "", lenguaje, allowlist))
    text = "\n".join(parts)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def original_names(doc, allowlist, tokens_per_block=None) -> list:
    """Nombres originales (largo >= 3) no permitidos del input (04 F).

    Recorre el codigo original token por token, saltando las sentencias
    package e import (sus segmentos se pueden dejar a proposito), y los
    stems de los nombres de archivo. Sin duplicados, en orden de aparicion.
    tokens_per_block (opcional) trae los tokens ya calculados de cada
    bloque, en el mismo orden, para no tokenizar dos veces.
    """
    names = []
    seen = set()
    decided = {}

    def consider(name: str) -> None:
        verdict = decided.get(name)
        if verdict is None:
            verdict = _is_candidate(name, allowlist)
            decided[name] = verdict
        if verdict and name not in seen:
            seen.add(name)
            names.append(name)

    for position, block in enumerate(doc.blocks):
        lenguaje = lenguajes.por_nombre_archivo(block.filename) or lenguajes.defecto()
        if tokens_per_block is not None:
            tokens = tokens_per_block[position]
        else:
            tokens = lenguaje.tokenize(block.code or "")
        if lenguaje.nombres_fuga is not None:
            for name in lenguaje.nombres_fuga(tokens, allowlist):
                consider(name)
        else:
            _collect_names(tokens, lenguaje, consider)
        stem, _ = _split_filename(block.filename or "")
        if IDENT_RE.match(stem):
            consider(stem)
    return names


def _collect_names(tokens: list, lenguaje, consider) -> None:
    """Pasa a consider cada IDENT fuera de sentencias package e import."""
    index = 0
    total = len(tokens)
    while index < total:
        token = tokens[index]
        if is_statement(tokens, index, lenguaje):
            index = statement_end(tokens, index)
            continue
        if token.type == TOKEN_IDENT:
            consider(_strip_backticks(token.text))
        index += 1


def _scan_names(original, mapping, allowlist, report, clean: str, tokens=None) -> None:
    """Errores por nombres originales que aparecen como palabra completa.

    Las palabras en minuscula de plain_words_matching ya son advertencia y
    no dan error duplicado. Un nombre con mayuscula inicial nunca se
    excusa: textproc siempre lo reemplaza, asi que si sigue en el texto
    final es una fuga.
    """
    plain = set(
        word for word in report.plain_words_matching if not word[:1].isupper()
    )
    words = set(WORDS_RE.findall(clean))
    for name in sorted(set(original_names(original, allowlist, tokens))):
        if name in plain:
            continue
        if _has_word(name, words, clean):
            alias = mapping.alias_of(name)
            message = MSG_NAME
            if alias:
                message = MSG_NAME + " (alias: %s)" % alias
            _add_once(report.errors, message)


def _has_word(name: str, words: set, clean: str) -> bool:
    """True si name aparece en clean como palabra completa (regex con
    limites de palabra).

    Un nombre hecho solo de caracteres de palabra coincide si y solo si
    es una tira maximal de ellos (words); si no, se usa la regex.
    """
    if WORDS_RE.fullmatch(name):
        return name in words
    return re.search(r"\b" + re.escape(name) + r"\b", clean) is not None


def _scan_terms(allowlist, clean: str, report) -> None:
    """Errores por termino sensible que sobrevive como subcadena (04 F)."""
    unique = []
    for term in allowlist.terms:
        term = (term or "").strip()
        if not term or term.lower() in [item.lower() for item in unique]:
            continue
        unique.append(term)
    lowered = clean.lower()
    for term in unique:
        if len(term) >= 3 and term.lower() in lowered:
            _add_once(report.errors, MSG_TERM)


_HOST_TLDS = (".com", ".mx", ".net", ".org")


def network_findings(clean: str) -> list:
    """Mensajes de fuga de red para clean: URL, correo, IPv4 y host, en ese
    orden (04 F). Cada regex solo corre si el texto contiene los
    caracteres que necesita; sin eso no puede coincidir y se evita su
    costo cuadratico en tiras largas de letras (blobs, base64)."""
    found = []
    if "schemas.android.com" in clean:
        clean = NS_URL_RE.sub(" ", clean)
    if "://" in clean:
        found.append(MSG_URL)
    if "@" in clean and "." in clean and EMAIL_RE.search(clean):
        found.append(MSG_EMAIL)
    if "." in clean and IPV4_RE.search(clean):
        found.append(MSG_IP)
    if any(tld in clean for tld in _HOST_TLDS) and HOST_RE.search(clean):
        found.append(MSG_HOST)
    return found


def _scan_network(clean: str, report) -> None:
    """Errores por URL, correo, IPv4 o host con TLD buscado (04 F)."""
    for message in network_findings(clean):
        _add_once(report.errors, message)


def _collect_warnings(clean: str, report) -> None:
    """Advertencias del reporte (04 F)."""
    if DIGITS_RE.search(clean):
        _add_once(report.warnings, WARN_DIGITS)
    if report.new_in_prompt:
        _add_once(report.warnings, WARN_NEW_PROMPT)
    if report.plain_words_matching:
        _add_once(report.warnings, WARN_PLAIN)
    if report.declared_but_kept:
        _add_once(report.warnings, WARN_DECLARED)
    if report.strings_interpolated:
        _add_once(report.warnings, WARN_INTERP)


def scan_leaks(original, obfuscated, mapping, allowlist, report, tokens=None) -> None:
    """Escanea fugas y advertencias sobre el texto final (04 F).

    original es el documento de entrada y obfuscated el resultado; el
    escaneo corre sobre el texto final (prompt + bloques, sin plantilla).
    Agrega errores y advertencias al reporte. Los identificadores NEW_ se
    ignoran en todos los escaneos. tokens (opcional) son los tokens del
    codigo original por bloque, ya calculados.
    """
    text = NEW_WORD_RE.sub(" ", final_text(obfuscated))
    names_text = NEW_WORD_RE.sub(" ", names_scan_text(obfuscated, allowlist))
    _scan_names(original, mapping, allowlist, report, names_text, tokens)
    _scan_terms(allowlist, text, report)
    _scan_network(text, report)
    _collect_warnings(text, report)


def _significant_tokens(text: str, lenguaje) -> list:
    """Flujo (tipo, texto) sin WS ni COMMENT, normalizado (04 H)."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return [
        (token.type, token.text)
        for token in lenguaje.tokenize(normalized)
        if token.type not in ROUNDTRIP_IGNORED
    ]


def check_roundtrip(original: str, obfuscated: str, mapping, lenguaje=None) -> str | None:
    """Chequeo de ida y vuelta de un fragmento (04 H).

    Restaura obfuscated con el restore_code real y compara ambos flujos
    de tokens sin WS ni COMMENT: misma cantidad y mismo texto por
    posicion. Devuelve None si coinciden; si no, el numero (1-based) del
    primer token distinto y el tipo de token, nunca el texto. lenguaje
    (objeto o id; Kotlin por defecto) elige el lexer.
    """
    lenguaje = _lenguaje(lenguaje)
    restored = restore_code(obfuscated or "", mapping, lenguaje).text
    left = _significant_tokens(original, lenguaje)
    # Un NEW_ bautizado (bautizo.py) que el humano todavia escribe asi
    # viaja tal cual y vuelve con su nombre real: son el mismo nombre.
    bautizados = mapping.bautizados()
    if bautizados:
        left = [
            (tipo, bautizados.get(texto, texto)) if tipo == TOKEN_IDENT else (tipo, texto)
            for tipo, texto in left
        ]
    right = _significant_tokens(restored, lenguaje)
    total = max(len(left), len(right))
    for index in range(total):
        if index >= len(left) or index >= len(right):
            if index < len(left):
                kind = left[index][0]
            else:
                kind = right[index][0]
            return MSG_ROUNDTRIP % (index + 1, kind)
        if left[index] != right[index]:
            return MSG_ROUNDTRIP % (index + 1, left[index][0])
    return None
