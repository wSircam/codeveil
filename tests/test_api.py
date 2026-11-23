"""Tests del modo API directa (etapa 7 simplificada).

Un proveedor falso local (http.server en un hilo, puerto 0) imita los
dos tipos de API (openai y anthropic), registra headers y cuerpo de
cada peticion y devuelve una respuesta con texto y un bloque de codigo
en alias. Dominio ficticio: una tienda de mascotas.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from codeveil import proveedor as prov
from codeveil.api import preview_turn_api, send_turn_api
from codeveil.carpeta import Fragment
from codeveil.lenguajes import perfiles
from codeveil.chats import ChatError, ChatStore
from codeveil.respuesta import partir, restaurar
from codeveil.template import SISTEMA_API_FALLBACK, load_api_system
from codeveil.views import chat_view

KEY = "sk-falsa-0123456789abcdef"
CODIGO = (
    "package com.tienda.mascotas\n\n"
    "class MascotaRepositorio(private val api: MascotaServicio) {\n"
    "    fun buscarMascotas(nombre: String): List<Mascota> {\n"
    '        return api.listar("perros/" + nombre)\n'
    "    }\n"
    "}"
)
CODIGO_RAZA = "class Raza(val etiqueta: String)"
MENSAJE = "en `buscarMascotas` agrega un filtro por edad; despues usaremos `Raza`"
NOMBRES_REALES = (
    "MascotaRepositorio", "MascotaServicio", "buscarMascotas", "Mascota",
    "tienda", "mascotas", "perros/",
)
# Raza solo se conoce como nombre de codigo desde el segundo turno.
NOMBRES_TURNO_2 = NOMBRES_REALES + ("Raza", "etiqueta")
RESPUESTA_IA = (
    "Agregue el filtro en `fn1` de Cls1 usando NEW_edad.\n\n"
    "Archivo: Cls1.kt\n"
    "```kotlin\n"
    "class Cls1(private val prop1: Cls2) {\n"
    "    fun fn1(prop2: String, NEW_edad: Int): List<Cls3> {\n"
    '        return prop1.fn2("STR_1" + prop2)\n'
    "    }\n"
    "}\n"
    "```\n"
    "Falta revisar fn2."
)


class ProveedorFalso:
    """Servidor HTTP local que imita un proveedor de modelos."""

    def __init__(self, tipo="openai", modo="ok", espera=0.0):
        self.tipo, self.modo, self.espera = tipo, modo, espera
        self.recibidas = []
        falso = self

        class RequestHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                largo = int(self.headers.get("Content-Length") or 0)
                bruto = self.rfile.read(largo)
                falso.recibidas.append({
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "bruto": bruto.decode("utf-8"),
                    "body": json.loads(bruto.decode("utf-8")),
                })
                if falso.espera:
                    time.sleep(falso.espera)
                partes = falso.flujo(falso.recibidas[-1]["body"])
                if partes is not None:
                    # Respuesta SSE (test_en_vivo.py): HTTP/1.0 sin largo,
                    # termina al cerrar la conexion.
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for parte in partes:
                        self.wfile.write(parte)
                        self.wfile.flush()
                    return
                codigo, datos = falso.respuesta()
                cuerpo = json.dumps(datos).encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

        class Servidor(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                return

        self.servidor = Servidor(("127.0.0.1", 0), RequestHandler)
        # poll_interval corto: shutdown() espera un ciclo de sondeo (0.5 s por defecto).
        threading.Thread(
            target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        self.puerto = self.servidor.server_address[1]

    def respuesta(self):
        if self.modo == "500":
            return 500, {"error": "detalle interno " + KEY + " MascotaRepositorio"}
        if self.modo == "401":
            return 401, {"error": {"message": "clave invalida " + KEY}}
        if self.tipo == "anthropic":
            return 200, {"content": [{"type": "text", "text": RESPUESTA_IA}]}
        return 200, {"choices": [{"message": {"role": "assistant", "content": RESPUESTA_IA}}]}

    def flujo(self, cuerpo):
        """Pedazos SSE a mandar, o None para responder JSON (por defecto)."""
        return None

    def base_url(self) -> str:
        if self.tipo == "anthropic":
            return "http://127.0.0.1:%d" % self.puerto
        return "http://127.0.0.1:%d/v1" % self.puerto

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


def config_para(falso, timeout=5):
    return {
        "providers": [{
            "name": "falso",
            "type": falso.tipo,
            "baseURL": falso.base_url(),
            "models": [{"id": "modelo-uno", "name": "Modelo uno"}],
        }],
        "default_model": {"provider": "falso", "model": "modelo-uno"},
        "timeout": timeout,
    }


class BaseApi(unittest.TestCase):
    """Home temporal con la API key en archivo y un chat api."""

    tipo = "openai"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        self.workspace = os.path.join(tmp.name, "trabajo")
        os.makedirs(self.home)
        with open(os.path.join(self.home, "api_key_falso.txt"), "w", encoding="utf-8") as handle:
            handle.write(KEY + "\n")
        self.store = ChatStore(self.home)
        self.chat = self.store.create("prueba", "mejorar buscarMascotas", "api", [])
        self.store.save(self.chat)

    def proveedor(self, **kwargs):
        falso = ProveedorFalso(tipo=kwargs.pop("tipo", self.tipo), **kwargs)
        self.addCleanup(falso.cerrar)
        return falso

    def enviar(self, falso, message=MENSAJE, fragments=None, rebuild=False, timeout=5):
        if fragments is None:
            fragments = [Fragment("MascotaRepositorio.kt", CODIGO)]
        return send_turn_api(
            self.chat, message, fragments, None, config_para(falso, timeout),
            self.home, rebuild=rebuild, store=self.store,
        )

    def json_chat(self) -> str:
        with open(os.path.join(self.home, "chats", self.chat.id + ".json"), encoding="utf-8") as h:
            return h.read()

    def assert_sin_reales(self, texto, nombres=NOMBRES_REALES):
        for nombre in nombres:
            self.assertNotIn(nombre, texto)


class TestOpenAI(BaseApi):
    """Recorrido completo con un proveedor tipo openai."""

    def test_envio_historial_y_restauracion(self):
        falso = self.proveedor()
        previa = preview_turn_api(self.chat, MENSAJE, [Fragment("MascotaRepositorio.kt", CODIGO)])
        resultado = self.enviar(falso)
        self.assertTrue(resultado.ok, resultado.error)
        pedido = falso.recibidas[0]
        self.assertEqual(pedido["path"], "/v1/chat/completions")
        self.assertEqual(pedido["headers"]["authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY, pedido["bruto"])
        self.assertEqual(pedido["body"]["model"], "modelo-uno")
        mensajes = pedido["body"]["messages"]
        self.assertEqual([m["role"] for m in mensajes], ["system", "user"])
        self.assertEqual(mensajes[0]["content"], previa.sistema)
        self.assertEqual(mensajes[1:], previa.mensajes)
        self.assert_sin_reales(pedido["bruto"])
        usuario = mensajes[1]["content"]
        for alias in ("Archivo: Cls1.kt", "class Cls1(", "fun fn1(", '"STR_1"', "`fn1`"):
            self.assertIn(alias, usuario)
        self.assertIn("Objetivo: mejorar fn1", usuario)

        # Lo servido esta restaurado; en disco queda ofuscado.
        vista = chat_view(self.chat)
        respuesta = vista["turns"][1]
        codigo = [s for s in respuesta["segmentos"] if s["tipo"] == "codigo"][0]
        self.assertEqual(codigo["nombre"], "MascotaRepositorio.kt")
        self.assertIn("fun buscarMascotas(nombre: String, NEW_edad: Int)", codigo["code"])
        self.assertIn('"perros/"', codigo["code"])
        self.assertIn("`buscarMascotas` de MascotaRepositorio", respuesta["text"])
        self.assertIn("NEW_edad", vista["new_pending"])
        self.assertEqual(json.loads(self.json_chat())["turns"][1]["text"], RESPUESTA_IA)
        self.assertNotIn(KEY, self.json_chat())
        self.assertNotIn(KEY, json.dumps(vista))

        # Segundo turno: historial user/assistant y reofuscacion con el mapa actual.
        resultado = self.enviar(falso, "ahora usa la clase nueva", [Fragment("Raza.kt", CODIGO_RAZA)])
        self.assertTrue(resultado.ok, resultado.error)
        mensajes = falso.recibidas[1]["body"]["messages"]
        self.assertEqual([m["role"] for m in mensajes], ["system", "user", "assistant", "user"])
        self.assertEqual(mensajes[2]["content"], RESPUESTA_IA)
        self.assertIn("class Cls1(", mensajes[1]["content"])
        self.assert_sin_reales(falso.recibidas[1]["bruto"], NOMBRES_TURNO_2)
        self.assertIn("Archivo: Cls4.kt", mensajes[3]["content"])
        self.assertTrue(mensajes[1]["content"].rstrip().endswith("```"))
        self.assertIn("usaremos `Cls4`", mensajes[1]["content"])

    def test_reconstruir(self):
        falso = self.proveedor()
        self.assertTrue(self.enviar(falso).ok)
        self.assertTrue(self.enviar(falso, "otro", [Fragment("Raza.kt", CODIGO_RAZA)]).ok)
        resultado = self.enviar(falso, "", [], rebuild=True)
        self.assertTrue(resultado.ok, resultado.error)
        mensajes = falso.recibidas[2]["body"]["messages"]
        self.assertEqual([m["role"] for m in mensajes], ["system", "user"])
        contenido = mensajes[1]["content"]
        self.assertIn("Objetivo: mejorar fn1", contenido)
        self.assertIn("Archivo: Cls1.kt", contenido)
        self.assertIn("Archivo: Cls4.kt", contenido)
        self.assert_sin_reales(falso.recibidas[2]["bruto"], NOMBRES_TURNO_2)
        self.assertTrue(self.chat.turns[-2].meta["rebuild"])
        # El siguiente envio parte del turno reconstruido.
        self.assertTrue(self.enviar(falso, "sigue", []).ok)
        roles = [m["role"] for m in falso.recibidas[3]["body"]["messages"]]
        self.assertEqual(roles, ["system", "user", "assistant", "user"])

    def test_no_toca_workspace(self):
        falso = self.proveedor()
        self.assertTrue(self.enviar(falso).ok)
        self.assertFalse(os.path.exists(self.workspace))
        self.assertIsNone(self.chat.workspace_path)


class TestAnthropic(BaseApi):
    """Mismo recorrido con un proveedor tipo anthropic."""

    tipo = "anthropic"

    def test_headers_y_cuerpo(self):
        falso = self.proveedor()
        resultado = self.enviar(falso)
        self.assertTrue(resultado.ok, resultado.error)
        pedido = falso.recibidas[0]
        self.assertEqual(pedido["path"], "/v1/messages")
        self.assertEqual(pedido["headers"]["x-api-key"], KEY)
        self.assertEqual(pedido["headers"]["anthropic-version"], "2023-06-01")
        self.assertNotIn("authorization", pedido["headers"])
        self.assertNotIn(KEY, pedido["bruto"])
        cuerpo = pedido["body"]
        self.assertEqual(cuerpo["model"], "modelo-uno")
        self.assertGreater(cuerpo["max_tokens"], 0)
        self.assertIn("NEW_", cuerpo["system"])
        self.assertEqual([m["role"] for m in cuerpo["messages"]], ["user"])
        self.assert_sin_reales(pedido["bruto"])
        segmentos = resultado.respuesta["segmentos"]
        self.assertIn("buscarMascotas", segmentos[1]["code"])


class TestErrores(BaseApi):
    """Errores HTTP, timeout, red y fugas: sin key y sin cambios en el chat."""

    def comprobar_fallo(self, resultado, fragmento):
        self.assertFalse(resultado.ok)
        self.assertIn(fragmento, resultado.error)
        self.assertNotIn(KEY, resultado.error)
        self.assertNotIn("127.0.0.1", resultado.error)
        self.assertNotIn("Mascota", resultado.error)
        self.assertEqual(self.store.load(self.chat.id).turns, [])
        self.assertNotIn(KEY, self.json_chat())

    def test_http_500_y_401(self):
        self.comprobar_fallo(self.enviar(self.proveedor(modo="500")), "HTTP 500")
        self.comprobar_fallo(self.enviar(self.proveedor(modo="401")), "HTTP 401")

    def test_timeout(self):
        falso = self.proveedor(espera=1.5)
        self.comprobar_fallo(self.enviar(falso, timeout=0.3), "tiempo de espera")

    def test_red_caida(self):
        falso = self.proveedor()
        falso.cerrar()
        self.comprobar_fallo(self.enviar(falso), "error de red")

    def test_excepcion_sin_cadena(self):
        falso = self.proveedor(modo="500")
        destino = prov.resolver(config_para(falso))
        with self.assertRaises(prov.ProviderError) as capturado:
            prov.llamar(destino, KEY, "sistema", [{"role": "user", "content": "hola"}])
        self.assertIsNone(capturado.exception.__context__)
        self.assertIsNone(capturado.exception.__cause__)

    def test_fuga_no_envia_y_force_si(self):
        falso = self.proveedor()
        resultado = self.enviar(falso, "mira https://ejemplo.com/x")
        self.assertFalse(resultado.ok)
        self.assertEqual(falso.recibidas, [])
        resultado = send_turn_api(
            self.chat, "mira https://ejemplo.com/x", [], None, config_para(falso),
            self.home, force=True, store=self.store,
        )
        self.assertTrue(resultado.ok, resultado.error)

    def test_ida_y_vuelta_no_se_fuerza(self):
        falso = self.proveedor()
        with mock.patch("codeveil.api.check_roundtrip", return_value="ida y vuelta fallida"):
            with self.assertRaises(ChatError):
                send_turn_api(self.chat, MENSAJE, [Fragment("MascotaRepositorio.kt", CODIGO)],
                              None, config_para(falso), self.home, force=True)
            previa = preview_turn_api(self.chat, MENSAJE, [Fragment("MascotaRepositorio.kt", CODIGO)])
        self.assertTrue(previa.bloquea)
        self.assertEqual(falso.recibidas, [])


class TestConfiguracion(unittest.TestCase):
    """Resolucion de proveedor y lectura de la API key."""

    def test_sin_proveedores(self):
        with self.assertRaises(prov.ProviderError) as capturado:
            prov.resolver({"providers": []})
        self.assertIn("no hay proveedores", str(capturado.exception))

    def test_resolver_y_validaciones(self):
        base = {"name": "p", "baseURL": "https://modelos.ejemplo.test/v1", "models": ["m1", "m2"]}
        destino = prov.resolver({"providers": [base]})
        self.assertEqual((destino.tipo, destino.modelo, destino.timeout), ("openai", "m1", 120.0))
        with self.assertRaises(prov.ProviderError):
            prov.resolver({"providers": [dict(base, baseURL="http://modelos.ejemplo.test")]})
        with self.assertRaises(prov.ProviderError):
            prov.resolver({"providers": [dict(base, type="otro")]})
        with self.assertRaises(prov.ProviderError):
            prov.resolver({"providers": [base]}, "p", "m9")

    def test_api_key_archivo_y_entorno(self):
        with tempfile.TemporaryDirectory() as home:
            with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_MI_PROV": KEY}):
                self.assertEqual(prov.leer_api_key(home, "mi-prov"), KEY)
            with open(os.path.join(home, "api_key_mi-prov.txt"), "w", encoding="utf-8") as h:
                h.write("otra-clave\n")
            self.assertEqual(prov.leer_api_key(home, "mi-prov"), "otra-clave")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CODEVEIL_API_KEY_NADIE", None)
                with self.assertRaises(prov.ProviderError) as capturado:
                    prov.leer_api_key(home, "nadie")
            self.assertIn("falta la API key", str(capturado.exception))
            with self.assertRaises(prov.ProviderError):
                prov.leer_api_key(home, "../fuera")


class TestSistemaApi(unittest.TestCase):
    """El mensaje de sistema nombra solo los lenguajes del perfil del chat."""

    def test_android_por_defecto(self):
        texto = load_api_system()
        self.assertEqual(texto, load_api_system(perfiles.ANDROID))
        for esperado in ("Este chat es de Kotlin, Java, scripts de Gradle y layouts XML de Android.",
                         "(kotlin, java, groovy o xml)", "Archivo: Cls1.kt",
                         "res_id_N", "res_string_N", "res_layout_N", "resIdN",
                         "ResLayoutNBinding", "NEW_", "@+id/NEW_tv_aviso", "STR_1"):
            self.assertIn(esperado, texto)
        for ausente in ("Swift", "swift", "{{", "}}"):
            self.assertNotIn(ausente, texto)
        self.assertFalse(texto.endswith(chr(10)))
        texto.encode("ascii")

    def test_ios_solo_swift(self):
        texto = load_api_system(perfiles.IOS)
        for esperado in ("Este chat es de Swift.", "(swift)", "Archivo: Cls1.swift",
                         "NEW_Cls.swift", "STR_1"):
            self.assertIn(esperado, texto)
        for ausente in ("Kotlin", "kotlin", "XML", "res_id_N", "@+id/", ".kt", "{{"):
            self.assertNotIn(ausente, texto)
        texto.encode("ascii")

    def test_respaldo_tiene_los_huecos(self):
        for hueco in ("{{LENGUAJES}}", "{{ETIQUETAS}}", "{{EJEMPLO}}", "{{EXTRA}}",
                      "{{EXTENSION}}"):
            self.assertIn(hueco, SISTEMA_API_FALLBACK)
        SISTEMA_API_FALLBACK.encode("ascii")

    def test_respaldo_lleno_por_perfil(self):
        with mock.patch("codeveil.template._read_file", return_value=None):
            android = load_api_system(perfiles.ANDROID)
            ios = load_api_system(perfiles.IOS)
        self.assertIn("kotlin, java, groovy o xml", android)
        self.assertIn("res_id_N", android)
        self.assertIn("(swift)", ios)
        self.assertNotIn("XML", ios)
        self.assertNotIn("{{", android + ios)

    def test_la_vista_previa_usa_el_perfil_del_chat(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("t", "meta", "api", [], "ios")
            previa = preview_turn_api(chat, "revisa", [Fragment("A.swift", "struct A {}")])
        self.assertTrue(previa.ok, previa.error)
        self.assertIn("Este chat es de Swift.", previa.texto)
        self.assertNotIn("Kotlin", previa.texto)


class TestRespuesta(unittest.TestCase):
    """Particion de la respuesta libre en texto y bloques."""

    def test_partir(self):
        texto = "hola\n```kotlin Cls1.kt\nval x = 1\n```\nfin\n~~~\nsin cierre"
        segmentos = partir(texto)
        self.assertEqual([s["tipo"] for s in segmentos], ["texto", "codigo", "texto", "codigo"])
        self.assertEqual(segmentos[1]["nombre"], "Cls1.kt")
        self.assertEqual(segmentos[1]["lang"], "kotlin")
        self.assertEqual(segmentos[3]["code"], "sin cierre")

    def test_linea_archivo(self):
        texto = "Archivo de pruebas abajo\n\n**Archivo:** `Cls2.kt`\n```kotlin\nval y = 2\n```"
        segmentos = partir(texto)
        self.assertEqual(segmentos[0], {"tipo": "texto", "text": "Archivo de pruebas abajo"})
        self.assertEqual(segmentos[1]["nombre"], "Cls2.kt")
        sin_nombre = partir("Archivo de pruebas\n```\nx\n```")
        self.assertEqual(sin_nombre[1]["nombre"], "")

    def test_ejemplo_dorado_4_3_a_4_4(self):
        """03, 4.3 -> 4.4: el campo text restaurado coincide exacto."""
        from test_obfuscate import build_doc

        from codeveil.obfuscate import obfuscate
        from codeveil.textproc import Options

        mapping = obfuscate(build_doc(), Options()).mapping
        respuesta_4_3 = (
            "Para propagar el parametro idioma hay que tocar `fn1` en Cls1 y `fn2` en Cls2.\n"
            "\n"
            "En Cls1.kt:\n"
            "\n"
            "```kotlin\n"
            "fun fn1(prop2: String, NEW_idioma: String): List<Cls3> {\n"
            '    println("STR_1")\n'
            "    return prop1.fn2(prop2, NEW_idioma)\n"
            "}\n"
            "```\n"
            "\n"
            "En Cls2.kt:\n"
            "\n"
            "```kotlin\n"
            'fun fn2(@Query("STR_3") prop2: String, @Query("idioma") NEW_idioma: String): List<Cls3>\n'
            "```\n"
            "\n"
            "Si quieres, mandame los campos de Cls3.\n"
        )
        esperado_4_4 = (
            "Para propagar el parametro idioma hay que tocar `buscarLibros` en LibroRepository "
            "y `buscar` en LibroApi.\n"
            "\n"
            "En LibroRepository.kt:\n"
            "\n"
            "```kotlin\n"
            "fun buscarLibros(titulo: String, NEW_idioma: String): List<Libro> {\n"
            '    println("hola buscando $titulo")\n'
            "    return api.buscar(titulo, NEW_idioma)\n"
            "}\n"
            "```\n"
            "\n"
            "En LibroApi.kt:\n"
            "\n"
            "```kotlin\n"
            'fun buscar(@Query("titulo") titulo: String, @Query("idioma") NEW_idioma: String): List<Libro>\n'
            "```\n"
            "\n"
            "Si quieres, mandame los campos de Libro."
        )
        restaurada = restaurar(respuesta_4_3, mapping)
        self.assertEqual(restaurada["text"], esperado_4_4)
        self.assertEqual(restaurada["new_names"], {"NEW_idioma": 3})
        self.assertEqual(restaurada["avisos"], [])
        self.assertEqual([s["tipo"] for s in restaurada["segmentos"]],
                         ["texto", "codigo", "texto", "codigo", "texto"])
        self.assertEqual({s["lang"] for s in restaurada["segmentos"] if s["tipo"] == "codigo"},
                         {"kotlin"})

    def test_restaurar_sin_mapa(self):
        from codeveil.mapping import Mapping

        restaurada = restaurar("usa NEW_x\n```\nval NEW_y = 2\n```", Mapping())
        self.assertEqual(restaurada["new_names"], {"NEW_x": 1, "NEW_y": 1})


if __name__ == "__main__":
    unittest.main()
