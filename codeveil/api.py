"""Modo API directa en chats (etapa 7, version simplificada).

La herramienta arma la conversacion ofuscada y la envia ella misma al
modelo configurado (proveedor.py). No toca la carpeta de trabajo.

Conversacion: un mensaje de sistema fijo (templates/sistema_api.md) y
los turnos previos del chat como mensajes user/assistant. Los mensajes
del humano se reofuscan con el mapa actual (transform_prose) en cada
envio; el codigo viaja ya ofuscado. El turno nuevo lleva el prompt
ofuscado y cada snippet como bloque ``` con su nombre de archivo alias.
Desde un turno marcado rebuild=true la conversacion empieza de nuevo.
Con resumen=True el rebuild pide antes al modelo un resumen de lo
hablado (templates/resumen_api.md) y lo incluye en el mensaje
reconstruido; queda en meta["resumen"] del turno rebuild.

Red de seguridad igual que en carpeta: ida y vuelta por fragmento (no
se puede forzar) y escaneo de fugas sobre todo el texto del humano que
sale (sin force no se envia). La respuesta se guarda ofuscada; se
restaura al servirla (respuesta.py).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections import OrderedDict
from dataclasses import dataclass, field

from .carpeta import (
    _build_allowlist,
    _commit,
    _file_alias,
    _next_block_id,
    _scan_written_text,
    _validate_envio,
)
from . import lenguajes
from .lenguajes import perfiles
from .chats import (
    ARCHIVED_MESSAGE,
    STATUS_ACTIVE,
    BlockRecord,
    ChatError,
    Turn,
    normalize_text,
    now_iso,
)
from .obfuscate import Block, InputDoc, obfuscate
from .envivo import LiveStream
from .proveedor import ProviderError, leer_api_key, llamar_completo, resolver
from .proveedor_stream import llamar_en_vivo
from .report import check_roundtrip
from .respuesta import restaurar
from .template import load_api_resumen, load_api_system
from .views import report_view
from .textproc import Options, Report, transform_prose

SIN_MENSAJE = "(sin mensaje nuevo; revisa los archivos)"
SIN_MENSAJE_REBUILD = (
    "(contexto recreado: retoma el objetivo con los archivos de arriba)"
)
TITULO_RESUMEN = "Resumen de la conversacion anterior:"
MSG_FUGAS = "fugas detectadas: revisa el reporte"
MSG_RESUMEN = "no se pudo obtener el resumen (el chat no cambio): "
BACKTICKS_RE = re.compile(r"`{3,}")


@dataclass
class ApiResult:
    """Resultado de previsualizar o enviar en modo API."""

    ok: bool
    report: Report
    sistema: str = ""
    mensajes: list = field(default_factory=list)
    texto: str = ""
    error: str = None
    bloquea: bool = False
    proveedor: str = ""
    modelo: str = ""
    respuesta: dict = None
    tokens: dict = None
    tokens_resumen: dict = None


def _lang(alias: str) -> str:
    """Etiqueta del bloque cercado segun la extension ("" si no tiene)."""
    if not lenguajes.extension(alias):
        return ""
    lenguaje = lenguajes.por_nombre_archivo(alias)
    return lenguaje.id if lenguaje is not None else ""


def _cercar(alias: str, code: str) -> str:
    """Bloque cercado con su nombre de archivo alias en la linea previa."""
    largo = max([3] + [len(m) + 1 for m in BACKTICKS_RE.findall(code or "")])
    cerco = "`" * largo
    return "Archivo: %s\n%s%s\n%s\n%s" % (alias, cerco, _lang(alias), code, cerco)


def _contenido_usuario(objetivo, mensaje, enviados, sin_cambios, vacio,
                       resumen=None) -> str:
    """Texto de un turno del humano tal como viaja (ya ofuscado).

    resumen: el de un rebuild con resumen (ofuscado), tras el objetivo.
    """
    partes = []
    if objetivo is not None and objetivo.strip():
        partes.append("Objetivo: " + objetivo.strip())
    if isinstance(resumen, str) and resumen.strip():
        partes.append(TITULO_RESUMEN + "\n" + resumen.strip())
    partes.append((mensaje or "").strip() or vacio)
    for alias, code in enviados:
        partes.append(_cercar(alias, code))
    if sin_cambios:
        partes.append("Sin cambios desde el envio anterior: " + ", ".join(sin_cambios))
    return "\n\n".join(partes)


def _anexar(mensajes: list, role: str, content: str) -> None:
    """Agrega un mensaje; dos seguidos del mismo rol se unen."""
    if mensajes and mensajes[-1]["role"] == role:
        mensajes[-1]["content"] += "\n\n" + content
    else:
        mensajes.append({"role": role, "content": content})


def _alias_api(base: str, numero: int) -> str:
    """Segundo bloque de un mismo archivo: Cls1.kt #2 (10, seccion 7)."""
    return base if numero <= 1 else "%s #%d" % (base, numero)


