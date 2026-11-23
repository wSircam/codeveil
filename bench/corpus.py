"""Corpus Kotlin ficticio y reproducible para medir rendimiento.

Genera N archivos con una semilla fija: dominio inventado (tienda de
mascotas), pocos nombres unicos repetidos muchas veces, mas nombres de
libreria que la allowlist deja sin ofuscar. No usa codigo real.
"""

from __future__ import annotations

import random

BASES = (
    "Mascota", "Raza", "Dueno", "Cita", "Vacuna", "Tienda", "Pedido", "Factura",
    "Cliente", "Alimento", "Juguete", "Jaula", "Collar", "Veterinario", "Turno",
    "Receta", "Peso", "Edad", "Historial", "Reporte",
)
PARTES = (
    "Lista", "Buscar", "Guardar", "Borrar", "Cargar", "Validar", "Calcular",
    "Enviar", "Filtrar", "Ordenar", "Contar", "Mapear", "Abrir", "Cerrar",
    "Medir", "Pesar", "Vender", "Reservar",
)
CAPAS = ("Servicio", "Repositorio", "Modelo", "Vista", "Gestor", "Adaptador")
LIBRERIA = (
    "println", "listOf", "mapOf", "String", "Int", "Long", "Boolean", "List",
    "Map", "filter", "map", "forEach", "size", "isEmpty", "toString", "let",
    "also", "apply", "first", "sum",
)


def _nombres(rng, cantidad_cls, cantidad_fn, cantidad_prop):
    """Tres pools de nombres unicos (clases, funciones, propiedades)."""
    clases = [base + capa for base in BASES for capa in CAPAS]
    funs = [parte.lower() + base for parte in PARTES for base in BASES]
    props = [base[:1].lower() + base[1:] + parte for base in BASES for parte in PARTES]
    rng.shuffle(clases)
    rng.shuffle(funs)
    rng.shuffle(props)
    return clases[:cantidad_cls], funs[:cantidad_fn], props[:cantidad_prop]


def _linea_cuerpo(rng, funs, props, clases) -> str:
    """Una linea de cuerpo de funcion con nombres del pool y de libreria."""
    prop = rng.choice(props)
    fun = rng.choice(funs)
    cls = rng.choice(clases)
    lib = rng.choice(LIBRERIA)
    numero = rng.randint(1, 99)
    plantillas = (
        "val %s = %s(%s.%s(), %d)" % (prop, fun, prop, lib, numero),
        'println(%s.%s() + "%s listo")' % (prop, fun, prop),
        "return %s(%s).%s { it -> %s }" % (cls, prop, lib, fun),
        "if (%s.%s()) %s(%s) else %s()" % (prop, lib, fun, prop, fun),
        "// nota sobre %s y %s" % (prop, fun),
        'val %s: %s = %s.%s("clave%d")' % (prop, cls, cls, fun, numero),
    )
    return "        " + rng.choice(plantillas)


def _clase(rng, nombre, funs, props, clases) -> str:
    """Una clase con propiedades y funciones."""
    lineas = ["class %s(private val %s: %s) {" % (
        nombre, rng.choice(props), rng.choice(clases))]
    for _ in range(4):
        lineas.append('    val %s: String = "valor%d"' % (
            rng.choice(props), rng.randint(1, 50)))
    for _ in range(6):
        lineas.append("    fun %s(%s: Int): Int {" % (
            rng.choice(funs), rng.choice(props)))
        for _ in range(6):
            lineas.append(_linea_cuerpo(rng, funs, props, clases))
        lineas.append("        return %d" % rng.randint(0, 9))
        lineas.append("    }")
    lineas.append("}")
    return "\n".join(lineas)


def generar(archivos=30, bytes_objetivo=350000, simbolos=300, semilla=12345):
    """Devuelve [(nombre_archivo, codigo)] con tamano total cercano al objetivo."""
    rng = random.Random(semilla)
    clases, funs, props = _nombres(rng, simbolos // 6, simbolos // 3, simbolos // 2)
    por_archivo = bytes_objetivo // archivos
    resultado = []
    for numero in range(archivos):
        nombre = clases[numero % len(clases)]
        partes = ["package com.tienda.mascotas.modulo%d\n" % (numero % 5)]
        partes.append("import java.util.Date\n")
        while sum(len(p) + 1 for p in partes) < por_archivo:
            clase = clases[rng.randrange(len(clases))]
            partes.append(_clase(rng, clase, funs, props, clases))
        resultado.append(("%s%d.kt" % (nombre, numero), "\n".join(partes) + "\n"))
    return resultado
