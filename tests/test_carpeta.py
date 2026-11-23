"""Tests del modo carpeta (08 H, items 3 a 13, 15 y 19): send_turn,
collect_changes, new_names_pending, conflictos, atomicidad, historial y
recorrido completo.

Se usan directorios temporales para OFUSCADOR_HOME y workspace_root y
se simula a la IA editando archivos con Python.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from ofuscador.carpeta import Fragment, collect_changes, new_names_pending, send_turn
from ofuscador.chats import ChatError, ChatStore
from ofuscador.template import load_folder_instructions
from ofuscador.textproc import Options

GOLDEN_PROMPT = (
    "`buscarLibros` en LibroRepository llama a `LibroApi.buscar`. "
    "Quiero agregar un parametro idioma que viaje hasta la API."
)
GOLDEN_REPO = (
    "package com.tienda.libros\n"
    "\n"
    "import javax.inject.Inject\n"
    "\n"
    "class LibroRepository @Inject constructor(private val api: LibroApi) {\n"
    "    // obtiene libros del servidor\n"
    "    fun buscarLibros(titulo: String): List<Libro> {\n"
    '        println("hola buscando $titulo")\n'
    "        return api.buscar(titulo)\n"
    "    }\n"
    "}"
)
GOLDEN_API = (
    "package com.tienda.libros\n\n"
    "import retrofit2.http.GET\n"
    "import retrofit2.http.Query\n\n"
    "interface LibroApi {\n"
    '    @GET("libros/buscar")\n'
    '    fun buscar(@Query("titulo") titulo: String): List<Libro>\n'
    "}"
)
OBF_BLOQUE_1 = (
    "package com.pkg1.pkg2\n\n"
    "import javax.inject.Inject\n\n"
    "class Cls1 @Inject constructor(private val prop1: Cls2) {\n"
    "    fun fn1(prop2: String): List<Cls3> {\n"
    '        println("STR_1")\n'
    "        return prop1.fn2(prop2)\n"
    "    }\n"
    "}"
)
OBF_BLOQUE_2 = (
    "package com.pkg1.pkg2\n\n"
    "import retrofit2.http.GET\n"
    "import retrofit2.http.Query\n\n"
    "interface Cls2 {\n"
    '    @GET("STR_2")\n'
    '    fun fn2(@Query("STR_3") prop2: String): List<Cls3>\n'
    "}"
)
STARTER = (
    "Lee INSTRUCCIONES.md y PROMPT.md en esta carpeta, resuelve la tarea "
    "editando los archivos y escribe RESPUESTA.md."
)
VALIDADOR_EXTRA = (
    "class ValidadorExtra {\n"
    "    fun validar(): Boolean {\n"
    "        return true\n"
    "    }\n"
    "}"
)


def leer_archivo(path):
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def escribir_archivo(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


class CarpetaBase(unittest.TestCase):
    """Directorios temporales y chat de trabajo."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        self.home = os.path.join(self.base, "home")
        self.ia_root = os.path.join(self.base, "ia")
        self.workspace = os.path.join(self.ia_root, "ofuscador")
        os.makedirs(self.home)
        os.makedirs(self.ia_root)
        self.store = ChatStore(self.home)
        self.chat = self.store.create(
            "prueba", "mejorar el catalogo del proyecto", "carpeta", []
        )
        self.store.save(self.chat)

    def enviar(self, message, fragments, force=False, resolutions=None, config=None):
        return send_turn(
            self.chat,
            message,
            fragments,
            Options(),
            self.workspace,
            force=force,
            resolutions=resolutions,
            config=config,
            store=self.store,
        )

    def ruta_ws(self, *parts):
        return os.path.join(self.workspace, self.chat.id, *parts)

    def leer(self, *parts):
        return leer_archivo(self.ruta_ws(*parts))

    def chat_json(self):
        return leer_archivo(os.path.join(self.home, "chats", self.chat.id + ".json"))


