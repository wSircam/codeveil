"""Parte del mapa del chat para recursos de Android (etapa 11).

Guarda (tipo, clave) -> alias res_<tipo>_<n> con un contador por tipo.
La clave es la forma de R del nombre (puntos -> guion bajo); si un
estilo se vio con puntos en el XML, se recuerda esa forma para
restaurar el XML. ensure es idempotente y salta los alias reservados.

En el JSON del mapa solo aparece si tiene algo: un mapa sin recursos
(Kotlin o Swift sin Android) serializa igual que antes de la etapa 11.
"""

from __future__ import annotations

from . import recursos


class RecursosMapa:
    """Alias de recursos por tipo, deterministas y serializables."""

    def __init__(self):
        self.por_tipo = {}  # tipo -> {clave: alias}
        self.contadores = {}  # tipo -> ultimo numero usado
        self.formas = {}  # alias -> forma con puntos (solo estilos)
        self._por_alias = {}  # alias -> (tipo, clave)

    def vacio(self) -> bool:
        return not self.por_tipo

    def _siguiente(self, tipo: str, reservados) -> str:
        while True:
            self.contadores[tipo] = self.contadores.get(tipo, 0) + 1
            alias = recursos.alias(tipo, self.contadores[tipo])
            if alias not in reservados:
                return alias

    def ensure(self, tipo: str, nombre: str, reservados=()) -> str:
        """Alias estable del recurso; los NEW_ no se ofuscan."""
        if recursos.es_nuevo(nombre):
            return nombre
        clave = recursos.clave(nombre)
        tabla = self.por_tipo.setdefault(tipo, {})
        alias = tabla.get(clave)
        if alias is None:
            alias = self._siguiente(tipo, reservados)
            tabla[clave] = alias
            self._por_alias[alias] = (tipo, clave)
        if nombre != clave:
            self.formas.setdefault(alias, nombre)
        return alias

    def alias_de(self, tipo: str, nombre: str):
        """Alias de un recurso ya registrado, o None."""
        return self.por_tipo.get(tipo, {}).get(recursos.clave(nombre))

    def nombres(self, tipo: str) -> list:
        """Claves registradas de un tipo (orden de registro)."""
        return list(self.por_tipo.get(tipo, {}))

    def buscar(self, nombre: str):
        """Alias de un nombre sin tipo (prosa): el primer tipo de PRIORIDAD."""
        clave = recursos.clave(nombre)
        for tipo in recursos.PRIORIDAD:
            alias = self.por_tipo.get(tipo, {}).get(clave)
            if alias is not None:
                return alias
        return None

    def original(self, alias: str, xml: bool = False):
        """Nombre original de un alias (forma de R o del XML), o None."""
        entrada = self._por_alias.get(alias)
        if entrada is None:
            return None
        if xml:
            return self.formas.get(alias, entrada[1])
        return entrada[1]

    def tabla(self, xml: bool = False) -> dict:
        """alias -> nombre original, para restaurar."""
        return {
            alias: (self.formas.get(alias, clave) if xml else clave)
            for alias, (_, clave) in sorted(self._por_alias.items())
        }

    def to_dict(self) -> dict:
        return {
            "resources": {tipo: dict(tabla) for tipo, tabla in self.por_tipo.items()},
            "res_counters": dict(self.contadores),
            "res_forms": dict(self.formas),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RecursosMapa":
        mapa = cls()
        for tipo, tabla in (data.get("resources") or {}).items():
            if tipo not in recursos.TIPOS or not isinstance(tabla, dict):
                continue
            mapa.por_tipo[tipo] = dict(tabla)
            for clave, alias in tabla.items():
                mapa._por_alias[alias] = (tipo, clave)
        for tipo, valor in (data.get("res_counters") or {}).items():
            if tipo in recursos.TIPOS:
                mapa.contadores[tipo] = int(valor)
        mapa.formas = dict(data.get("res_forms") or {})
        return mapa
