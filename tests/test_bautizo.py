"""NEW_ bautizados con su nombre real (10, seccion 6), versiones de los
fragmentos del chat (GET /bloques) y pedidos sin "?" (respuesta.pedidos).

Dominio ficticio: la tienda de mascotas de test_api.py. La IA responde
con NEW_edad; el humano lo bautiza como edadMinima.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import CODIGO, BaseApi  # noqa: E402
from test_api_servidor import ENTRADA, BaseServidorApi  # noqa: E402

from codeveil.api import preview_turn_api  # noqa: E402
from codeveil.bautizo import bautizar, validar  # noqa: E402
from codeveil.carpeta import Fragment  # noqa: E402
from codeveil.chats import ChatError  # noqa: E402
from codeveil.mapping import Mapping  # noqa: E402
from codeveil.report import check_roundtrip  # noqa: E402
from codeveil.respuesta import es_pedido, pedidos  # noqa: E402
from codeveil.restore import restore_filename, restore_prose  # noqa: E402
from codeveil.server import WEB_DIR  # noqa: E402
from codeveil.views import _changes, block_view, chat_view  # noqa: E402

NODE = shutil.which("node")

# El humano ya renombro NEW_edad en su proyecto y manda el codigo nuevo.
CODIGO_RENOMBRADO = CODIGO.replace(
    "fun buscarMascotas(nombre: String)", "fun buscarMascotas(nombre: String, edadMinima: Int)"
)
# O todavia no lo renombro: manda el NEW_ tal cual.
CODIGO_CON_NEW = CODIGO.replace(
    "fun buscarMascotas(nombre: String)", "fun buscarMascotas(nombre: String, NEW_edad: Int)"
)


class TestMapping(unittest.TestCase):
    def test_bautizar_y_serializar(self):
        mapping = Mapping()
        mapping.ensure_symbol("Mascota", "Cls")
        mapping.assign_new_name("edadMinima", "NEW_edad", "prop")
        self.assertEqual(mapping.assigned_new_names(), {"NEW_edad": "edadMinima"})
        self.assertEqual(mapping.alias_of("edadMinima"), "NEW_edad")
        self.assertEqual(mapping.ensure_symbol("edadMinima", "prop"), "NEW_edad")
        cargado = Mapping.from_json(mapping.to_json())
        self.assertEqual(cargado.assigned_new_names(), {"NEW_edad": "edadMinima"})
        # Los contadores no se mueven: NEW_edad no es un alias numerado.
        self.assertEqual(cargado.counters["prop"], 0)

    def test_restaurar_prosa_y_archivo(self):
        mapping = Mapping()
        mapping.assign_new_name("edadMinima", "NEW_edad", "prop")
        mapping.assign_new_name("Validador", "NEW_Validador", "Cls")
        restaurado = restore_prose("usa NEW_edad y NEW_otro", mapping)
        self.assertEqual(restaurado.text, "usa edadMinima y NEW_otro")
        self.assertEqual(restaurado.new_names, {"NEW_otro": 1})
        self.assertEqual(restore_filename("NEW_Validador.kt", mapping), "Validador.kt")
        self.assertEqual(restore_filename("NEW_Otro.kt", mapping), "NEW_Otro.kt")

    def test_ida_y_vuelta_con_new_sin_renombrar(self):
        mapping = Mapping()
        mapping.assign_new_name("edadMinima", "NEW_edad", "prop")
        self.assertIsNone(check_roundtrip("val x = NEW_edad", "val x = NEW_edad", mapping))
        self.assertIsNone(check_roundtrip("val x = edadMinima", "val x = NEW_edad", mapping))
        self.assertIsNotNone(check_roundtrip("val x = otra", "val x = NEW_edad", mapping))


class TestValidar(BaseApi):
    def setUp(self):
        super().setUp()
        self.chat.mapping.ensure_symbol("Mascota", "Cls")
        self.chat.terms = ["Acme"]

    def error(self, nuevo, real):
        with self.assertRaises(ChatError) as contexto:
            validar(self.chat, nuevo, real)
        return str(contexto.exception)

    def test_errores_claros(self):
        self.assertEqual(self.error("NEW_edad", "  "), "escribe el nombre real")
        self.assertIn("identificador", self.error("NEW_edad", "edad minima").replace(
            "solo letras", "identificador"))
        self.assertIn("invalido", self.error("NEW_edad", "1edad"))
        self.assertIn("invalido", self.error("NEW_edad", "edad-minima"))
        self.assertIn("NEW_", self.error("NEW_edad", "NEW_edad2"))
        self.assertIn("forma de alias", self.error("NEW_edad", "fn12"))
        self.assertIn("ya es un nombre del chat", self.error("NEW_edad", "Mascota"))
        self.assertIn("termino sensible", self.error("NEW_edad", "AcmeValidador"))
        self.assertIn("palabra reservada", self.error("NEW_edad", "fun"))
        self.assertIn("viajaria sin ofuscar", self.error("NEW_edad", "String"))
        self.assertIn("viajaria sin ofuscar", self.error("NEW_edad", "ab"))
        self.assertEqual(self.error("edad", "edadMinima"), "nombre NEW_ invalido")

    def test_no_dos_veces_ni_dos_nombres(self):
        self.chat.resolved_new.append("NEW_edad")
        self.assertEqual(bautizar(self.chat, "NEW_edad", " edadMinima "), "edadMinima")
        self.assertNotIn("NEW_edad", self.chat.resolved_new)
        self.assertIn("ya tiene nombre real", self.error("NEW_edad", "otraEdad"))
        # Otro NEW_ no puede tomar el mismo nombre real.
        self.assertIn("ya es un nombre del chat", self.error("NEW_otra", "edadMinima"))


class TestIdaYVueltaApi(BaseApi):
    """Respuesta guardada con NEW_edad -> se ve como edadMinima; el codigo
    del humano con edadMinima viaja como NEW_edad (nunca en claro)."""

    def setUp(self):
        super().setUp()
        falso = self.proveedor()
        self.assertTrue(self.enviar(falso).ok)
        self.assertIn("NEW_edad", chat_view(self.chat)["new_pending"])
        bautizar(self.chat, "NEW_edad", "edadMinima")
        self.store.save(self.chat)

    def test_respuesta_guardada_se_muestra_con_el_nombre_real(self):
        chat = self.store.load(self.chat.id)
        vista = chat_view(chat)
        codigo = [s for s in vista["turns"][1]["segmentos"] if s["tipo"] == "codigo"][0]
        self.assertIn("fun buscarMascotas(nombre: String, edadMinima: Int)", codigo["code"])
        self.assertIn("edadMinima", vista["turns"][1]["text"])
        self.assertNotIn("NEW_edad", vista["turns"][1]["text"])
        self.assertNotIn("NEW_edad", vista["new_pending"])
        self.assertEqual(vista["new_named"], {"NEW_edad": "edadMinima"})
        # En disco la respuesta sigue ofuscada.
        self.assertIn("NEW_edad", self.json_chat())

    def test_codigo_del_humano_viaja_como_new(self):
        previa = preview_turn_api(
            self.chat, "ahora usa edadMinima en el filtro",
            [Fragment("MascotaRepositorio.kt", CODIGO_RENOMBRADO)],
        )
        self.assertTrue(previa.ok, previa.error)
        self.assertIn("NEW_edad: Int", previa.texto)
        self.assertIn("usa NEW_edad en el filtro", previa.texto)
        self.assertNotIn("edadMinima", previa.texto)
        self.assertNotIn("edadMinima", json.dumps(previa.mensajes))

    def test_envio_real_y_respuesta_siguiente(self):
        falso = self.proveedor()
        resultado = self.enviar(falso, message="listo con edadMinima",
                                fragments=[Fragment("MascotaRepositorio.kt", CODIGO_RENOMBRADO)])
        self.assertTrue(resultado.ok, resultado.error)
        self.assertNotIn("edadMinima", falso.recibidas[0]["bruto"])
        self.assertIn("NEW_edad", falso.recibidas[0]["bruto"])
        # La respuesta nueva (otra vez con NEW_edad) vuelve con el nombre real.
        self.assertIn("edadMinima", resultado.respuesta["text"])

    def test_codigo_con_new_sin_renombrar_no_bloquea(self):
        previa = preview_turn_api(
            self.chat, "", [Fragment("MascotaRepositorio.kt", CODIGO_CON_NEW)],
        )
        self.assertTrue(previa.ok, previa.error)
        self.assertFalse(previa.bloquea)
        self.assertIn("NEW_edad: Int", previa.texto)


class TestBloqueView(BaseApi):
    def test_versiones_restauradas_y_diff(self):
        falso = self.proveedor()
        self.assertTrue(self.enviar(falso).ok)
        self.assertTrue(self.enviar(
            falso, message="otra",
            fragments=[Fragment("MascotaRepositorio.kt", CODIGO_RENOMBRADO)]).ok)
        vista = chat_view(self.chat)
        self.assertNotIn("origin", vista["blocks"][0])
        self.assertEqual(vista["blocks"][0]["versiones"], 2)
        datos = block_view(self.chat, vista["blocks"][0]["block_id"])
        self.assertEqual(datos["filename_real"], "MascotaRepositorio.kt")
        v1, v2 = datos["versiones"]
        self.assertEqual((v1["n"], v1["mensaje"], v2["n"], v2["mensaje"]), (1, 1, 2, 2))
        self.assertEqual(v1["code"], CODIGO)
        self.assertIn("edadMinima", v2["code"])
        self.assertNotIn("buscarMascotas", v2["enviado"])
        self.assertIsNone(v1["cambios"])
        tipos = [c["tipo"] for c in v2["cambios"]]
        self.assertIn("mas", tipos)
        self.assertIn("menos", tipos)
        mas = [c["text"] for c in v2["cambios"] if c["tipo"] == "mas"]
        self.assertTrue(any("edadMinima" in linea for linea in mas))

    def test_bloque_desconocido(self):
        with self.assertRaises(ChatError):
            block_view(self.chat, "b99")

    def test_cambios_resume_lineas_iguales(self):
        viejo = "\n".join("l%d" % n for n in range(20))
        nuevo = viejo.replace("l10", "X")
        cambios = _changes(viejo, nuevo)
        self.assertEqual(cambios[0], {"tipo": "salto", "text": "7 lineas iguales"})
        self.assertEqual([c["tipo"] for c in cambios].count("menos"), 1)
        self.assertEqual(cambios[-1], {"tipo": "salto", "text": "6 lineas iguales"})


class TestServidor(BaseServidorApi):
    def chat_enviado(self):
        chat = self.post("/api/chats", {"title": "t", "goal": "mejorar buscarMascotas", "terms": []})
        ruta = "/api/chats/%s/" % chat["id"]
        self.assertTrue(self.post(ruta + "enviar", ENTRADA)["ok"])
        return chat["id"], ruta

    def test_bautizar_por_http(self):
        chat_id, ruta = self.chat_enviado()
        error = self.post(ruta + "nuevo-resuelto", {"name": "NEW_edad", "real_name": "1x"}, 400)
        self.assertIn("nombre real invalido", error["error"])
        error = self.post(ruta + "nuevo-resuelto", {"name": "NEW_edad", "real_name": ""}, 400)
        self.assertEqual(error["error"], "escribe el nombre real")
        ok = self.post(ruta + "nuevo-resuelto", {"name": "NEW_edad", "real_name": "edadMinima"})
        self.assertEqual(ok, {"ok": True, "real_name": "edadMinima"})
        vista = self.get("/api/chats/" + chat_id)
        self.assertNotIn("NEW_edad", vista["new_pending"])
        self.assertEqual(vista["new_named"], {"NEW_edad": "edadMinima"})
        # Ignorar sigue funcionando sin real_name.
        self.assertEqual(self.post(ruta + "nuevo-resuelto", {"name": "NEW_otro"}), {"ok": True})

    def test_versiones_por_http(self):
        chat_id, _ = self.chat_enviado()
        vista = self.get("/api/chats/" + chat_id)
        block_id = vista["blocks"][0]["block_id"]
        datos = self.get("/api/chats/%s/bloques/%s" % (chat_id, block_id))
        self.assertEqual(datos["versiones"][0]["code"], ENTRADA["fragments"][0]["code"])
        self.assertIn("error", self.get("/api/chats/%s/bloques/b99" % chat_id))
        self.assertIn("error", self.get("/api/chats/%s/bloques/x1" % chat_id))
        self.assertIn("error", self.get("/api/chats/no-valido/bloques/b1"))


class TestPedidos(unittest.TestCase):
    def test_pedidos_sin_signo(self):
        texto = (
            "Hice el cambio.\n\n"
            "Si me pasas el layout lo ajusto.\n\n"
            "- Pasame el `build.gradle`.\n"
            "- **Comparteme** MascotaServicio.\n"
            "- Necesito ver el adapter.\n"
            "- Necesito que me mandes el modelo.\n"
            "- Mandame el log.\n"
            "- Envia el stacktrace completo.\n"
            "- Necesito cambiar el filtro.\n"
            "- Si pasas null falla.\n"
            "- Enviado el parche."
        )
        self.assertEqual(pedidos([{"tipo": "texto", "text": texto}]), [
            "Si me pasas el layout lo ajusto.",
            "Pasame el `build.gradle`.",
            "Comparteme MascotaServicio.",
            "Necesito ver el adapter.",
            "Necesito que me mandes el modelo.",
            "Mandame el log.",
            "Envia el stacktrace completo.",
        ])

    def test_tildes_y_signos(self):
        a_tilde, i_tilde, abre = chr(0xE1), chr(0xED), chr(0xBF)
        self.assertTrue(es_pedido("P" + a_tilde + "same el archivo"))
        self.assertTrue(es_pedido("Env" + i_tilde + "ame el log"))
        self.assertTrue(es_pedido("Por favor, comparteme"))
        self.assertTrue(es_pedido(abre + "Si me pasas el log"))
        self.assertFalse(es_pedido("Necesitamos el log"))
        self.assertFalse(es_pedido(""))


def leer_web(nombre):
    with open(os.path.join(str(WEB_DIR), nombre), encoding="utf-8") as handle:
        return handle.read()


class TestEstatico(unittest.TestCase):
    def test_nadie_tapa_la_funcion_api(self):
        # Bug: `var api = chat.mode === "api"` en renderPanel tapaba la
        # funcion global api() y "Ya renombrado" fallaba sin hacer nada.
        import re

        patron = re.compile(r"\b(?:var|let|const)\s+api\b|function\s*\w*\s*\([^)]*\bapi\b[^)]*\)")
        for nombre in sorted(os.listdir(str(WEB_DIR))):
            if nombre.endswith(".js"):
                self.assertIsNone(patron.search(leer_web(nombre)), nombre)

    def test_pagina_enlaza_dialogo_y_secciones(self):
        html = leer_web("index.html")
        self.assertIn('src="/static/bloques.js"', html)
        self.assertIn('id="dialog-bloque"', html)
        self.assertIn(">Preguntas de la IA</summary>", html)
        self.assertIn('title="Lo que la IA te pidio en su ultima respuesta"', html)
        panel = leer_web("panel.js")
        self.assertIn("real_name: real", panel)
        self.assertIn('"Ignorar"', panel)
        self.assertNotIn("bloque.origin", panel)
        self.assertIn("iniciarBloques();", leer_web("app.js"))


SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
const version = {n: 2, mensaje: 3, code: "a\nb", enviado: "x",
  cambios: [{tipo: "igual", text: "a"}, {tipo: "menos", text: "c"},
            {tipo: "mas", text: "b"}, {tipo: "salto", text: "4 lineas iguales"}]};
const r = vm.runInContext(`JSON.stringify([
  etiquetaVersion(${JSON.stringify(version)}),
  etiquetaVersion({n: 1, mensaje: 0}),
  lineasVista(${JSON.stringify(version)}, "cambios"),
  textoVista(${JSON.stringify(version)}, "codigo"),
  textoVista(${JSON.stringify(version)}, "enviado"),
  lineasVista(null, "codigo")
])`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node no esta instalado")
class TestBloquesJs(unittest.TestCase):
    def test_funciones_puras(self):
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, os.path.join(str(WEB_DIR), "bloques.js")],
            capture_output=True, text=True, timeout=30, check=True,
        )
        etiqueta, sin_mensaje, cambios, codigo, enviado, vacio = json.loads(salida.stdout)
        self.assertEqual(etiqueta, "v2 - mensaje 3")
        self.assertEqual(sin_mensaje, "v1")
        self.assertEqual(cambios, [
            {"clase": "", "texto": "  a"},
            {"clase": "diff-menos", "texto": "- c"},
            {"clase": "diff-mas", "texto": "+ b"},
            {"clase": "diff-salto", "texto": "  ... 4 lineas iguales"},
        ])
        self.assertEqual(codigo, "a\nb")
        self.assertEqual(enviado, "x")
        self.assertEqual(vacio, [])


if __name__ == "__main__":
    unittest.main()
