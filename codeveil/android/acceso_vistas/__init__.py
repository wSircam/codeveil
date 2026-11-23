"""Plugins de acceso a vistas de Android (etapa 11, 04_I).

Cada forma de llegar a una vista desde el codigo (View Binding,
findViewById, ...) vive en su propio modulo de esta carpeta. El nucleo
no conoce ninguna: solo llama a los metodos de AccesoVistas de los
plugins activos. Lo comun a Android (R.<tipo>.<nombre> y los recursos
del XML) NO es un plugin: vive en android/codigo.py y lenguajes/xml*.

Registro: se descubren solos todos los modulos de esta carpeta que
exponen `PLUGIN` (una instancia de AccesoVistas), en orden alfabetico
del nombre del modulo. Por defecto todos estan activos; la clave
opcional `view_access` (antes `acceso_vistas`) de config.json (lista de
nombres) limita los activos. Un nombre desconocido se ignora.

Como agregar un plugin (ejemplo HIPOTETICO, no implementado:
data_binding.py):

    1. Crear acceso_vistas/data_binding.py con
           class DataBinding(AccesoVistas):
               nombre = "data_binding"
       y redefinir solo lo que haga falta, por ejemplo
       ofuscar_valor_xml para las expresiones "@{vm.nombre}" de los
       layouts, ofuscar_ident si agrega formas en Kotlin, y
       alias_restaurar / alias_prosa / es_alias / es_nuevo para sus
       formas derivadas de un alias de recurso o de un nombre NEW_.
    2. Al final del modulo: PLUGIN = DataBinding()
    3. Nada mas: no se toca el nucleo ni esta lista; el plugin queda
       activo por defecto y se puede apagar con config.json.
"""

from __future__ import annotations

import importlib
import os
import pkgutil


class AccesoVistas:
    """Interfaz de un plugin. Cada metodo tiene un valor neutro."""

    # Nombre del plugin (el de config.json "view_access").
    nombre = ""
    # Nombres del framework que se dejan sin ofuscar si el plugin esta
    # activo y el envio trae Kotlin o XML (por ejemplo findViewById).
    nombres_framework = frozenset()

    def ofuscar_ident(self, tokens, indice, ctx):
        """Kotlin: texto ofuscado para el IDENT tokens[indice], o None si
        el plugin no lo reconoce (entonces sigue la regla general)."""
        return None

    def ofuscar_valor_xml(self, atributo, cuerpo, ctx):
        """XML: valor ofuscado (sin comillas) de un atributo, o None."""
        return None

    def alias_restaurar(self, mapping) -> dict:
        """Formas derivadas alias -> original para restaurar codigo."""
        return {}

    def alias_prosa(self, mapping, palabra):
        """Alias de una forma derivada escrita en el prompt, o None."""
        return None

    def es_alias(self, nombre) -> bool:
        """True si nombre tiene la forma de un alias derivado del plugin
        (para avisar de alias desconocidos al restaurar)."""
        return False

    def es_nuevo(self, nombre) -> bool:
        """True si nombre es la forma derivada de un nombre NEW_ de la IA
        (NEWTvAviso de NEW_tv_aviso): nunca se ofusca y al restaurar se
        cuenta en new_names."""
        return False


_REGISTRO = []
_CONFIG = {"clave": None, "valor": None}


def registrados() -> list:
    """Todos los plugins de la carpeta, en orden del nombre del modulo."""
    if not _REGISTRO:
        carpeta = os.path.dirname(os.path.abspath(__file__))
        for info in sorted(pkgutil.iter_modules([carpeta]), key=lambda m: m.name):
            modulo = importlib.import_module("%s.%s" % (__name__, info.name))
            plugin = getattr(modulo, "PLUGIN", None)
            if isinstance(plugin, AccesoVistas):
                _REGISTRO.append(plugin)
    return list(_REGISTRO)


def _nombres_configurados():
    """Lista `view_access` de config.json (None: todos; la clave antigua
    `acceso_vistas` tambien se acepta, via config.load_config). Se relee solo
    si el archivo cambia."""
    from ...config import default_home, load_config

    ruta = default_home() / "config.json"
    try:
        clave = (str(ruta), os.stat(ruta).st_mtime_ns)
    except OSError:
        clave = (str(ruta), None)
    if _CONFIG["clave"] != clave:
        _CONFIG["clave"] = clave
        _CONFIG["valor"] = load_config(default_home()).get("view_access")
    return _CONFIG["valor"]


def activos(nombres=None) -> list:
    """Plugins activos: los de `nombres` o los de config.json (todos si la
    clave no esta o no es una lista)."""
    if nombres is None:
        nombres = _nombres_configurados()
    todos = registrados()
    if not isinstance(nombres, (list, tuple)):
        return todos
    pedidos = set(str(nombre) for nombre in nombres)
    return [plugin for plugin in todos if plugin.nombre in pedidos]


def nombres_framework() -> frozenset:
    """Union de los nombres del framework de los plugins activos."""
    nombres = set()
    for plugin in activos():
        nombres.update(plugin.nombres_framework)
    return frozenset(nombres)


def alias_restaurar(mapping) -> dict:
    """Formas derivadas de todos los plugins activos (alias -> original)."""
    tabla = {}
    for plugin in activos():
        for alias, original in plugin.alias_restaurar(mapping).items():
            tabla.setdefault(alias, original)
    return tabla


def alias_prosa(mapping, palabra):
    """Alias de una forma derivada en el prompt, o None."""
    for plugin in activos():
        alias = plugin.alias_prosa(mapping, palabra)
        if alias is not None:
            return alias
    return None


def forma(nombre):
    """"nuevo" si algun plugin activo lo reconoce como forma de un NEW_,
    "alias" si como forma de alias, o None."""
    plugins = activos()
    if any(plugin.es_nuevo(nombre) for plugin in plugins):
        return "nuevo"
    if any(plugin.es_alias(nombre) for plugin in plugins):
        return "alias"
    return None
