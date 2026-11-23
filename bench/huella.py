"""Huella sha256 del comportamiento de obfuscate y restore (no es un test).

Uso, desde herramienta/:  python -m bench.huella

Corre obfuscate, check_roundtrip, restore_code, restore_prose,
restore_filename y la vista previa en modo API sobre los fixtures de
tests/fixtures y sobre ~300 entradas aleatorias con semilla fija (varios
bloques, Kotlin y Swift, alias mutados a proposito). Imprime un sha256 por
seccion y uno total: una optimizacion que no cambia el comportamiento
deja la huella intacta. Todos los nombres son ficticios.
"""

from __future__ import annotations

import dataclasses
import glob
import hashlib
import json
import os
import random
import re
import tempfile

from ofuscador import lenguajes
from ofuscador.api import preview_turn_api
from ofuscador.carpeta import Fragment
from ofuscador.chats import ChatStore
from ofuscador.mapping import Mapping
from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.report import check_roundtrip
from ofuscador.restore import restore_code, restore_filename, restore_prose
from ofuscador.textproc import Options, Report, transform_prose

AQUI = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(AQUI, "..", "tests", "fixtures")
ALIAS_RE = re.compile(r"\b(?:Cls|fn|prop|pkg|File)\d+\b|\b(?:CONST|STR|TERM)_\d+\b")

SILABAS = ("ma", "to", "ri", "ca", "ve", "lu", "pa", "no", "se", "di", "fa", "gu")
LIBRERIA = ("println", "String", "Int", "List", "map", "filter", "let", "x", "i", "it")
PREFIJOS_ALIAS = ("Cls", "fn", "prop", "CONST_", "STR_", "TERM_", "pkg", "File")


