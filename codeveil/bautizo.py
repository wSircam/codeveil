"""Bautizar un NEW_ de la IA con su nombre real (10, seccion 6).

La IA inventa nombres nuevos con el prefijo NEW_ (NEW_job). El humano
elige el nombre real (drainJob) y la herramienta lo registra en el mapa
del chat como un simbolo mas cuyo alias es el mismo NEW_x:

    mapping.symbols["drainJob"] = {"alias": "NEW_job", "kind": "prop"}

Asi la ida y la vuelta quedan consistentes sin tocar la ofuscacion:
- las respuestas guardadas (ofuscadas en disco) y las futuras se
  restauran con drainJob, porque NEW_job ya es un alias conocido;
- el codigo o el mensaje del humano con drainJob sale como NEW_job
  (ensure_symbol devuelve el alias guardado): drainJob nunca viaja;
- si el humano todavia manda NEW_job (no lo renombro en su proyecto),
  viaja tal cual y el chequeo de ida y vuelta lo da por equivalente.

Validaciones: NEW_x con forma valida y sin bautizar; el nombre real es
un identificador ASCII que no empieza con NEW_, no tiene forma de alias,
no es palabra reservada ni un nombre que la allowlist deja en claro
(viajaria sin ofuscar), no es un termino sensible y no esta ya en el
mapa (con otro alias).
"""

from __future__ import annotations

import re

from .allowlist import NEW_NAME_RE
from .chats import ChatError
from .textproc import Options, _shape_kind

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_LARGO = 120


def validar(chat, nuevo: str, real: str, allowlist=None) -> str:
    """Devuelve el nombre real limpio o lanza ChatError con un mensaje
    claro para la pagina."""
    nuevo = (nuevo or "").strip()
    real = (real or "").strip()
    mapping = chat.mapping
    if not NEW_NAME_RE.match(nuevo):
        raise ChatError("nombre NEW_ invalido")
    ya = mapping.assigned_new_names().get(nuevo)
    if ya is not None:
        raise ChatError("%s ya tiene nombre real: %s" % (nuevo, ya))
    if not real:
        raise ChatError("escribe el nombre real")
    if len(real) > MAX_LARGO or not IDENT_RE.match(real):
        raise ChatError(
            "nombre real invalido: solo letras, digitos y _, sin empezar con digito"
        )
    if real.startswith("NEW_"):
        raise ChatError("el nombre real no puede empezar con NEW_")
    if mapping.is_alias(real):
        raise ChatError("el nombre real tiene forma de alias (%s)" % real)
    if real in mapping.symbols:
        raise ChatError("%s ya es un nombre del chat (alias %s)"
                        % (real, mapping.symbols[real]["alias"]))
    terminos = [t.lower() for t in list(chat.terms) + list(mapping.terms) if t]
    if any(t in real.lower() for t in terminos):
        raise ChatError("el nombre real contiene un termino sensible")
    if allowlist is None:
        from .carpeta import _build_allowlist

        allowlist = _build_allowlist(chat, Options())
    categoria = allowlist.category_of(real)
    if categoria == "keywords":
        raise ChatError("%s es una palabra reservada del lenguaje" % real)
    if allowlist.keeps(real):
        raise ChatError(
            "%s es un nombre publico (%s): viajaria sin ofuscar; elige otro"
            % (real, categoria or "allowlist")
        )
    return real


def bautizar(chat, nuevo: str, real: str, allowlist=None) -> str:
    """Valida y registra NEW_x -> real en el mapa del chat. Si NEW_x
    estaba marcado como ignorado, deja de estarlo (ya tiene nombre).
    No guarda: lo hace quien llama. Devuelve el nombre real."""
    real = validar(chat, nuevo, real, allowlist)
    nuevo = nuevo.strip()
    chat.mapping.assign_new_name(real, nuevo, _shape_kind(real))
    if nuevo in chat.resolved_new:
        chat.resolved_new.remove(nuevo)
    return real
