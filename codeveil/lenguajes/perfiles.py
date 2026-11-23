"""Perfiles de chat: que lenguajes acepta un chat (se elige al crearlo).

Un perfil agrupa los lenguajes que van juntos en un proyecto: en
Android, Kotlin y los layouts XML; en iOS, Swift. El perfil se fija al
crear el chat y no se cambia despues. Decide:
- que extensiones se aceptan en un envio (las demas son un error que no
  se puede forzar);
- que listas base de la allowlist pueden activarse (nunca las de un
  lenguaje fuera del perfil);
- como se describe el envio en el mensaje de sistema del modo API.

Agregar un perfil: crear su Perfil aqui (o en otro modulo) y llamar a
registrar() en _cargar(). Los lenguajes que nombra deben estar en el
registro de lenguajes (codeveil/lenguajes). No hay que tocar nada mas:
el servidor, la pagina y la validacion leen el registro.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import extension, por_id, por_nombre_archivo

DEFECTO = "android"


@dataclass(frozen=True)
class Profile:
    """Un perfil de chat: id estable, nombre visible y lenguajes."""

    id: str
    nombre: str
    # Ids de lenguaje del registro, en orden (el primero es el principal).
    lenguajes: tuple
    # Mensaje de sistema (templates/sistema_api.md): como se nombran los
    # lenguajes, las etiquetas de bloque, un archivo nuevo de ejemplo y
    # lineas extra de reglas propias del perfil.
    sistema_lenguajes: str
    sistema_etiquetas: str
    sistema_ejemplo: str
    sistema_extra: tuple = ()

    def extensiones(self) -> list:
        """Extensiones aceptadas, en el orden de sus lenguajes."""
        return [ext for ident in self.lenguajes for ext in por_id(ident).extensiones]

    def acepta(self, nombre_archivo: str) -> bool:
        """True si el archivo es de un lenguaje del perfil."""
        lenguaje = por_nombre_archivo(nombre_archivo)
        return lenguaje is not None and lenguaje.id in self.lenguajes

    def mensaje_no_permitida(self, nombre_archivo: str) -> str:
        """Error claro para un archivo fuera del perfil (sin el nombre)."""
        return "este chat es %s: %s no esta permitido (admite %s)" % (
            self.nombre,
            extension(nombre_archivo) or "un archivo sin extension",
            ", ".join(self.extensiones()),
        )


ANDROID = Profile(
    id="android",
    nombre="Android (Kotlin, Java, Gradle + XML)",
    lenguajes=("kotlin", "java", "groovy", "xml"),
    sistema_lenguajes="Kotlin, Java, scripts de Gradle y layouts XML de Android",
    sistema_etiquetas="kotlin, java, groovy o xml",
    sistema_ejemplo="NEW_idioma, NEW_Cls.kt o @+id/NEW_tv_aviso",
    sistema_extra=(
        "- Los recursos de Android aparecen como res_id_N, res_string_N,"
        " res_layout_N, etc. (en View Binding se ven como resIdN y"
        " ResLayoutNBinding). Usalos tal cual.",
    ),
)

IOS = Profile(
    id="ios",
    nombre="iOS (Swift)",
    lenguajes=("swift",),
    sistema_lenguajes="Swift",
    sistema_etiquetas="swift",
    sistema_ejemplo="NEW_idioma o NEW_Cls.swift",
)

_REGISTRO = {}


def registrar(perfil: Profile) -> None:
    """Agrega un perfil (orden de registro estable)."""
    for ident in perfil.lenguajes:
        if por_id(ident) is None:
            raise ValueError("perfil con lenguaje desconocido: %s" % ident)
    _REGISTRO[perfil.id] = perfil


def todos() -> list:
    """Perfiles registrados en orden estable."""
    return list(_REGISTRO.values())


def por_id_perfil(identificador: str):
    """Perfil por id, o None."""
    return _REGISTRO.get((identificador or "").strip().lower())


def defecto() -> Profile:
    """Perfil por defecto (Android)."""
    return _REGISTRO[DEFECTO]


def de_chat(chat) -> Profile:
    """Perfil de un chat; el por defecto si el campo falta o no existe."""
    return por_id_perfil(getattr(chat, "perfil", "")) or defecto()


def para_config() -> list:
    """Lista para /api/config: [{id, nombre, extensiones}]."""
    return [
        {"id": perfil.id, "nombre": perfil.nombre, "extensiones": perfil.extensiones()}
        for perfil in _REGISTRO.values()
    ]


def _cargar() -> None:
    """Registra los perfiles incluidos (Android primero)."""
    registrar(ANDROID)
    registrar(IOS)


_cargar()