def _plano(valor):
    """Convierte dataclasses y objetos del resultado a datos comparables."""
    if dataclasses.is_dataclass(valor) and not isinstance(valor, type):
        return {k: _plano(v) for k, v in dataclasses.asdict(valor).items()}
    if isinstance(valor, dict):
        return {str(k): _plano(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_plano(v) for v in valor]
    return valor


class Acumulador:
    """Hash incremental de una seccion."""

    def __init__(self):
        self.hash = hashlib.sha256()
        self.items = 0

    def add(self, etiqueta, valor):
        dato = json.dumps([etiqueta, _plano(valor)], sort_keys=True, ensure_ascii=True,
                          default=str)
        self.hash.update(dato.encode("ascii"))
        self.items += 1

    def hex(self):
        return self.hash.hexdigest()


def _mapa_estable(mapping) -> dict:
    """Mapa sin la fecha de creacion."""
    datos = json.loads(mapping.to_json())
    datos.pop("created", None)
    return datos


def _nombre(rng, mayuscula) -> str:
    """Nombre ficticio compuesto por silabas, a veces con digitos."""
    texto = "".join(rng.choice(SILABAS) for _ in range(rng.randint(2, 4)))
    if rng.random() < 0.15:
        texto += str(rng.randint(1, 12))
    if rng.random() < 0.15:
        texto += rng.choice(SILABAS).upper() + rng.choice(SILABAS)
    return texto.capitalize() if mayuscula else texto


def _vocab(rng):
    """Vocabulario de nombres de una entrada; algunos con forma de alias."""
    clases = [_nombre(rng, True) for _ in range(rng.randint(2, 8))]
    miembros = [_nombre(rng, False) for _ in range(rng.randint(3, 12))]
    if rng.random() < 0.3:
        miembros.append("fn%d" % rng.randint(1, 15))
    if rng.random() < 0.2:
        clases.append("Cls%d" % rng.randint(1, 15))
    if rng.random() < 0.2:
        miembros.append("NEW_" + _nombre(rng, False))
    return clases, miembros


def _linea_kotlin(rng, clases, miembros) -> str:
    c, m, n = rng.choice(clases), rng.choice(miembros), rng.choice(miembros)
    lib = rng.choice(LIBRERIA)
    opciones = (
        "val %s = %s(%s).%s()" % (n, c, m, lib),
        'println("texto %s %d")' % (m, rng.randint(0, 99)),
        'val %s = "%s ${%s}"' % (n, m, n),
        "fun %s(%s: %s): %s { return %s.%s }" % (m, n, c, c, n, lib),
        "// comentario sobre %s" % m,
        "//@ia pedido sobre %s y %s" % (m, c),
        "/* bloque %s */ val `%s %s` = 1" % (n, n, m),
        "class %s(val %s: Int) { fun %s() = %s }" % (c, m, n, m),
        "const val %s_%s = %d" % (m.upper(), n.upper(), rng.randint(0, 9)),
    )
    return rng.choice(opciones)


def _linea_swift(rng, clases, miembros) -> str:
    c, m, n = rng.choice(clases), rng.choice(miembros), rng.choice(miembros)
    opciones = (
        "let %s = %s(%s: 1)" % (n, c, m),
        'print("texto \\(%s) %s")' % (m, n),
        "func %s(%s: %s) -> %s { return %s }" % (m, n, c, c, n),
        "// comentario %s" % m,
        "struct %s { var %s: Int; let %s = 2 }" % (c, m, n),
        "enum %s { case %s, %s }" % (c, m, n),
    )
    return rng.choice(opciones)


def _codigo(rng, swift, clases, miembros) -> str:
    """Un bloque de codigo con varias lineas."""
    lineas = []
    for _ in range(rng.randint(3, 25)):
        hacer = _linea_swift if swift else _linea_kotlin
        lineas.append("    " * rng.randint(0, 2) + hacer(rng, clases, miembros))
    cabecera = "package com.demo.mod%d\n\n" % rng.randint(1, 3) if not swift else "import Foundation\n\n"
    return cabecera + "\n".join(lineas) + "\n"


def _entrada(rng):
    """(InputDoc, lenguaje_swift) aleatorio."""
    swift = rng.random() < 0.3
    clases, miembros = _vocab(rng)
    bloques = []
    for indice in range(rng.randint(1, 4)):
        stem = rng.choice(clases) if rng.random() < 0.8 else "archivo %d" % indice
        if rng.random() < 0.1:
            stem = "x"
        bloques.append(Block("%s.%s" % (stem, "swift" if swift else "kt"),
                             _codigo(rng, swift, clases, miembros)))
    palabras = clases + miembros + ["hola", "revisa", "el", "codigo", "de"]
    prompt = " ".join("`%s`" % rng.choice(palabras) if rng.random() < 0.3
                      else rng.choice(palabras) for _ in range(rng.randint(3, 15)))
    terms = [_nombre(rng, True) + "corp"] if rng.random() < 0.3 else []
    if terms:
        prompt += " " + terms[0].lower()
    return InputDoc(prompt=prompt, blocks=bloques, terms=terms), swift


def _mutar_token(rng, alias) -> str:
    """Una variante maliciosa o accidental de un alias."""
    tipo = rng.randint(0, 9)
    if tipo == 0:
        return alias + "Impl"
    if tipo == 1:
        return "mi" + alias
    if tipo == 2:
        return alias + "x"
    if tipo == 3:
        return alias.lower()
    if tipo == 4:
        return alias.upper()
    if tipo == 5:
        return alias + "7"
    if tipo == 6:
        return "`%s`" % alias
    if tipo == 7:
        return "NEW_%s" % alias
    if tipo == 8:
        return "%s_%s" % (alias, rng.choice(("a", "B", "9")))
    return rng.choice(PREFIJOS_ALIAS) + str(rng.randint(1, 400))


def _mutar_texto(rng, texto) -> str:
    """Muta algunos alias del texto ofuscado."""
    def repl(match):
        if rng.random() < 0.35:
            return _mutar_token(rng, match.group(0))
        return match.group(0)
    resultado = ALIAS_RE.sub(repl, texto)
    if rng.random() < 0.5:
        resultado += "\n// resto igual\nfoo(...)\n" + rng.choice(("fn1x", "Cls2Impl", "STR_1", "NEW_zz"))
    return resultado


def _restaurar_todo(acum, etiqueta, texto, mapping, lenguaje, original=None):
    """Registra restore_code, restore_prose y check_roundtrip de un texto."""
    acum.add(etiqueta + ".code", restore_code(texto, mapping, lenguaje))
    acum.add(etiqueta + ".prose", restore_prose(texto, mapping))
    if original is not None:
        acum.add(etiqueta + ".rt", check_roundtrip(original, texto, mapping, lenguaje))


def _procesar_doc(acum, etiqueta, doc, rng, mapping=None):
    """obfuscate + restauraciones normales y mutadas de un documento."""
    mapping = mapping if mapping is not None else Mapping()
    resultado = obfuscate(doc, Options(), mapping=mapping)
    acum.add(etiqueta + ".obf", {
        "prompt": resultado.doc.prompt,
        "bloques": [(b.filename, b.code) for b in resultado.doc.blocks],
        "report": resultado.report,
        "mapa": _mapa_estable(mapping),
    })
    validos = [b for b in doc.blocks if lenguajes.por_nombre_archivo(b.filename)]
    for indice, (orig, obf) in enumerate(zip(validos, resultado.doc.blocks)):
        lenguaje = lenguajes.para_archivo(orig.filename)
        _restaurar_todo(acum, "%s.b%d" % (etiqueta, indice), obf.code, mapping,
                        lenguaje, orig.code)
        mutado = _mutar_texto(rng, obf.code)
        _restaurar_todo(acum, "%s.m%d" % (etiqueta, indice), mutado, mapping,
                        lenguaje, orig.code)
        acum.add("%s.fn%d" % (etiqueta, indice), restore_filename(obf.filename, mapping, []))
        acum.add("%s.fm%d" % (etiqueta, indice),
                 restore_filename(_mutar_texto(rng, obf.filename), mapping, []))
    _restaurar_todo(acum, etiqueta + ".prompt", resultado.doc.prompt, mapping, None)
    _restaurar_todo(acum, etiqueta + ".pmut", _mutar_texto(rng, resultado.doc.prompt),
                    mapping, None)
    acum.add(etiqueta + ".tp", _prosa(rng, mapping, doc))
    return mapping


def _prosa(rng, mapping, doc):
    """transform_prose directo con la allowlist por defecto."""
    from ofuscador.allowlist import Allowlist

    allowlist = Allowlist.load_default(terms=tuple(doc.terms))
    reporte = Report()
    salida = transform_prose(doc.prompt + "\r\n`algo raro` \u00f1u fn1(", mapping,
                             allowlist, Options(), reporte)
    return {"texto": salida, "reporte": reporte}


def seccion_fixtures():
    acum = Acumulador()
    for ruta in sorted(glob.glob(os.path.join(FIXTURES, "*"))):
        # Solo archivos sueltos: las subcarpetas (fixtures/android, etapa
        # 11) no entran, asi la huella de Kotlin y Swift no cambia.
        if not os.path.isfile(ruta):
            continue
        nombre = os.path.basename(ruta)
        with open(ruta, encoding="utf-8") as archivo:
            codigo = archivo.read()
        doc = InputDoc(prompt="revisa `%s` y la clase" % nombre.split(".")[0],
                       blocks=[Block(nombre, codigo)], terms=[])
        _procesar_doc(acum, nombre, doc, random.Random(nombre))
    return acum


def seccion_aleatoria(cantidad=300, semilla=20240601):
    acum = Acumulador()
    for numero in range(cantidad):
        rng = random.Random(semilla + numero)
        doc, _ = _entrada(rng)
        mapa = _procesar_doc(acum, "r%d" % numero, doc, rng)
        # Segundo envio con el mismo mapa (continuidad de alias).
        doc2, _ = _entrada(rng)
        _procesar_doc(acum, "r%d.s" % numero, doc2, rng, mapping=mapa)
    return acum


def seccion_api():
    """Vista previa en modo API con varios archivos."""
    acum = Acumulador()
    for numero in range(12):
        rng = random.Random(777 + numero)
        doc, swift = _entrada(rng)
        with tempfile.TemporaryDirectory() as home:
            # Perfil del chat segun el lenguaje de la entrada (Swift: ios).
            chat = ChatStore(home).create("t", "meta " + doc.prompt, "api", list(doc.terms),
                                          "ios" if swift else "android")
            fragmentos = [Fragment(b.filename, b.code) for b in doc.blocks]
            try:
                res = preview_turn_api(chat, doc.prompt, fragmentos)
            except Exception as error:  # el tipo y mensaje tambien cuentan
                acum.add("api%d" % numero, ["excepcion", type(error).__name__, str(error)])
                continue
            acum.add("api%d" % numero, {
                "ok": res.ok, "error": res.error, "texto": res.texto, "report": res.report,
            })
    return acum


def main() -> None:
    secciones = (
        ("fixtures", seccion_fixtures),
        ("aleatoria", seccion_aleatoria),
        ("api", seccion_api),
    )
    total = hashlib.sha256()
    for nombre, funcion in secciones:
        acum = funcion()
        print("%-10s %6d items  %s" % (nombre, acum.items, acum.hex()))
        total.update(acum.hex().encode("ascii"))
    print("TOTAL      %s" % total.hexdigest())


if __name__ == "__main__":
    main()
