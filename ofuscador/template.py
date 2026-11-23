"""Plantillas del modo carpeta (07, secciones 5 y 6).

load_folder_instructions() lee instrucciones_carpeta.md y reemplaza
{{CONVENCIONES}} por el contenido de convenciones.txt (o por el texto de
respaldo si falta o esta vacio). render_prompt_md() rellena
prompt_carpeta.md con el turno, el objetivo, el mensaje, el estado de
los archivos, los pedidos abiertos y el historial reofuscado.

Cada plantilla tiene una constante de respaldo con el mismo texto por
si falta el archivo. Todos los textos son ASCII.
"""

from __future__ import annotations

import os

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")

HISTORY_LIMIT = 20000
NO_CONVENCIONES = "- (sin convenciones adicionales)"
NO_MESSAGE = "(sin mensaje; revisa los archivos nuevos o actualizados)"
NONE_TEXT = "(ninguno)"
NO_HISTORY = "(sin mensajes anteriores)"
HISTORY_CUT = "(historial recortado)"

STARTER_MESSAGE = (
    "Lee INSTRUCCIONES.md y PROMPT.md en esta carpeta, resuelve la tarea "
    "editando los archivos y escribe RESPUESTA.md."
)

# Respaldo del mensaje de sistema del modo API (templates/sistema_api.md),
# con los mismos huecos que la plantilla (se llenan segun el perfil).
SISTEMA_API_FALLBACK = (
    "Eres un asistente de programacion que trabaja con codigo ofuscado."
    " Este chat es de {{LENGUAJES}}. Los nombres son alias (Cls1, fn1,"
    " prop1, CONST_1, STR_1, TERM_1): usalos tal cual.\n{{EXTRA}}Todo nombre"
    " nuevo, id o recurso empieza con NEW_ (por ejemplo {{EJEMPLO}})."
    " Responde en markdown y pon el codigo en bloques ``` con el lenguaje"
    " correcto ({{ETIQUETAS}}); si es un archivo, escribe antes Archivo:"
    " <nombre alias>, por ejemplo Archivo: Cls1{{EXTENSION}}."
)

# Respaldo de la instruccion de resumen de "Recrear contexto" con resumen
# (templates/resumen_api.md).
RESUMEN_API_FALLBACK = (
    "Antes de seguir, resume la conversacion hasta aqui. Este resumen"
    " reemplazara el historial. Escribe un resumen conciso en markdown con:"
    " objetivo, bugs y hallazgos, decisiones, cambios propuestos (con el"
    " nombre de archivo), pendientes y preguntas abiertas. Usa los mismos"
    " identificadores tal cual aparecen; no reescribas el codigo completo."
    " Responde solo con el resumen."
)

# Respaldo de la instruccion del titulo automatico de un chat nuevo
# (templates/titulo_api.md).
TITULO_API_FALLBACK = (
    "Escribe un titulo corto (3 a 6 palabras, en el idioma del mensaje,"
    " una sola linea, sin comillas ni markdown) para una conversacion que"
    " empieza con el mensaje de abajo. Usa los identificadores tal cual"
    " aparecen. Responde solo con el titulo."
)

