"""Allowlist: decide que nombres se dejan sin ofuscar.

Lo que esta en la allowlist se deja igual; todo lo demas se ofusca.
Orden de decision de keeps(name) (04 B): el termino sensible gana a todo,
luego force_obfuscate, luego los nombres NEW_, luego las listas (incluida la de nombres
comunes/genericos), luego los
nombres cortos.

Las listas base son por lenguaje (data/base/<lenguaje>/, ver
codeveil/lenguajes). Una Allowlist tiene lenguajes activos: solo sus
listas base cuentan. Sin lenguajes explicitos el activo es Kotlin;
obfuscate activa los lenguajes de los bloques del envio (todos juntos,
para que un nombre tenga una sola decision en todo el envio).
"""

from __future__ import annotations

import copy
import os
import re

from . import lenguajes

NEW_NAME_RE = re.compile(r"^NEW_[A-Za-z0-9_]+$")

# Listas comunes a todos los lenguajes, en orden de busqueda.
_COMMON_CATEGORIES = ("comun", "equipo", "usuario")


def _read_names(path: str) -> list:
    """Lee un nombre por linea; ignora vacias y comentarios. Nunca lanza."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    names = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        names.append(stripped)
    return names


class Allowlist:
    """Listas de nombres que se dejan sin ofuscar, con su categoria."""

    def __init__(
        self,
        lists: dict = None,
        package_prefixes: dict = None,
        terms: tuple = (),
        force_obfuscate: frozenset = frozenset(),
        extra_keep: frozenset = frozenset(),
        keep_short_names: bool = True,
        max_short_len: int = 2,
        base: dict = None,
        lenguajes_activos: tuple = (),
    ) -> None:
        """Constructor interno; usar load_default para cargar desde data/.

        lists: listas comunes {categoria: {nombre: categoria}} (equipo,
        usuario). base: {lenguaje: ((categoria, {nombre: categoria}), ...)}
        en orden de busqueda. package_prefixes: {lenguaje: (prefijos)}.
        """
        self._lists = lists if lists is not None else {}
        self._base = base if base is not None else {}
        self._package_prefixes = package_prefixes if package_prefixes is not None else {}
        self._explicit = tuple(lenguajes_activos)
        # Terminos tal como se dieron (para el mapa) y en minusculas para
        # la comparacion sin distinguir mayusculas de keeps.
        self._terms_original = tuple(terms)
        self._terms = tuple(term.lower() for term in terms)
        self._force_obfuscate = frozenset(force_obfuscate)
        self._extra_keep = frozenset(extra_keep)
        self._keep_short_names = keep_short_names
        self._max_short_len = max_short_len
        # Nombres agregados por los plugins de acceso a vistas (04 I).
        self._plugin = {}

    @classmethod
    def load_default(
        cls,
        equipos=(),
        extra_keep=(),
        force_obfuscate=(),
        terms=(),
        home=None,
        keep_short_names: bool = True,
        max_short_len: int = 2,
        lenguajes_activos=(),
    ) -> "Allowlist":
        """Carga data/base/<lenguaje>, data/equipos y home/usuario.txt."""
        data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        base = {}
        prefixes = {}
        for lenguaje in lenguajes.todos():
            folder = os.path.join(data_dir, "base", lenguaje.datos)
            base[lenguaje.id] = tuple(
                (category, {name: category for name in _read_names(os.path.join(folder, filename))})
                for category, filename in lenguaje.listas
            )
            if lenguaje.prefijos_paquete:
                prefixes[lenguaje.id] = tuple(
                    _read_names(os.path.join(folder, lenguaje.prefijos_paquete))
                )
        lists = {}
        # Nombres genericos de bajo valor (data/base/comunes.txt): todos los lenguajes.
        lists["comun"] = {
            name: "comun"
            for name in _read_names(os.path.join(data_dir, "base", "comunes.txt"))
        }
        equipo_names = {}
        for equipo in equipos:
            path = os.path.join(data_dir, "equipos", str(equipo) + ".txt")
            for name in _read_names(path):
                equipo_names.setdefault(name, "equipo")
        lists["equipo"] = equipo_names
        usuario_names = {}
        if home:
            usuario_path = os.path.join(str(home), "usuario.txt")
            for name in _read_names(usuario_path):
                usuario_names.setdefault(name, "usuario")
        lists["usuario"] = usuario_names
        return cls(
            lists=lists,
            package_prefixes=prefixes,
            terms=terms,
            force_obfuscate=frozenset(force_obfuscate),
            extra_keep=frozenset(extra_keep),
            keep_short_names=keep_short_names,
            max_short_len=max_short_len,
            base=base,
            lenguajes_activos=lenguajes_activos,
        )

    @property
    def lenguajes_explicitos(self) -> tuple:
        """Lenguajes activados explicitamente (vacio: Kotlin por defecto)."""
        return self._explicit

    @property
    def lenguajes(self) -> tuple:
        """Lenguajes activos: los explicitos o Kotlin por defecto."""
        return self._explicit or (lenguajes.DEFECTO,)

    def con_lenguajes(self, ids) -> "Allowlist":
        """Copia que comparte las listas con otros lenguajes activos."""
        copia = copy.copy(self)
        copia._explicit = tuple(ids)
        return copia

    def con_extra(self, categoria: str, nombres) -> "Allowlist":
        """Copia que ademas deja los nombres dados (con esa categoria)."""
        copia = copy.copy(self)
        copia._plugin = dict(self._plugin)
        for nombre in nombres:
            copia._plugin.setdefault(nombre, categoria)
        return copia

    def _in_lists(self, name: str) -> str | None:
        """Categoria de la primera lista que contiene el nombre, o None."""
        for lenguaje in self.lenguajes:
            for category, names in self._base.get(lenguaje, ()):
                if name in names:
                    return category
        for category in _COMMON_CATEGORIES:
            if name in self._lists.get(category, {}):
                return category
        if name in self._plugin:
            return self._plugin[name]
        if name in self._extra_keep:
            return "extra"
        return None

    @property
    def terms(self) -> tuple:
        """Terminos sensibles tal como se dieron (con su caso original)."""
        return self._terms_original

    def keeps(self, name: str) -> bool:
        """True si el nombre se deja sin ofuscar (04 B, orden de decision)."""
        if not name:
            return False
        lowered = name.lower()
        for term in self._terms:
            if term and term in lowered:
                return False
        if name in self._force_obfuscate:
            return False
        if NEW_NAME_RE.match(name):
            return True
        if self._in_lists(name) is not None:
            return True
        if self._keep_short_names and len(name) <= self._max_short_len:
            return True
        return False

    def keeps_package(self, dotted: str) -> bool:
        """True si la ruta de paquete empieza con un prefijo permitido."""
        candidate = dotted + "."
        for lenguaje in self.lenguajes:
            for prefix in self._package_prefixes.get(lenguaje, ()):
                if candidate.startswith(prefix):
                    return True
        return False

    def category_of(self, name: str) -> str | None:
        """Categoria del nombre para el reporte, o None si se ofusca."""
        if NEW_NAME_RE.match(name):
            return "nuevo"
        category = self._in_lists(name)
        if category is not None:
            return category
        if self._keep_short_names and len(name) <= self._max_short_len:
            return "corto"
        return None