def _aplicar_fragmentos(work, fragments, obf_blocks, allowlist, turno_n) -> dict:
    """Crea o actualiza bloques en la copia del chat; clasifica cada uno."""
    nuevos, actualizados, sin_cambios, enviados = [], [], [], []
    for fragment, obf in zip(fragments, obf_blocks):
        label = fragment.label or ""
        record = next(
            (r for r in work.blocks if r.filename_real == fragment.filename
             and r.label == label and not r.deleted),
            None,
        )
        if record is None:
            base = _file_alias(fragment.filename, work.mapping, allowlist)
            usados = sum(
                1 for r in work.blocks
                if r.filename_real == fragment.filename and not r.deleted
            )
            record = BlockRecord(
                block_id=_next_block_id(work),
                filename_real=fragment.filename,
                label=label,
                file_alias=_alias_api(base, usados + 1),
            )
            work.blocks.append(record)
            nuevos.append(record.file_alias)
        else:
            last = record.last_version()
            if last is not None and normalize_text(obf.code) == normalize_text(last.obf_text):
                sin_cambios.append(record.file_alias)
                continue
            actualizados.append(record.file_alias)
        record.add_version("humano", obf.code, turno_n)
        enviados.append([record.file_alias, obf.code])
    return {
        "nuevos": nuevos,
        "actualizados": actualizados,
        "sin_cambios": sin_cambios,
        "enviados": enviados,
    }


def _historial(work, goal_obf, reofuscar) -> list:
    """Turnos previos como mensajes user/assistant desde el ultimo rebuild."""
    inicio = 0
    for indice, turn in enumerate(work.turns):
        if turn.role == "mensaje" and turn.meta.get("rebuild"):
            inicio = indice
    mensajes = []
    for turn in work.turns[inicio:]:
        if turn.role == "mensaje":
            primero = not any(m["role"] == "user" for m in mensajes)
            rebuild = bool(turn.meta.get("rebuild"))
            contenido = _contenido_usuario(
                goal_obf if primero else None,
                reofuscar(turn.text),
                [tuple(item) for item in turn.meta.get("enviados") or []],
                [] if rebuild else list(turn.meta.get("sin_cambios") or []),
                SIN_MENSAJE_REBUILD if rebuild else SIN_MENSAJE,
                turn.meta.get("resumen") if rebuild else None,
            )
            _anexar(mensajes, "user", contenido)
        else:
            _anexar(mensajes, "assistant", turn.text or "")
    return mensajes