INSTRUCCIONES_CARPETA_FALLBACK = """# INSTRUCCIONES (modo carpeta)

Eres un ingeniero Android/Kotlin senior. Esta carpeta contiene codigo OFUSCADO a proposito por privacidad, en fragmentos. La tarea esta en PROMPT.md.

## 1. Como leer el codigo ofuscado

- Los nombres reales fueron reemplazados por alias con prefijo de tipo: Cls = clase, interfaz u objeto; fn = funcion; prop = propiedad, parametro o variable; CONST_ = constante o entrada de enum; pkg = paquete; STR_ = texto literal; TERM_ = termino sensible.
- Para ti los alias SON los nombres reales. No los traduzcas, no los renombres, no intentes adivinar el nombre original y no menciones que estan ofuscados.
- Los nombres de Kotlin, Android y librerias conocidas (ViewModel, Flow, Retrofit, Hilt, etc.) NO estan ofuscados.
- Cada archivo es un FRAGMENTO PARCIAL de un archivo real mayor. Lo que no aparece (imports, otras propiedades, constructores, otras funciones, otras clases) EXISTE y funciona. No lo inventes ni lo reescribas.
- `...` significa codigo omitido por el humano. Dejalo como esta; no lo borres ni lo completes.
- Los comentarios que empiezan con //@ia son notas del humano para ti.

## 2. Que puedes hacer en esta carpeta

- Edita los archivos de codigo EN SITIO.
- Para crear codigo en un archivo nuevo, crea un archivo cuyo nombre empiece con NEW_ (por ejemplo NEW_Validador.kt).
- No borres, no renombres y no muevas archivos.
- No edites INSTRUCCIONES.md ni PROMPT.md.
- No ejecutes comandos, no compiles y no instales nada. No leas ni escribas fuera de esta carpeta.
- Escribe tu respuesta en RESPUESTA.md (sobrescribelo en cada turno) con exactamente estas secciones:
  - "## Notas": que cambiaste y por que, breve y en espanol.
  - "## Pedidos": una linea por pedido, cada una empezando con "- ", con lo que te falta para resolver bien (nombrando el alias o describiendo que falta). Omite la seccion si no te falta nada.

## 3. Reglas de codigo

1. Resuelve solo lo que pide PROMPT.md. No refactorices ni "mejores" codigo que no esta relacionado.
2. No cambies nombres ni firmas existentes salvo que PROMPT.md lo pida.
3. Todo nombre NUEVO (funcion, clase, propiedad, parametro, constante, archivo) debe empezar con NEW_, por ejemplo NEW_validarMonto. Esta prohibido construir nombres nuevos a partir de un alias (nada de Cls2Impl, fn3Mapper, prop4Id). Si necesitas un nombre derivado, usa NEW_ mas palabras descriptivas propias.
4. Los textos existentes aparecen como "STR_n": reutilizalos tal cual. Los textos nuevos escribelos normales.
5. No inventes lo que no esta en la carpeta. Si te falta informacion, pidela en "## Pedidos".
6. Deja el codigo completo en cada archivo que modifiques. Nunca uses "// resto igual", "// existing code" ni "// sin cambios".
7. Si PROMPT.md solo pide analisis o explicacion, no toques los archivos y responde solo en RESPUESTA.md.

## 4. Convenciones del equipo

{{CONVENCIONES}}
"""

PROMPT_CARPETA_FALLBACK = """# TAREA - turno {{TURNO}}

Lee primero INSTRUCCIONES.md. Despues resuelve lo que pide este archivo, editando los archivos de esta carpeta, y escribe RESPUESTA.md.

## Objetivo del chat

{{OBJETIVO}}

## Mensaje de este turno

{{MENSAJE}}

## Estado de los archivos

- nuevos en este turno: {{NUEVOS}}
- actualizados por el humano (version nueva, sustituye lo que habia): {{ACTUALIZADOS}}
- sin cambios: {{SIN_CAMBIOS}}

## Pedidos tuyos que siguen abiertos

{{PEDIDOS}}

## Historial de mensajes anteriores

{{HISTORIAL}}
"""


def _read_file(name: str):
    """Lee un archivo de plantillas; None si no existe."""
    path = os.path.join(TEMPLATE_DIR, name)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def _load_convenciones() -> str:
    """Contenido de convenciones.txt o el texto de respaldo (07, seccion 6)."""
    text = _read_file("convenciones.txt")
    if text is None or not text.strip():
        return NO_CONVENCIONES
    return text.rstrip("\n")


def _fill(text: str, replacements: dict) -> str:
    """Reemplaza claves {{X}} en orden fijo."""
    for key, value in replacements.items():
        text = text.replace("{{%s}}" % key, value)
    return text