class TestPrimerEnvio(CarpetaBase):
    """08 H.3: primer send_turn con el ejemplo dorado."""

    def test_primer_envio(self):
        result = self.enviar(
            GOLDEN_PROMPT,
            [
                Fragment("LibroRepository.kt", GOLDEN_REPO),
                Fragment("LibroApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.starter_message, STARTER)
        ws = os.path.join(self.workspace, self.chat.id)
        for name in ("INSTRUCCIONES.md", "PROMPT.md", "Cls1.kt", "Cls2.kt"):
            self.assertTrue(os.path.isfile(os.path.join(ws, name)), name)
        self.assertEqual(leer_archivo(os.path.join(ws, "Cls1.kt")), OBF_BLOQUE_1)
        self.assertEqual(leer_archivo(os.path.join(ws, "Cls2.kt")), OBF_BLOQUE_2)
        self.assertTrue(os.path.isfile(os.path.join(ws, ".ofuscador-chat")))
        self.assertEqual(
            leer_archivo(os.path.join(ws, ".ofuscador-chat")).strip(), self.chat.id
        )
        for name in os.listdir(ws):
            with open(os.path.join(ws, name), "rb") as handle:
                data = handle.read()
            self.assertNotIn(b"LibroRepository", data)
            self.assertNotIn(b"buscarLibros", data)
            self.assertNotIn(b"LibroApi", data)
            self.assertNotIn(b"tienda", data)
        self.assertFalse(any(name.endswith(".json") for name in os.listdir(ws)))
        chat_guardado = self.store.load(self.chat.id)
        self.assertEqual(len(chat_guardado.turns), 1)


class TestSegundoTurno(CarpetaBase):
    """08 H.4: solo se escribe lo nuevo; PROMPT.md lista sin cambios."""

    def preparar(self):
        result = self.enviar(
            GOLDEN_PROMPT,
            [
                Fragment("LibroRepository.kt", GOLDEN_REPO),
                Fragment("LibroApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        antes = {}
        for name in ("Cls1.kt", "Cls2.kt"):
            path = os.path.join(self.workspace, self.chat.id, name)
            antes[name] = (os.stat(path).st_mtime_ns, leer_archivo(path))
        return antes

    def test_los_otros_archivos_no_se_reescriben(self):
        antes = self.preparar()
        result = self.enviar("agrega validacion", [Fragment("ValidadorExtra.kt", VALIDADOR_EXTRA)])
        self.assertTrue(result.ok)
        for name in ("Cls1.kt", "Cls2.kt"):
            path = os.path.join(self.workspace, self.chat.id, name)
            estado = (os.stat(path).st_mtime_ns, leer_archivo(path))
            self.assertEqual(estado, antes[name])
        prompt = self.leer("PROMPT.md")
        self.assertIn("Cls4.kt", prompt)
        self.assertIn("sin cambios: Cls1.kt, Cls2.kt", prompt)


class TestReenvio(CarpetaBase):
    """08 H.5: identico unchanged; modificado agrega version 2."""

    def setUp(self):
        super().setUp()
        result = self.enviar(
            GOLDEN_PROMPT,
            [
                Fragment("LibroRepository.kt", GOLDEN_REPO),
                Fragment("LibroApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)

    def test_identico_es_sin_cambios(self):
        result = self.enviar("igual", [Fragment("LibroRepository.kt", GOLDEN_REPO)])
        self.assertTrue(result.ok)
        self.assertIn("Cls1.kt", result.unchanged)
        self.assertEqual(len(self.chat.blocks[0].versions), 1)
        self.assertIn("sin cambios: Cls1.kt", self.leer("PROMPT.md"))

    def test_modificado_agrega_version_2(self):
        modificado = GOLDEN_REPO.replace(
            "api.buscar(titulo)", "api.buscar(titulo, titulo)"
        )
        result = self.enviar("ajuste", [Fragment("LibroRepository.kt", modificado)])
        self.assertTrue(result.ok)
        record = self.chat.blocks[0]
        self.assertEqual(len(record.versions), 2)
        self.assertEqual(record.versions[-1].origin, "humano")
        self.assertEqual(
            leer_archivo(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            record.versions[-1].obf_text,
        )
        self.assertIn("actualizados por el humano", self.leer("PROMPT.md"))
        self.assertIn("Cls1.kt", self.leer("PROMPT.md"))


class TestConflicto(CarpetaBase):
    """08 H.6: conflicto entre la edicion de la IA y la del humano."""

    def setUp(self):
        super().setUp()
        result = self.enviar("base", [Fragment("LibroRepository.kt", GOLDEN_REPO)])
        self.assertTrue(result.ok)
        self.record = self.chat.blocks[0]

    def editar_como_ia(self):
        path = os.path.join(self.workspace, self.chat.id, "Cls1.kt")
        escribir_archivo(path, leer_archivo(path) + "\nval prop9 = 1\n")

    def test_conflicto_sin_resolucion(self):
        self.editar_como_ia()
        estado_ia = leer_archivo(os.path.join(self.workspace, self.chat.id, "Cls1.kt"))
        modificado = GOLDEN_REPO.replace(
            "api.buscar(titulo)", "api.buscar(titulo, titulo)"
        )
        result = self.enviar("cambio mio", [Fragment("LibroRepository.kt", modificado)])
        self.assertFalse(result.ok)
        self.assertEqual(result.conflicts[0]["block_id"], "b1")
        self.assertEqual(result.conflicts[0]["filename_real"], "LibroRepository.kt")
        self.assertEqual(
            leer_archivo(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            estado_ia,
        )
        self.assertEqual(len(self.record.versions), 1)
        self.assertEqual(len(self.store.load(self.chat.id).turns), 1)

    def test_resolucion_humano(self):
        self.editar_como_ia()
        modificado = GOLDEN_REPO.replace(
            "api.buscar(titulo)", "api.buscar(titulo, titulo)"
        )
        result = self.enviar(
            "cambio mio",
            [Fragment("LibroRepository.kt", modificado)],
            resolutions={"b1": "humano"},
        )
        self.assertTrue(result.ok)
        record = self.chat.blocks[0]
        self.assertEqual(
            leer_archivo(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            record.versions[-1].obf_text,
        )

    def test_resolucion_ia(self):
        self.editar_como_ia()
        estado_ia = leer_archivo(os.path.join(self.workspace, self.chat.id, "Cls1.kt"))
        modificado = GOLDEN_REPO.replace(
            "api.buscar(titulo)", "api.buscar(titulo, titulo)"
        )
        result = self.enviar(
            "cambio mio",
            [Fragment("LibroRepository.kt", modificado)],
            resolutions={"b1": "ia"},
        )
        self.assertTrue(result.ok)
        self.assertEqual(
            leer_archivo(os.path.join(self.workspace, self.chat.id, "Cls1.kt")),
            estado_ia,
        )
        self.assertEqual(self.chat.blocks[0].versions[-1].origin, "ia")


class TestBloques(CarpetaBase):
    """08 H.7: etiquetas, sufijos y modos new/update/auto."""

    def test_mismo_archivo_dos_etiquetas(self):
        result = self.enviar(
            "dos partes",
            [
                Fragment("Extra.kt", "class Extra {\n    val dato = 1\n}", label="parte1"),
                Fragment("Extra.kt", "class Extra {\n    val dato2 = 2\n}", label="parte2"),
            ],
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.workspace, self.chat.id)
        self.assertTrue(os.path.isfile(os.path.join(ws, "Cls1.kt")))
        self.assertTrue(os.path.isfile(os.path.join(ws, "Cls1__2.kt")))

    def test_mode_new_con_clave_existente(self):
        self.enviar("primero", [Fragment("Extra.kt", "class Extra {}")])
        with self.assertRaises(ChatError):
            self.enviar("otro", [Fragment("Extra.kt", "class Extra {}", mode="new")])

    def test_mode_update_sin_clave(self):
        with self.assertRaises(ChatError):
            self.enviar("primero", [Fragment("Extra.kt", "class Extra {}", mode="update")])

    def test_mode_auto_actualiza(self):
        self.enviar("primero", [Fragment("Extra.kt", "class Extra {\n    val dato = 1\n}")])
        self.enviar("segundo", [Fragment("Extra.kt", "class Extra {\n    val dato = 2\n}")])
        self.assertEqual(len(self.chat.blocks[0].versions), 2)


class TestAtomicidad(CarpetaBase):
    """08 H.8: con errores no se escribe ni se guarda nada."""

    def preparar(self):
        result = self.enviar("base", [Fragment("LibroRepository.kt", GOLDEN_REPO)])
        self.assertTrue(result.ok)
        return (self.chat_json(), self.leer("Cls1.kt"))

    def test_fuga_sin_force(self):
        antes = self.preparar()
        result = self.enviar(
            "mira https://ejemplo.com/x",
            [Fragment("LibroRepository.kt", GOLDEN_REPO + "\n// cambio")],
        )
        self.assertFalse(result.ok)
        self.assertTrue(result.report.errors)
        self.assertEqual(self.chat_json(), antes[0])
        self.assertEqual(self.leer("Cls1.kt"), antes[1])

    def test_fuga_con_force_no_bloquea(self):
        result = self.enviar(
            "mira https://ejemplo.com/x",
            [Fragment("LibroRepository.kt", GOLDEN_REPO)],
            force=True,
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.report.errors)

    def test_roundtrip_falla_no_escribe(self):
        antes = self.preparar()
        modificado = GOLDEN_REPO.replace(
            "api.buscar(titulo)", "api.buscar(titulo, titulo)"
        )
        with mock.patch(
            "ofuscador.carpeta.check_roundtrip",
            return_value=(
                "error de ida y vuelta: primer token distinto en la"
                " posicion 1 (tipo IDENT)"
            ),
        ):
            with self.assertRaises(ChatError):
                self.enviar(
                    "cambio", [Fragment("LibroRepository.kt", modificado)], force=True
                )
        self.assertEqual(self.chat_json(), antes[0])
        self.assertEqual(self.leer("Cls1.kt"), antes[1])


class TestNew(CarpetaBase):
    """08 H.9: NEW_ en un fragmento se deja igual y no es fuga."""

    def test_new_en_fragmento(self):
        codigo = "class NEW_Validador {\n    val NEW_limite = 10\n}"
        result = self.enviar("agrega validador", [Fragment("Extra.kt", codigo)])
        self.assertTrue(result.ok)
        self.assertEqual(result.report.errors, [])
        contenido = self.leer("File1.kt")
        self.assertIn("NEW_Validador", contenido)
        self.assertIn("NEW_limite", contenido)


class TestHistorial(CarpetaBase):
    """08 H.10: historial reofuscado con el mapa actual y recorte."""

    def test_palabra_reconocida_despues(self):
        self.enviar("revisa la funcion validar() del catalogo", [])
        self.enviar("agrega validacion", [Fragment("ValidadorExtra.kt", VALIDADOR_EXTRA)])
        self.enviar("continua", [])
        prompt = self.leer("PROMPT.md")
        self.assertIn("### Turno 1", prompt)
        self.assertNotIn("validar", prompt)
        self.assertRegex(prompt, r"### Turno 1\n[^\n]*fn[0-9]+\(")

    def test_historial_recortado(self):
        self.enviar("a" * 30000, [])
        self.enviar("continua", [])
        prompt = self.leer("PROMPT.md")
        self.assertIn("(historial recortado)", prompt)

    def test_objetivo_ofuscado(self):
        self.chat.goal = "mejorar el CatalogoLibros de la tienda"
        result = self.enviar("empezamos", [Fragment("Extra.kt", "class Extra {\n    val dato = 1\n}")])
        self.assertTrue(result.ok)
        prompt = self.leer("PROMPT.md")
        self.assertNotIn("CatalogoLibros", prompt)
        self.assertIn("## Objetivo del chat", prompt)


class TestCollect(CarpetaBase):
    """08 H.11 y 12: collect_changes con ediciones simuladas de la IA."""

    def setUp(self):
        super().setUp()
        result = self.enviar(
            GOLDEN_PROMPT,
            [
                Fragment("LibroRepository.kt", GOLDEN_REPO),
                Fragment("LibroApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.workspace, self.chat.id)
        escribir_archivo(
            os.path.join(ws, "Cls1.kt"),
            OBF_BLOQUE_1 + "\nval prop9 = Cls99.contar\n",
        )
        escribir_archivo(
            os.path.join(ws, "NEW_Validador.kt"),
            "class NEW_Validador {\n    val NEW_campo = 1\n}",
        )
        escribir_archivo(os.path.join(ws, "x.txt"), "notas")
        escribir_archivo(
            os.path.join(ws, "RESPUESTA.md"),
            "## Notas\nAjuste en Cls1 listo.\n\n## Pedidos\n- Necesito ver Cls3 completa.\n",
        )
        os.remove(os.path.join(ws, "Cls2.kt"))

    def estados(self, result):
        return {change.name_alias: change.status for change in result.files}

    def test_cambios(self):
        result = collect_changes(self.chat, store=self.store)
        estados = self.estados(result)
        self.assertEqual(estados["Cls1.kt"], "modificado")
        self.assertEqual(estados["NEW_Validador.kt"], "nuevo")
        self.assertEqual(estados["x.txt"], "inesperado")
        self.assertEqual(estados["Cls2.kt"], "borrado")
        modificado = [f for f in result.files if f.status == "modificado"][0]
        self.assertIn("LibroRepository.kt (antes)", modificado.diff)
        self.assertIn("(despues)", modificado.diff)
        nuevo = [f for f in result.files if f.status == "nuevo"][0]
        self.assertEqual(
            nuevo.after_real, "class NEW_Validador {\n    val NEW_campo = 1\n}"
        )
        self.assertIn("Cls99", result.unknown_aliases)
        self.assertEqual(result.notes, "Ajuste en LibroRepository listo.")
        self.assertEqual(result.requests, ["- Necesito ver Libro completa."])
        self.assertEqual(result.new_names["NEW_Validador"], 1)
        self.assertEqual(result.new_names["NEW_campo"], 1)
        chat = self.store.load(self.chat.id)
        record = [b for b in chat.blocks if b.block_id == "b1"][0]
        self.assertEqual(record.versions[-1].origin, "ia")
        self.assertEqual(chat.pending_requests, ["- Necesito ver Cls3 completa."])

    def test_idempotencia_y_pendientes(self):
        collect_changes(self.chat, store=self.store)
        versiones_antes = sum(len(b.versions) for b in self.chat.blocks)
        turnos_antes = len(self.chat.turns)
        result = collect_changes(self.chat, store=self.store)
        self.assertTrue(all(f.status == "sin_cambios" for f in result.files))
        self.assertEqual(
            sum(len(b.versions) for b in self.chat.blocks), versiones_antes
        )
        self.assertEqual(len(self.chat.turns), turnos_antes)
        pendientes = new_names_pending(self.chat)
        self.assertEqual(pendientes["NEW_Validador"], ["NEW_Validador.kt"])
        self.assertIn("NEW_campo", pendientes)
        self.chat.resolved_new.append("NEW_campo")
        self.assertNotIn("NEW_campo", new_names_pending(self.chat))


class TestControl(CarpetaBase):
    """08 H.13 y 15: archivos de control y cli_instructions_filename."""

    def preparar(self):
        result = self.enviar("base", [Fragment("Extra.kt", "class Extra {\n    val dato = 1\n}")])
        self.assertTrue(result.ok)

    def test_control_modificado_por_la_ia(self):
        self.preparar()
        ws = os.path.join(self.workspace, self.chat.id)
        escribir_archivo(os.path.join(ws, "INSTRUCCIONES.md"), "texto de la IA\n")
        result = collect_changes(self.chat, store=self.store)
        self.assertTrue(any("control" in w for w in result.warnings))
        self.enviar("reenvio", [])
        self.assertEqual(self.leer("INSTRUCCIONES.md"), load_folder_instructions())

    def test_cli_filename(self):
        result = self.enviar(
            "mensaje",
            [Fragment("Extra.kt", "class Extra {\n    val dato = 1\n}")],
            config={"cli_instructions_filename": "AGENTS.md"},
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.workspace, self.chat.id)
        self.assertEqual(
            leer_archivo(os.path.join(ws, "AGENTS.md")),
            leer_archivo(os.path.join(ws, "INSTRUCCIONES.md")),
        )
        escribir_archivo(os.path.join(ws, "RESPUESTA.md"), "## Notas\nlisto\n")
        collect = collect_changes(
            self.chat, config={"cli_instructions_filename": "AGENTS.md"}, store=self.store
        )
        self.assertFalse(any(f.name_alias == "AGENTS.md" for f in collect.files))

    def test_cli_filename_invalido(self):
        with self.assertRaises(ChatError):
            self.enviar("mensaje", [], config={"cli_instructions_filename": "sub/dir.md"})
        with self.assertRaises(ChatError):
            self.enviar("mensaje", [], config={"cli_instructions_filename": ".."})


class TestRecorridoCompleto(CarpetaBase):
    """08 H.19: recorrido completo sin nombres reales ni residuos."""

    def test_recorrido(self):
        result = self.enviar(
            GOLDEN_PROMPT,
            [
                Fragment("LibroRepository.kt", GOLDEN_REPO),
                Fragment("LibroApi.kt", GOLDEN_API),
            ],
        )
        self.assertTrue(result.ok)
        ws = os.path.join(self.ia_root, "ofuscador", self.chat.id)
        escribir_archivo(
            os.path.join(ws, "RESPUESTA.md"),
            "## Notas\nCambio listo en Cls1.\n\n## Pedidos\n- Nada por ahora.\n",
        )
        escribir_archivo(os.path.join(ws, "Cls1.kt"), OBF_BLOQUE_1 + "\nval NEW_extra = 1\n")
        collect = collect_changes(self.chat, store=self.store)
        self.assertTrue(collect.files)
        self.store.delete(self.chat.id)
        self.assertFalse(os.path.exists(ws))
        for root, dirs, files in os.walk(self.ia_root):
            for name in files:
                with open(os.path.join(root, name), "rb") as handle:
                    data = handle.read()
                self.assertNotIn(b"LibroRepository", data)
                self.assertNotIn(b"buscarLibros", data)
                self.assertNotIn(b"LibroApi", data)


class TestEscaneoPlainWords(unittest.TestCase):
    """plain_words_matching solo excusa palabras en minuscula (04 F)."""

    def _scan(self, text, plain):
        from types import SimpleNamespace

        from ofuscador.carpeta import _scan_written_text
        from ofuscador.mapping import Mapping
        from ofuscador.textproc import Report

        mapping = Mapping()
        mapping.ensure_symbol("Pagos", "Cls")
        mapping.ensure_symbol("monto", "prop")
        work = SimpleNamespace(
            terms=[], goal="revisa Pagos y el monto", turns=[], mapping=mapping
        )
        report = Report()
        prose_report = Report()
        prose_report.plain_words_matching.extend(plain)
        _scan_written_text(text, work, "", report, prose_report)
        return report

    def test_minuscula_excusada(self):
        report = self._scan("revisa Cls1 y el monto", ["monto"])
        self.assertEqual(report.errors, [])

    def test_mayuscula_no_excusada(self):
        report = self._scan("revisa Pagos y el monto", ["Pagos", "monto"])
        self.assertEqual(len(report.errors), 1)
        self.assertNotIn("Pagos", report.errors[0])


if __name__ == "__main__":
    unittest.main()