def _componer(work, message, fragments, options, allowlist, rebuild,
              con_resumen=False, resumen=None) -> dict:
    """Ofusca, chequea y arma la conversacion completa sobre la copia.

    ChatError si falla la ida y vuelta (no se puede forzar). Muta work:
    mapa y versiones de bloque del turno nuevo.

    Rebuild con con_resumen: arma tambien "pedido_resumen" (el historial
    tal como viajaria hoy mas la instruccion de resumen) y lo incluye en
    el escaneo de fugas. resumen (ofuscado, ya obtenido) va en el
    mensaje reconstruido y tambien se escanea.
    """
    doc = InputDoc(
        prompt=message,
        blocks=[Block(f.filename, f.code) for f in fragments],
        terms=list(work.terms),
    )
    result = obfuscate(doc, options, mapping=work.mapping, allowlist=allowlist)
    for fragment, obf in zip(fragments, result.doc.blocks):
        failure = check_roundtrip(
            fragment.code, obf.code, work.mapping,
            lenguajes.para_archivo(fragment.filename),
        )
        if failure is not None:
            raise ChatError(failure)
    turno_n = len(work.turns) + 1
    plan = _aplicar_fragmentos(work, fragments, result.doc.blocks, allowlist, turno_n)
    prose_report = Report()

    def reofuscar(texto):
        return transform_prose(texto or "", work.mapping, allowlist, options, prose_report)

    goal_obf = reofuscar(work.goal)
    mensajes = [] if rebuild else _historial(work, goal_obf, reofuscar)
    pedido_resumen = None
    if rebuild and con_resumen:
        pedido_resumen = _historial(work, goal_obf, reofuscar)
        if pedido_resumen:
            _anexar(pedido_resumen, "user", load_api_resumen())
        else:
            pedido_resumen = None
    enviados = plan["enviados"]
    if rebuild:
        enviados = [
            [r.file_alias, r.last_version().obf_text]
            for r in work.blocks if not r.deleted and r.versions
        ]
    primero = not any(m["role"] == "user" for m in mensajes)
    _anexar(mensajes, "user", _contenido_usuario(
        goal_obf if primero else None,
        result.doc.prompt,
        enviados,
        [] if rebuild else plan["sin_cambios"],
        SIN_MENSAJE_REBUILD if rebuild else SIN_MENSAJE,
        resumen if rebuild else None,
    ))
    sistema = load_api_system(perfiles.de_chat(work))
    salida = "\n\n".join([sistema] + [m["content"] for m in mensajes if m["role"] == "user"])
    if pedido_resumen:
        salida += "\n\n" + "\n\n".join(
            m["content"] for m in pedido_resumen if m["role"] == "user"
        )
    report = result.report
    _scan_written_text(salida, work, message, report, prose_report)
    plan["enviados"] = enviados
    return {"report": report, "sistema": sistema, "mensajes": mensajes, "plan": plan,
            "pedido_resumen": pedido_resumen, "prompt_obf": result.doc.prompt}


def render_conversacion(sistema: str, mensajes: list) -> str:
    """Texto legible de lo que se envia (vista previa)."""
    partes = ["=== system ===\n" + sistema]
    for mensaje in mensajes:
        partes.append("=== %s ===\n%s" % (mensaje["role"], mensaje["content"]))
    return "\n\n".join(partes)


def _validar(chat, message, fragments, rebuild) -> str:
    """Validacion del envio; un rebuild puede ir sin mensaje ni snippets."""
    if rebuild and not (message or "").strip() and not fragments:
        if chat.status != STATUS_ACTIVE:
            raise ChatError(ARCHIVED_MESSAGE)
        return ""
    return _validate_envio(chat, message, fragments)


MAX_RAZONAMIENTO = 200 * 1024
AVISO_RAZONAMIENTO = "\n[... razonamiento truncado ...]"


def _acotar_razonamiento(razon: str) -> str:
    """Tope de tamano del razonamiento guardado (200 KB), con aviso."""
    if len(razon.encode("utf-8")) <= MAX_RAZONAMIENTO:
        return razon
    corte = razon.encode("utf-8")[:MAX_RAZONAMIENTO].decode("utf-8", "ignore")
    return corte + AVISO_RAZONAMIENTO


MAX_RESUMEN = 64 * 1024
AVISO_RESUMEN = "\n[... resumen truncado ...]"

# Resumenes ya pagados y aun no usados (en memoria del proceso): si el
# rebuild no sale (fugas sin force, error del proveedor en la segunda
# llamada), el reintento con el MISMO pedido reusa el resumen en vez de
# pagarlo de nuevo. La clave es un hash del pedido exacto (chat,
# proveedor, modelo, sistema y mensajes): si el historial cambia, se
# vuelve a pedir. Reiniciar el servidor lo vacia.
MAX_RESUMENES_PENDIENTES = 16
_RESUMENES_PENDIENTES = OrderedDict()


