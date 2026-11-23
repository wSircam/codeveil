"""Checks: valida el formato de las listas de data/ (04 B.2).

`check_allowlist` revisa los archivos de `data/base/<lenguaje>/*.txt` y
`data/equipos/*.txt` y devuelve una lista de problemas. Cada problema es un
string `ruta_relativa:linea: mensaje` que NUNCA cita el contenido de la linea.
La funcion nunca lanza excepcion; los problemas se ordenan por ruta y linea.
"""

from __future__ import annotations

import os
import re

IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PACKAGE_PREFIX_RE = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*\.$")

# Archivo con formato propio: prefijos de paquete terminados en punto.
PACKAGE_PREFIXES_FILE = "prefijos_paquete.txt"


def _data_dir(data_dir):
    """Resuelve el directorio de datos (default: data/ del paquete)."""
    if data_dir is not None:
        return data_dir
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _list_files(data_dir):
    """Lista determinista de rutas relativas de data/base y data/equipos.

    data/base tiene una carpeta por lenguaje (data/base/kotlin/,
    data/base/swift/); tambien se revisan los .txt sueltos.
    """
    files = []
    for sub in ("base", "equipos"):
        files.extend(_txt_files(data_dir, sub, recurse=(sub == "base")))
    return files


def _txt_files(data_dir, relative, recurse):
    """Rutas relativas de los .txt de una carpeta (y sus subcarpetas)."""
    folder = os.path.join(data_dir, relative)
    if not os.path.isdir(folder):
        return []
    files = []
    for name in sorted(os.listdir(folder)):
        path = relative + "/" + name
        if name.endswith(".txt"):
            files.append(path)
        elif recurse and os.path.isdir(os.path.join(data_dir, path)):
            files.extend(_txt_files(data_dir, path, recurse=False))
    return files


def _read_lines(path, problems, relative):
    """Lee un archivo; si falla, reporta un problema y devuelve vacio."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read().splitlines()
    except OSError:
        problems.append(relative + ":0: no se pudo leer el archivo")
        return []


def _check_name_line(line, line_number, seen, problems, relative):
    """Valida una linea de contenido de una lista normal.

    `seen` mapea nombre en minusculas -> numero de linea de la primera
    aparicion (los duplicados se buscan en todo el archivo,
    case-insensitive). Devuelve True si la linea es un nombre valido.
    """
    if any(ord(char) > 127 for char in line):
        problems.append(relative + ":" + str(line_number) + ": caracter no ASCII")
        return False
    if " " in line or "\t" in line:
        problems.append(relative + ":" + str(line_number) + ": linea con espacios")
        return False
    if not IDENT_RE.match(line):
        problems.append(relative + ":" + str(line_number) + ": identificador invalido")
        return False
    key = line.lower()
    if key in seen:
        problems.append(relative + ":" + str(line_number) + ": duplicado de una linea anterior")
        return False
    seen[key] = line_number
    return True


def _check_block(block, problems, relative):
    """Comprueba el orden alfabetico de un bloque de pares (nombre, linea)."""
    for index in range(1, len(block)):
        previous_name = block[index - 1][0]
        current_name = block[index][0]
        if current_name.lower() < previous_name.lower():
            current_line = block[index][1]
            problems.append(relative + ":" + str(current_line) + ": bloque desordenado")
            return


def _check_prefixes(lines, problems, relative):
    """Valida prefijos_paquete.txt: patron de linea y ASCII, sin orden."""
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if any(ord(char) > 127 for char in stripped):
            problems.append(relative + ":" + str(line_number) + ": caracter no ASCII")
            continue
        if not PACKAGE_PREFIX_RE.match(stripped):
            problems.append(relative + ":" + str(line_number) + ": prefijo de paquete invalido")
    return None


def check_allowlist(data_dir=None):
    """Valida data/base/*.txt y data/equipos/*.txt (04 B.2).

    Devuelve una lista de strings `ruta_relativa:linea: mensaje`, sin el
    contenido de las lineas. Nunca lanza; problemas ordenados por ruta y
    linea.
    """
    root = _data_dir(data_dir)
    problems = []
    for relative in _list_files(root):
        path = os.path.join(root, relative)
        lines = _read_lines(path, problems, relative)
        if os.path.basename(relative) == PACKAGE_PREFIXES_FILE:
            _check_prefixes(lines, problems, relative)
            continue
        seen = {}
        block = []
        for line_number, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                _check_block(block, problems, relative)
                block = []
                continue
            if _check_name_line(stripped, line_number, seen, problems, relative):
                block.append((stripped, line_number))
        _check_block(block, problems, relative)
    problems.sort()
    return problems
