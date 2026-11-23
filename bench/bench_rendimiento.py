"""Benchmark de rendimiento (no corre en la suite normal).

Uso, desde herramienta/:  python -m bench.bench_rendimiento [--perfil]

Mide obfuscate, check_roundtrip (por archivo) y restore_code sobre un
corpus Kotlin ficticio de ~30 archivos / ~350 KB / ~300 simbolos.
"""

from __future__ import annotations

import sys
import time

from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.report import check_roundtrip
from ofuscador.restore import restore_code
from ofuscador.textproc import Options

from .corpus import generar


def _tiempo(funcion):
    """Ejecuta funcion y devuelve (resultado, segundos)."""
    inicio = time.perf_counter()
    valor = funcion()
    return valor, time.perf_counter() - inicio


def medir(archivos=30, bytes_objetivo=350000, simbolos=300):
    """Devuelve un dict con tiempos y tamanos."""
    corpus = generar(archivos, bytes_objetivo, simbolos)
    doc = InputDoc(prompt="revisa buscarMascota", blocks=[Block(n, c) for n, c in corpus])
    resultado, t_obf = _tiempo(lambda: obfuscate(doc, Options()))
    mapa = resultado.mapping

    def roundtrip():
        for original, obf in zip(corpus, resultado.doc.blocks):
            falla = check_roundtrip(original[1], obf.code, mapa)
            assert falla is None, falla

    _, t_rt = _tiempo(roundtrip)

    def restaurar():
        for obf in resultado.doc.blocks:
            restore_code(obf.code, mapa)

    _, t_rs = _tiempo(restaurar)
    return {
        "bytes": sum(len(c) for _, c in corpus),
        "simbolos": len(mapa.symbols),
        "obfuscate": t_obf,
        "check_roundtrip": t_rt,
        "restore_code": t_rs,
        "preview_turn_api": _medir_api(corpus),
    }


def _medir_api(corpus) -> float:
    """Tiempo de preview_turn_api con todo el corpus (flujo de Revisar)."""
    import tempfile

    from ofuscador.api import preview_turn_api
    from ofuscador.carpeta import Fragment
    from ofuscador.chats import ChatStore

    with tempfile.TemporaryDirectory() as home:
        chat = ChatStore(home).create("bench", "revisar buscarMascota", "api", [])
        fragmentos = [Fragment(nombre, codigo) for nombre, codigo in corpus]
        resultado, segundos = _tiempo(
            lambda: preview_turn_api(chat, "revisa buscarMascota", fragmentos)
        )
        assert resultado.error is None or resultado.ok, resultado.error
        return segundos


def main(argumentos) -> None:
    """Imprime los tiempos; con --perfil agrega el perfil de cProfile."""
    if "--perfil" in argumentos:
        import cProfile
        import pstats

        perfil = cProfile.Profile()
        perfil.enable()
        datos = medir()
        perfil.disable()
        pstats.Stats(perfil).sort_stats("cumulative").print_stats(25)
    else:
        datos = medir()
    for clave, valor in datos.items():
        texto = ("%.2f s" % valor) if isinstance(valor, float) else valor
        print("%-16s %s" % (clave, texto))


if __name__ == "__main__":
    main(sys.argv[1:])