def _clave_resumen(chat_id, destino, sistema, mensajes) -> str:
    datos = json.dumps([chat_id, destino.nombre, destino.modelo, sistema, mensajes],
                       sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(datos.encode("ascii")).hexdigest()


def _guardar_resumen_pendiente(clave, resumen, uso) -> None:
    _RESUMENES_PENDIENTES[clave] = (resumen, dict(uso) if uso else None)
    _RESUMENES_PENDIENTES.move_to_end(clave)
    while len(_RESUMENES_PENDIENTES) > MAX_RESUMENES_PENDIENTES:
        _RESUMENES_PENDIENTES.popitem(last=False)


def _acotar_resumen(resumen: str) -> str:
    """Tope de tamano del resumen guardado (64 KB), con aviso."""
    resumen = (resumen or "").strip()
    if len(resumen.encode("utf-8")) <= MAX_RESUMEN:
        return resumen
    corte = resumen.encode("utf-8")[:MAX_RESUMEN].decode("utf-8", "ignore")
    return corte + AVISO_RESUMEN


def _obtener_resumen(chat, destino, key, sistema, pedido):
    """(resumen ofuscado, uso, clave): del cache o de una llamada nueva.

    ProviderError si la llamada falla (nada cambia).
    """
    clave = _clave_resumen(chat.id, destino, sistema, pedido)
    guardado = _RESUMENES_PENDIENTES.get(clave)
    if guardado is not None:
        return guardado[0], guardado[1], clave
    texto, uso, _ = llamar_completo(destino, key, sistema, pedido)
    resumen = _acotar_resumen(texto)
    _guardar_resumen_pendiente(clave, resumen, uso)
    return resumen, uso, clave


def preview_turn_api(chat, message, fragments, options=None, rebuild=False) -> ApiResult:
    """Vista previa: exactamente lo que se enviaria, sin efectos."""
    options = options or Options()
    message = _validar(chat, message, fragments, rebuild)
    work = copy.deepcopy(chat)
    allowlist = _build_allowlist(work, options, fragments)
    try:
        compuesto = _componer(work, message, fragments, options, allowlist, rebuild)
    except ChatError as error:
        return ApiResult(ok=False, report=Report(), error=str(error), bloquea=True)
    report = compuesto["report"]
    return ApiResult(
        ok=not report.errors,
        report=report,
        sistema=compuesto["sistema"],
        mensajes=compuesto["mensajes"],
        texto=render_conversacion(compuesto["sistema"], compuesto["mensajes"]),
        error=MSG_FUGAS if report.errors else None,
    )


MAX_ITEMS_REVISION = 200


def _revision_guardada(report) -> dict:
    """Reporte de revision para guardar en el meta del turno (el panel
    derecho lo muestra por chat). Mismo dict que la pagina ya recibe, con
    las listas acotadas; solo nombres que ya estan en el mapa del chat y
    mensajes genericos, nada de texto del usuario."""
    vista = report_view(report)
    for clave in ("new_in_prompt", "plain_words_matching", "declared_but_kept",
                  "errors", "warnings"):
        vista[clave] = vista[clave][:MAX_ITEMS_REVISION]
    vista["kept"] = {cat: items[:MAX_ITEMS_REVISION]
                     for cat, items in vista["kept"].items()}
    return vista


def _llamar(destino, key, compuesto, mapping, al_avanzar):
    """Llamada final al modelo: en vivo si el modelo lo pide y hay a quien
    avisar; si no, la llamada completa de siempre."""
    if al_avanzar is None or destino.razonamiento_mostrar != "live":
        return llamar_completo(destino, key, compuesto["sistema"], compuesto["mensajes"])
    vivo = LiveStream(mapping, al_avanzar)
    resultado = llamar_en_vivo(destino, key, compuesto["sistema"], compuesto["mensajes"],
                               vivo.delta)
    vivo.terminar()
    return resultado


def send_turn_api(chat, message, fragments, options, config, home,
                  proveedor=None, modelo=None, force=False, rebuild=False,
                  store=None, resumen=False, al_avanzar=None, titulo=None) -> ApiResult:
    """Envia un turno al modelo y guarda mensaje y respuesta (ofuscada).

    Con fugas y force=False no envia. Falla de ida y vuelta: ChatError.
    Error del proveedor: ok=False con un mensaje generico; el chat no
    cambia. Nunca escribe en workspace_root.

    rebuild con resumen=True: primero pide el resumen de lo hablado
    (mismo sistema, historial actual e instruccion de resumen); si esa
    llamada falla, nada cambia. Despues hace el rebuild con el resumen
    en el mensaje reconstruido (meta["resumen"], meta["tokens_resumen"]).

    al_avanzar(tipo, datos): si se da y el modelo tiene "Razonamiento:
    mostrar" en vivo, la llamada final (no la del resumen) va en streaming
    y recibe el razonamiento y el texto ya RESTAURADOS mientras llegan
    (envivo.LiveStream). Todo lo demas (chequeos antes de llamar, guardado al
    final, nada cambia si falla a mitad) es igual.

    titulo: un titulo.AutoTitle (primer envio de un chat nuevo); justo
    antes de la llamada principal lanza en paralelo el pedido del titulo
    (solo el mensaje ofuscado y los nombres alias). Quien llama avisa con
    titulo.terminar(ok) cuando el envio termino.
    """
    options = options or Options()
    message = _validar(chat, message, fragments, rebuild)
    try:
        destino = resolver(config, proveedor, modelo)
        key = leer_api_key(home, destino.nombre)
    except ProviderError as error:
        return ApiResult(ok=False, report=Report(), error=str(error))
    con_resumen = bool(rebuild and resumen)
    work = copy.deepcopy(chat)
    allowlist = _build_allowlist(work, options, fragments)
    compuesto = _componer(work, message, fragments, options, allowlist, rebuild,
                          con_resumen=con_resumen)
    report = compuesto["report"]
    base = dict(report=report, sistema=compuesto["sistema"], mensajes=compuesto["mensajes"],
                proveedor=destino.nombre, modelo=destino.modelo)
    if report.errors and not force:
        return ApiResult(ok=False, error=MSG_FUGAS, **base)
    texto_resumen = uso_resumen = clave_resumen = None
    if compuesto["pedido_resumen"]:
        try:
            texto_resumen, uso_resumen, clave_resumen = _obtener_resumen(
                chat, destino, key, compuesto["sistema"], compuesto["pedido_resumen"])
        except ProviderError as error:
            return ApiResult(ok=False, error=MSG_RESUMEN + str(error), **base)
        # Se vuelve a componer sobre una copia limpia, ahora con el resumen
        # dentro del mensaje reconstruido (y en el escaneo de fugas).
        work = copy.deepcopy(chat)
        allowlist = _build_allowlist(work, options, fragments)
        compuesto = _componer(work, message, fragments, options, allowlist, rebuild,
                              con_resumen=True, resumen=texto_resumen)
        report = compuesto["report"]
        base = dict(report=report, sistema=compuesto["sistema"],
                    mensajes=compuesto["mensajes"],
                    proveedor=destino.nombre, modelo=destino.modelo)
        if report.errors and not force:
            return ApiResult(ok=False, error=MSG_FUGAS, **base)
    if titulo is not None and not rebuild:
        archivos = [alias for alias, _ in compuesto["plan"]["enviados"]]
        titulo.iniciar(destino, key, compuesto["prompt_obf"], archivos, work, message, report)
    try:
        texto, uso, razon = _llamar(destino, key, compuesto, work.mapping, al_avanzar)
    except ProviderError as error:
        return ApiResult(ok=False, error=str(error), **base)
    plan = compuesto["plan"]
    meta = {
        "nuevos": plan["nuevos"],
        "actualizados": plan["actualizados"],
        "sin_cambios": plan["sin_cambios"],
        "enviados": plan["enviados"],
        "rebuild": bool(rebuild),
        "proveedor": destino.nombre,
        "modelo": destino.modelo,
        "revision": _revision_guardada(report),
    }
    if texto_resumen is not None:
        meta["resumen"] = texto_resumen
        if uso_resumen:
            meta["tokens_resumen"] = dict(uso_resumen)
    work.turns.append(Turn(n=len(work.turns) + 1, role="mensaje", text=message,
                           at=now_iso(), meta=meta))
    meta_respuesta = {"proveedor": destino.nombre, "modelo": destino.modelo}
    if uso:
        meta_respuesta["tokens"] = dict(uso)
    if razon:
        meta_respuesta["razonamiento"] = _acotar_razonamiento(razon)
    work.turns.append(Turn(n=len(work.turns) + 1, role="respuesta", text=texto,
                           at=now_iso(), meta=meta_respuesta))
    _commit(chat, work)
    if clave_resumen is not None:
        _RESUMENES_PENDIENTES.pop(clave_resumen, None)
    if store is not None:
        store.save(chat)
    return ApiResult(ok=True, respuesta=restaurar(texto, chat.mapping),
                     tokens=dict(uso) if uso else None,
                     tokens_resumen=dict(uso_resumen) if uso_resumen else None, **base)
