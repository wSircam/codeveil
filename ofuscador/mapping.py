"""Mapa de alias por chat (04, seccion C - Mapping).

Un Mapping guarda la correspondencia nombre original -> alias para simbolos,
strings, terminos y archivos. Los contadores son por prefijo y empiezan en 1.
`ensure_*` es idempotente: pedir dos veces lo mismo devuelve el mismo alias.
`reserve(names)` marca nombres que ningun alias puede usar; si un alias
candidato esta reservado, salta al siguiente numero.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .android import recursos as _recursos
from .android.mapa_recursos import RecursosMapa

MAP_VERSION = 1

# Prefijos de alias y sus contadores (04 C).
PREFIXES = ("Cls", "fn", "prop", "CONST", "pkg", "STR", "TERM", "File")

# Prefijos del mas largo al mas corto (se ordena una sola vez).
_PREFIXES_BY_LENGTH = tuple(sorted(PREFIXES, key=len, reverse=True))

# Kinds de scan_symbols -> prefijo de alias.
KIND_TO_PREFIX = {
    "Cls": "Cls",
    "fn": "fn",
    "prop": "prop",
    "CONST": "CONST",
    "pkg": "pkg",
}

_BACKTICKS = "`"


def _strip_backticks(name: str) -> str:
    """Quita backticks de los extremos si los tiene."""
    if len(name) >= 2 and name.startswith(_BACKTICKS) and name.endswith(_BACKTICKS):
        return name[1:-1]
    return name


def _alias_format(prefix: str, number: int) -> str:
    """CONST, STR y TERM usan guion bajo; los demas van pegados."""
    if prefix in ("CONST", "STR", "TERM"):
        return "%s_%d" % (prefix, number)
    return "%s%d" % (prefix, number)


def _alias_parse(alias: str):
    """Devuelve (prefijo, numero) o None si no tiene forma de alias.

    El orden importa: prefijos mas largos primero para que "CONST_1" no
    se confunda con otra cosa y "Cls10" no se parta como "Cls1" + "0".
    """
    for prefix in _PREFIXES_BY_LENGTH:
        if prefix in ("CONST", "STR", "TERM"):
            marker = prefix + "_"
            if not alias.startswith(marker):
                continue
            rest = alias[len(marker) :]
        elif alias.startswith(prefix):
            rest = alias[len(prefix) :]
        else:
            continue
        if rest.isdigit():
            return prefix, int(rest)
    # Alias de recurso de Android (etapa 11): res_<tipo>_<n>.
    resource = _recursos.parse(alias)
    if resource is not None:
        return "res_" + resource[0], resource[1]
    return None


class Mapping:
    """Mapa nombre -> alias por chat. Determinista y serializable."""

    def __init__(self):
        self.counters = {prefix: 0 for prefix in PREFIXES}
        self.symbols = {}  # nombre -> {"alias": ..., "kind": ...}
        self.strings = {}  # alias -> literal original con delimitadores
        self.terms = {}  # termino -> alias
        self.files = {}  # nombre original -> nombre ofuscado
        self.reserved = set()
        self.created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        self._strings_by_literal = {}  # literal -> alias (indice interno)
        self.recursos = RecursosMapa()  # recursos de Android (etapa 11)

    # ------------------------------------------------------------------
    # Reserva
    # ------------------------------------------------------------------

    def reserve(self, names) -> None:
        """Nombres que ningun alias puede usar. Idempotente."""
        for name in names:
            if name:
                self.reserved.add(name)

    def _next_alias(self, prefix: str) -> str:
        """Siguiente alias libre del prefijo, saltando reservados."""
        while True:
            self.counters[prefix] += 1
            alias = _alias_format(prefix, self.counters[prefix])
            if alias not in self.reserved:
                return alias

    # ------------------------------------------------------------------
    # ensure_* (idempotentes)
    # ------------------------------------------------------------------

    def ensure_symbol(self, name: str, kind: str) -> str:
        """Alias estable para un nombre original; el kind se conserva."""
        name = _strip_backticks(name)
        entry = self.symbols.get(name)
        if entry is not None:
            return entry["alias"]
        prefix = KIND_TO_PREFIX.get(kind, "prop")
        alias = self._next_alias(prefix)
        self.symbols[name] = {"alias": alias, "kind": kind}
        return alias

    def bautizar(self, real: str, nuevo: str, kind: str) -> None:
        """Registra el nombre real que el humano eligio para un NEW_ de
        la IA: real -> alias nuevo (el mismo NEW_x). Desde aqui el
        codigo con `real` sale como NEW_x y NEW_x se restaura a `real`
        (10, seccion 6). Las validaciones viven en bautizo.py."""
        self.symbols[real] = {"alias": nuevo, "kind": kind}

    def bautizados(self) -> dict:
        """NEW_x -> nombre real de los NEW_ bautizados (orden estable)."""
        nombres = {}
        for name in sorted(self.symbols):
            alias = self.symbols[name]["alias"]
            if alias.startswith("NEW_"):
                nombres[alias] = name
        return nombres

    def ensure_string(self, literal: str) -> str:
        """Alias STR_n para un literal completo (con delimitadores)."""
        alias = self._strings_by_literal.get(literal)
        if alias is not None:
            return alias
        alias = self._next_alias("STR")
        self._strings_by_literal[literal] = alias
        self.strings[alias] = literal
        return alias

    def ensure_term(self, term: str) -> str:
        """Alias TERM_n para un termino sensible."""
        alias = self.terms.get(term)
        if alias is not None:
            return alias
        alias = self._next_alias("TERM")
        self.terms[term] = alias
        return alias

    def ensure_file(self, original: str, obfuscated: str) -> str:
        """Registra nombre de archivo original -> ofuscado. Idempotente."""
        existing = self.files.get(original)
        if existing is not None:
            return existing
        self.files[original] = obfuscated
        return obfuscated

    def next_file_alias(self) -> str:
        """Alias File_n para un archivo sin simbolo (04 D.6)."""
        return self._next_alias("File")

    def ensure_resource(self, tipo: str, nombre: str) -> str:
        """Alias res_<tipo>_<n> de un recurso de Android (04 I)."""
        return self.recursos.ensure(tipo, nombre, self.reserved)

    def resource_alias(self, tipo: str, nombre: str):
        """Alias de un recurso ya registrado; None si no existe."""
        return self.recursos.alias_de(tipo, nombre)

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------

    def original_of(self, alias: str):
        """Nombre original de un alias de simbolo; None si no existe."""
        for name, entry in self.symbols.items():
            if entry["alias"] == alias:
                return name
        return None

    def alias_of(self, name: str):
        """Alias de un simbolo ya registrado; None si no existe.

        Si el mapa tiene recursos de Android, tambien busca un recurso con
        ese nombre y las formas derivadas de los plugins de acceso a
        vistas (tvNombre de tv_nombre); asi el prompt usa el mismo alias.
        """
        entry = self.symbols.get(_strip_backticks(name))
        if entry is not None:
            return entry["alias"]
        if self.recursos.vacio():
            return None
        alias = self.recursos.buscar(name)
        if alias is not None:
            return alias
        from .android import acceso_vistas

        return acceso_vistas.alias_prosa(self, name)

    def term_of(self, alias: str):
        """Termino original de un alias TERM_n; None si no existe."""
        for term, term_alias in self.terms.items():
            if term_alias == alias:
                return term
        return None

    def string_of(self, alias: str):
        """Literal original de un alias STR_n; None si no existe."""
        return self.strings.get(alias)

    def is_alias(self, text: str) -> bool:
        """True si text tiene forma de alias (Cls1, fn2, CONST_1, ...)."""
        return _alias_parse(text) is not None

    # ------------------------------------------------------------------
    # Serializacion
    # ------------------------------------------------------------------

    def to_json(self) -> str:
        """Serializa el mapa; los contadores continuan al recargar."""
        data = {
            "version": MAP_VERSION,
            "created": self.created,
            "counters": dict(self.counters),
            "symbols": self.symbols,
            "strings": self.strings,
            "terms": self.terms,
            "files": self.files,
        }
        if not self.recursos.vacio():
            data.update(self.recursos.to_dict())
        return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "Mapping":
        """Carga el mapa; los contadores continuan al recargar."""
        data = json.loads(text)
        mapping = cls()
        mapping.created = data.get("created", mapping.created)
        for prefix, value in data.get("counters", {}).items():
            if prefix in mapping.counters:
                mapping.counters[prefix] = int(value)
        mapping.symbols = dict(data.get("symbols", {}))
        mapping.strings = dict(data.get("strings", {}))
        # Indice interno inverso para ensure_string idempotente.
        for alias, literal in mapping.strings.items():
            mapping._strings_by_literal[literal] = alias
        mapping.terms = dict(data.get("terms", {}))
        mapping.files = dict(data.get("files", {}))
        mapping.recursos = RecursosMapa.from_dict(data)
        return mapping