def load_api_system(perfil=None) -> str:
    """Mensaje de sistema del modo API (templates/sistema_api.md) con los
    huecos llenos segun el perfil del chat (None: el por defecto)."""
    from .lenguajes import perfiles

    perfil = perfil or perfiles.defecto()
    text = _read_file("sistema_api.md")
    if text is None or not text.strip():
        text = SISTEMA_API_FALLBACK
    extra = "".join(linea + "\n" for linea in perfil.sistema_extra)
    text = _fill(text.replace("\r\n", "\n"), {
        "LENGUAJES": perfil.sistema_lenguajes,
        "ETIQUETAS": perfil.sistema_etiquetas,
        "EJEMPLO": perfil.sistema_ejemplo,
        "EXTENSION": perfil.extensiones()[0],
        "EXTRA": extra,
    })
    return text.rstrip("\n")


def load_api_resumen() -> str:
    """Instruccion de resumen de "Recrear contexto" (templates/resumen_api.md)."""
    text = _read_file("resumen_api.md")
    if text is None or not text.strip():
        text = RESUMEN_API_FALLBACK
    return text.replace("\r\n", "\n").strip()


def load_api_titulo() -> str:
    """Instruccion del titulo automatico (templates/titulo_api.md)."""
    text = _read_file("titulo_api.md")
    if text is None or not text.strip():
        text = TITULO_API_FALLBACK
    return text.replace("\r\n", "\n").strip()


def load_folder_instructions() -> str:
    """Devuelve INSTRUCCIONES.md con {{CONVENCIONES}} ya reemplazado."""
    text = _read_file("instrucciones_carpeta.md")
    if text is None:
        text = INSTRUCCIONES_CARPETA_FALLBACK
    return _fill(text, {"CONVENCIONES": _load_convenciones()})


def render_historial(entries: list) -> str:
    """Historial con encabezados por turno y recorte (07, seccion 5.2).

    Recibe pares (numero de turno, texto ya ofuscado). Si el conjunto
    pasa de 20000 caracteres, se recorta desde el mas viejo y se antepone
    la linea de historial recortado.
    """
    if not entries:
        return NO_HISTORY
    blocks = []
    for number, text in entries:
        blocks.append("### Turno %d\n%s" % (number, text))
    historial = "\n\n".join(blocks)
    cut = False
    while len(historial) > HISTORY_LIMIT and len(blocks) > 1:
        blocks = blocks[1:]
        cut = True
        historial = "\n\n".join(blocks)
    if len(historial) > HISTORY_LIMIT:
        cut = True
        historial = historial[-HISTORY_LIMIT:]
    if cut:
        historial = HISTORY_CUT + "\n\n" + historial
    return historial


def render_prompt_md(
    turno: int,
    objetivo: str,
    mensaje: str,
    nuevos: list,
    actualizados: list,
    sin_cambios: list,
    pedidos: list,
    historial: list,
) -> str:
    """Rellena la plantilla de PROMPT.md (07, seccion 5.2).

    objetivo y mensaje llegan ya ofuscados con el mapa actual. Las
    listas de archivos son nombres en alias. Los pedidos son lineas ya
    ofuscadas. historial es una lista de pares (numero de turno, texto
    ofuscado) de los mensajes anteriores.
    """
    text = _read_file("prompt_carpeta.md")
    if text is None:
        text = PROMPT_CARPETA_FALLBACK
    if not mensaje:
        mensaje = NO_MESSAGE
    return _fill(
        text,
        {
            "TURNO": str(turno),
            "OBJETIVO": objetivo or "",
            "MENSAJE": mensaje,
            "NUEVOS": ", ".join(nuevos) if nuevos else NONE_TEXT,
            "ACTUALIZADOS": ", ".join(actualizados) if actualizados else NONE_TEXT,
            "SIN_CAMBIOS": ", ".join(sin_cambios) if sin_cambios else NONE_TEXT,
            "PEDIDOS": "\n".join(pedidos) if pedidos else NONE_TEXT,
            "HISTORIAL": render_historial(historial),
        },
    )
