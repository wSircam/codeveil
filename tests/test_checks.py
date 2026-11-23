"""Tests de checks.py y del subcomando check-allowlist (08 B, item 12)."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from ofuscador import __main__ as cli
from ofuscador.checks import check_allowlist


def _repo_data_dir() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "ofuscador",
        "data",
    )


def _write_file(directory, sub, name, content):
    sub_dir = os.path.join(directory, sub)
    os.makedirs(sub_dir, exist_ok=True)
    with open(os.path.join(sub_dir, name), "w", encoding="utf-8") as handle:
        handle.write(content)


def _run_cli(argv):
    """Corre la CLI capturando stdout. Devuelve (codigo, salida)."""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = cli.main(argv)
    return code, buffer.getvalue()


class TestCheckAllowlistDetecciones(unittest.TestCase):
    """Detecciones sobre directorios temporales con datos ficticios."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data_dir = self.temp.name

    def tearDown(self):
        self.temp.cleanup()

    def test_no_ascii(self):
        # chr(237) es "i" con acento; no se escribe el caracter en el archivo.
        _write_file(self.data_dir, "base", "libros.txt", "Novel" + chr(237) + "a\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/libros.txt:1", problems[0])
        self.assertIn("caracter no ASCII", problems[0])

    def test_linea_con_espacios(self):
        _write_file(self.data_dir, "base", "libros.txt", "dos palabras\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/libros.txt:1", problems[0])
        self.assertIn("linea con espacios", problems[0])

    def test_identificador_invalido(self):
        _write_file(self.data_dir, "base", "libros.txt", "1libro\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/libros.txt:1", problems[0])
        self.assertIn("identificador invalido", problems[0])

    def test_duplicado_case_insensitive(self):
        _write_file(self.data_dir, "base", "libros.txt", "Libro\nlibro\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/libros.txt:2", problems[0])
        self.assertIn("duplicado", problems[0])

    def test_duplicado_en_bloques_distintos(self):
        _write_file(self.data_dir, "base", "libros.txt", "# a\nLibro\n\n# b\nLibro\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("duplicado", problems[0])

    def test_bloque_desordenado(self):
        _write_file(self.data_dir, "base", "libros.txt", "Prestamo\nAutor\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("base/libros.txt:2", problems[0])
        self.assertIn("bloque desordenado", problems[0])

    def test_bloques_separados_por_comentarios_y_vacias(self):
        _write_file(
            self.data_dir,
            "base",
            "libros.txt",
            "# seccion 1\nZorro\n\n# seccion 2\nAbaco\n",
        )
        problems = check_allowlist(self.data_dir)
        self.assertEqual(problems, [])

    def test_orden_dentro_de_bloque_ok(self):
        # El orden no distingue mayusculas: "abaco2" va despues de "Abaco".
        _write_file(self.data_dir, "base", "libros.txt", "Abaco\nabaco2\nZorro\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(problems, [])

    def test_no_cita_contenido(self):
        # "1NombreSecreto" es invalido (empieza con digito) y genera problema;
        # el mensaje nunca cita el contenido de la linea.
        _write_file(self.data_dir, "base", "libros.txt", "1NombreSecreto\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertNotIn("NombreSecreto", problems[0])

    def test_ordenado_por_ruta_y_linea(self):
        _write_file(self.data_dir, "base", "aaa.txt", "1x\n")
        _write_file(self.data_dir, "base", "zzz.txt", "1y\n")
        _write_file(self.data_dir, "equipos", "mmm.txt", "1z\n")
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 3)
        self.assertEqual(problems[0].split(":")[0], "base/aaa.txt")
        self.assertEqual(problems[1].split(":")[0], "base/zzz.txt")
        self.assertEqual(problems[2].split(":")[0], "equipos/mmm.txt")

    def test_archivo_ilegible_no_lanza(self):
        # Un directorio donde se espera un archivo hace fallar la lectura.
        os.makedirs(os.path.join(self.data_dir, "base", "roto.txt"))
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("no se pudo leer", problems[0])

    def test_data_dir_inexistente_no_lanza(self):
        problems = check_allowlist(os.path.join(self.data_dir, "no-existe"))
        self.assertEqual(problems, [])


class TestPrefijosPaquete(unittest.TestCase):
    """Caso especial prefijos_paquete.txt: patron propio, sin orden."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.data_dir = self.temp.name

    def test_prefijos_validos(self):
        _write_file(
            self.data_dir,
            "base",
            "prefijos_paquete.txt",
            "# prefijos\nandroid.\ncom.google.\norg.junit.\n",
        )
        self.assertEqual(check_allowlist(self.data_dir), [])

    def test_prefijo_invalido(self):
        _write_file(
            self.data_dir,
            "base",
            "prefijos_paquete.txt",
            "android\nCom.Google.\ncom..google.\n",
        )
        problems = check_allowlist(self.data_dir)
        self.assertEqual(len(problems), 3)
        for problem in problems:
            self.assertIn("prefijo de paquete invalido", problem)

    def test_prefijos_sin_orden_no_reporta(self):
        _write_file(
            self.data_dir,
            "base",
            "prefijos_paquete.txt",
            "zoo.\nandroid.\n",
        )
        self.assertEqual(check_allowlist(self.data_dir), [])


class TestListasRealesDelRepo(unittest.TestCase):
    """check_allowlist sobre las listas reales del repo devuelve vacio."""

    def test_listas_reales_sin_problemas(self):
        self.assertEqual(check_allowlist(_repo_data_dir()), [])


class TestCliCheckAllowlist(unittest.TestCase):
    """Subcomando check-allowlist y compatibilidad de la CLI."""

    def test_cli_ok_sobre_listas_reales(self):
        code, output = _run_cli(["check-allowlist"])
        self.assertEqual(code, 0)
        self.assertIn("check-allowlist: OK", output)

    def test_cli_sin_argumentos_arranca_servidor(self):
        # Desde la etapa 6, sin subcomando la CLI arranca el servidor
        # local (06, seccion 2). Se verifica la delegacion sin levantar
        # el servidor de verdad.
        with mock.patch("ofuscador.server.lanzar_servidor", return_value=0) as parche:
            code, _ = _run_cli([])
        self.assertEqual(code, 0)
        parche.assert_called_once_with(puerto=None, abrir=False)

    def test_cli_version(self):
        buffer = io.StringIO()
        with self.assertRaises(SystemExit) as context:
            with redirect_stdout(buffer):
                cli.main(["--version"])
        self.assertEqual(context.exception.code, 0)
        self.assertIn("ofuscador", buffer.getvalue())

    def test_cli_problemas_sale_1(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # Parchear la resolucion de data/ para apuntar a un dir temporal.
        original = cli.check_allowlist
        cli.check_allowlist = lambda data_dir=None: ["base/x.txt:2: identificador invalido"]
        try:
            code, output = _run_cli(["check-allowlist"])
        finally:
            cli.check_allowlist = original
        self.assertEqual(code, 1)
        self.assertIn("base/x.txt:2: identificador invalido", output)
        self.assertNotIn("OK", output)


if __name__ == "__main__":
    unittest.main()
