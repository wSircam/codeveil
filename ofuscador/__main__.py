"""CLI de arranque: --version, --help, servidor local y check-allowlist.

Sin subcomando (o con el subcomando servidor) arranca la pagina local
(06). El resto de los subcomandos (ofuscar, desofuscar, demo) llegan en
etapas posteriores.
"""

from __future__ import annotations

import argparse
import sys

from . import VERSION
from .checks import check_allowlist


def build_parser() -> "argparse.ArgumentParser":
    """Construye el parser de argumentos de la CLI con subcomandos."""
    parser = argparse.ArgumentParser(
        prog="ofuscador",
        description="Ofusca fragmentos Kotlin para compartirlos con IA.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="ofuscador " + VERSION,
    )
    parser.add_argument(
        "--puerto",
        type=int,
        default=None,
        help="Puerto del servidor (por defecto 8765 o config.json).",
    )
    parser.add_argument(
        "--abrir",
        action="store_true",
        help="Abre el navegador al arrancar el servidor.",
    )
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser(
        "servidor",
        help="Levanta la pagina local (tambien es el modo por defecto).",
    )
    subparsers.add_parser(
        "check-allowlist",
        help="Valida el formato de las listas de data/ (04 B.2).",
    )
    return parser


def _run_check_allowlist() -> int:
    """Ejecuta check_allowlist e imprime el resultado. Nunca lanza."""
    try:
        problems = check_allowlist()
    except Exception:  # noqa: BLE001 - la CLI nunca lanza
        print("check-allowlist: error inesperado")
        return 1
    if not problems:
        print("check-allowlist: OK")
        return 0
    for problem in problems:
        print(problem)
    return 1


def main(argv=None) -> int:
    """Punto de entrada de la CLI. Devuelve el codigo de salida."""
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command == "check-allowlist":
        return _run_check_allowlist()
    if arguments.command in (None, "servidor"):
        from .server import lanzar_servidor

        return lanzar_servidor(puerto=arguments.puerto, abrir=arguments.abrir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
