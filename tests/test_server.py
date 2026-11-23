"""Tests del servidor y la pagina (08 F, etapa 6).

El servidor se levanta en un hilo con puerto 0 y directorios temporales
como OFUSCADOR_HOME y workspace_root. El recorrido del modo api con un
proveedor falso esta en test_api_servidor.py.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import tempfile
import threading
import unittest

from ofuscador.server import WEB_DIR, crear_servidor
from ofuscador.template import STARTER_MESSAGE

GOLDEN_PROMPT = (
    "`buscarLibros` en LibroRepository llama a `LibroApi.buscar`. "
    "Quiero agregar un parametro idioma que viaje hasta la API."
)
GOLDEN_REPO = (
    "package com.tienda.libros\n\n"
    "import javax.inject.Inject\n\n"
    "class LibroRepository @Inject constructor(private val api: LibroApi) {\n"
    "    // obtiene libros del servidor\n"
    "    fun buscarLibros(titulo: String): List<Libro> {\n"
    '        println("hola buscando $titulo")\n'
    "    return api.buscar(titulo)\n"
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
GOLDEN_FRAGMENTS = [
    {"filename": "LibroRepository.kt", "label": "", "code": GOLDEN_REPO, "mode": "auto"},
    {"filename": "LibroApi.kt", "label": "", "code": GOLDEN_API, "mode": "auto"},
]
NOMBRES_REALES = ("LibroRepository", "LibroApi", "buscarLibros", "com.tienda.libros")
ENTRADA = {
    "message": GOLDEN_PROMPT,
    "fragments": GOLDEN_FRAGMENTS,
    "proveedor": None,
    "modelo": None,
}


class ServidorBase(unittest.TestCase):
    """Servidor en un hilo con directorios temporales (08 F)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        self.home = self.ruta("home")
        self.ia_root = self.ruta("ia")
        self.workspace = self.ruta("ia", "ofuscador")
        os.makedirs(self.home)
        os.makedirs(self.ia_root)
        self.config = {
            "teams": [],
            "workspace_root": self.workspace,
            "ai_root": self.ia_root,
            "cli_instructions_filename": None,
            "ignore_files": [],
            "chat_archive_after_days": 7,
            "chat_delete_after_archived_days": 30,
            "default_mode": "carpeta",
            "port": 8765,
            "providers": [],
            "default_model": None,
        }
        salida, errores = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(errores):
            self.servidor = crear_servidor(self.home, self.config, puerto=0)
        self.salida = salida.getvalue() + errores.getvalue()
        # poll_interval corto: shutdown() espera un ciclo de sondeo (0.5 s por defecto).
        self.hilo = threading.Thread(
            target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.hilo.start()
        # Las limpiezas corren en orden inverso: primero shutdown, luego close.
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.token = self.servidor.app.token
        self.puerto = self.servidor.server_address[1]

    def ruta(self, *partes) -> str:
        return os.path.join(self.base, *partes)

    def peticion(self, metodo, ruta, cuerpo=None, token=None, host=None, bruto=None):
        """Peticion HTTP con captura de stdout y stderr (08 F, item 10)."""
        cabeceras = {}
        datos = bruto
        if cuerpo is not None:
            datos = json.dumps(cuerpo).encode("utf-8")
            cabeceras["Content-Type"] = "application/json"
        elif datos is None and metodo in ("POST", "DELETE"):
            datos = b""
        if datos is not None:
            cabeceras["Content-Length"] = str(len(datos))
        if token is not None:
            cabeceras["X-Token"] = token
        if host:
            cabeceras["Host"] = host
        salida, errores = io.StringIO(), io.StringIO()
        conexion = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        try:
            with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(errores):
                try:
                    conexion.request(metodo, ruta, body=datos, headers=cabeceras)
                except (ConnectionResetError, BrokenPipeError):
                    # El servidor corto al validar (por ejemplo 413) sin
                    # leer el cuerpo; la respuesta ya esta en camino.
                    pass
                respuesta = conexion.getresponse()
                contenido = respuesta.read()
        finally:
            conexion.close()
        self.salida += salida.getvalue() + errores.getvalue()
        return respuesta.status, respuesta.getheaders(), contenido

    def post(self, ruta, cuerpo=None, token="auto", host=None, bruto=None):
        """POST con el token del servidor salvo que se indique otro."""
        usado = self.token if token == "auto" else token
        return self.peticion(
            "POST", ruta, cuerpo=cuerpo, token=usado, host=host, bruto=bruto
        )

    def get(self, ruta, host=None, token="auto"):
        """GET con el token del servidor salvo que se indique otro."""
        usado = self.token if token == "auto" else token
        return self.peticion("GET", ruta, token=usado, host=host)

    def enviar_dorado(self, chat_id):
        """POST /enviar con el ejemplo dorado de 03 (seccion 4.1)."""
        return self.post("/api/chats/%s/enviar" % chat_id, ENTRADA)

    def crear_chat(self, mode="carpeta", terms=None):
        codigo, _, datos = self.post(
            "/api/chats",
            cuerpo={"title": "prueba", "goal": "mejorar el catalogo", "mode": mode, "terms": terms or []},
        )
        self.assertEqual(codigo, 200)
        return json.loads(datos)

    def leer_chat(self, chat_id):
        ruta = os.path.join(self.home, "chats", chat_id + ".json")
        with open(ruta, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def carpeta_de(self, chat_id) -> str:
        return os.path.join(self.workspace, chat_id)


class TestSeguridad(ServidorBase):
    """Items 1 a 3 de 08 F."""

    def test_1_enlace_127(self):
        self.assertEqual(self.servidor.server_address[0], "127.0.0.1")

    def test_2_estaticos_y_404(self):
        codigo, cabeceras, cuerpo = self.get("/")
        self.assertEqual(codigo, 200)
        self.assertIn(self.token, cuerpo.decode("utf-8"))
        valores = {nombre.lower(): valor for nombre, valor in cabeceras}
        self.assertEqual(valores["cache-control"], "no-store")
        self.assertEqual(valores["x-content-type-options"], "nosniff")
        self.assertEqual(valores["referrer-policy"], "no-referrer")
        self.assertEqual(valores["content-security-policy"], "default-src 'self'")
        for ruta in (
            "/static/app.js",
            "/static/core.js",
            "/static/chats.js",
            "/static/snippets.js",
            "/static/preview.js",
            "/static/style.css",
        ):
            codigo, _, _ = self.get(ruta)
            self.assertEqual(codigo, 200)
        codigo, _, _ = self.get("/otra")
        self.assertEqual(codigo, 404)

    def test_3_host_y_token(self):
        codigo, _, _ = self.get("/", host="evil.com")
        self.assertEqual(codigo, 403)
        codigo, _, _ = self.peticion("POST", "/api/chats", token=None)
        self.assertEqual(codigo, 403)
        codigo, _, _ = self.post("/api/chats", {"title": "x"}, token="incorrecto")
        self.assertEqual(codigo, 403)


class TestRecorridoCarpeta(ServidorBase):
    """Items 4, 8 y 10 de 08 F, mas la vista previa de la etapa 6."""

    def test_editar_chat(self):
        chat = self.crear_chat()
        chat_id = chat["id"]
        codigo, _, cuerpo = self.post(
            "/api/chats/%s/editar" % chat_id,
            {"title": "nuevo titulo", "goal": "nuevo objetivo"},
        )
        self.assertEqual(codigo, 200)
        self.assertEqual(json.loads(cuerpo)["title"], "nuevo titulo")
        leido = self.leer_chat(chat_id)
        self.assertEqual(leido["title"], "nuevo titulo")
        self.assertEqual(leido["goal"], "nuevo objetivo")

    def test_4_recorrido_carpeta_con_previsualizar(self):
        chat = self.crear_chat()
        chat_id = chat["id"]
        carpeta = self.carpeta_de(chat_id)

        # Vista previa dos veces: mismo texto y sin efectos (06, seccion 4).
        codigo, _, cuerpo = self.post(
            "/api/chats/%s/previsualizar" % chat_id, ENTRADA
        )
        self.assertEqual(codigo, 200)
        previa = json.loads(cuerpo)
        self.assertTrue(previa["ok"])
        self.assertFalse(os.path.isdir(carpeta))
        snapshot = self.leer_chat(chat_id)
        codigo, _, cuerpo = self.post("/api/chats/%s/previsualizar" % chat_id, ENTRADA)
        self.assertEqual(codigo, 200)
        self.assertEqual(previa["markdown"], json.loads(cuerpo)["markdown"])
        self.assertEqual(self.leer_chat(chat_id), snapshot)

        # Enviar: los archivos aparecen y PROMPT.md coincide con la previa.
        codigo, _, datos = self.post("/api/chats/%s/enviar" % chat_id, ENTRADA)
        self.assertEqual(codigo, 200)
        resultado = json.loads(datos)
        self.assertTrue(resultado["ok"], resultado)
        self.assertEqual(
            sorted(os.listdir(carpeta)),
            [".ofuscador-chat", "Cls1.kt", "Cls2.kt", "INSTRUCCIONES.md", "PROMPT.md"],
        )
        prompt_real = ""
        with open(os.path.join(carpeta, "PROMPT.md"), "r", encoding="utf-8") as handle:
            prompt_real = handle.read()
        self.assertEqual(prompt_real, previa["markdown"])
        todo = ""
        for nombre in sorted(os.listdir(carpeta)):
            with open(os.path.join(carpeta, nombre), "r", encoding="utf-8") as handle:
                todo += handle.read()
        for nombre in NOMBRES_REALES:
            self.assertNotIn(nombre, todo)
            self.assertNotIn(nombre, previa["markdown"])

        # Vista del chat: mensaje real y mensaje inicial de modo carpeta.
        codigo, _, cuerpo = self.get("/api/chats/" + chat_id)
        vista = json.loads(cuerpo)
        self.assertEqual(vista["starter_message"], STARTER_MESSAGE)
        self.assertEqual(len(vista["turns"]), 1)
        self.assertEqual(vista["turns"][0]["role"], "mensaje")
        self.assertEqual(vista["blocks"][0]["filename_real"], "LibroRepository.kt")

        # La IA edita un archivo y escribe RESPUESTA.md; recoger.
        ruta_cls1 = os.path.join(carpeta, "Cls1.kt")
        with open(ruta_cls1, "r", encoding="utf-8") as handle:
            text = handle.read()
        text = text.replace(
            "return prop1.fn2(prop2)", "return prop1.fn2(prop2, NEW_idioma)"
        )
        with open(ruta_cls1, "w", encoding="utf-8") as handle:
            handle.write(text)
        with open(os.path.join(carpeta, "RESPUESTA.md"), "w", encoding="utf-8") as handle:
            handle.write("## Notas\n\nlisto\n\n## Pedidos\n\n- falta NEW_idioma\n")

        codigo, _, cuerpo = self.post("/api/chats/%s/recoger" % chat_id, {})
        self.assertEqual(codigo, 200)
        recogido = json.loads(cuerpo)
        cambios = {c["name_real"]: c for c in recogido["files"]}
        self.assertEqual(cambios["LibroRepository.kt"]["status"], "modificado")
        self.assertIn("LibroRepository.kt (antes)", cambios["LibroRepository.kt"]["diff"])
        self.assertIn("NEW_idioma", cambios["LibroRepository.kt"]["after_real"])
        self.assertIn("NEW_idioma", recogido["new_names"])
        self.assertTrue(any("falta" in p for p in recogido["requests"]))

        # Segunda recoleccion: idempotente (08 H, item 19, a nivel servidor).
        codigo, _, cuerpo = self.post("/api/chats/%s/recoger" % chat_id, {})
        recogido2 = json.loads(cuerpo)
        estados = [c["status"] for c in recogido2["files"]]
        self.assertTrue(all(estado in ("sin_cambios", "inesperado") for estado in estados))
        self.assertEqual(len(self.leer_chat(chat_id)["turns"]), 2)

        # El listado no contiene nombres de codigo (item 8).
        codigo, _, cuerpo = self.get("/api/chats")
        self.assertEqual(codigo, 200)
        listado = json.loads(cuerpo)
        self.assertTrue(any(item["id"] == chat_id for item in listado))
        self.assertNotIn("LibroRepository", cuerpo.decode("utf-8"))

        # Sin nombres reales en la salida capturada (item 10).
        for nombre in NOMBRES_REALES:
            self.assertNotIn(nombre, self.salida)

    def test_8_borrado_con_y_sin_marcador(self):
        chat = self.crear_chat()
        chat_id = chat["id"]
        codigo, _, datos = self.enviar_dorado(chat_id)
        self.assertEqual(codigo, 200)
        self.assertTrue(json.loads(datos)["ok"])
        carpeta = self.carpeta_de(chat_id)
        self.assertEqual(
            sorted(os.listdir(carpeta)),
            [".ofuscador-chat", "Cls1.kt", "Cls2.kt", "INSTRUCCIONES.md", "PROMPT.md"],
        )
        # Sin marcador: la carpeta se conserva (10, seccion 3).
        os.remove(os.path.join(carpeta, ".ofuscador-chat"))
        codigo, _, cuerpo = self.peticion(
            "DELETE", "/api/chats/" + chat_id, token=self.token
        )
        self.assertEqual(codigo, 200)
        self.assertFalse(os.path.exists(os.path.join(self.home, "chats", chat_id + ".json")))
        self.assertTrue(os.path.isdir(carpeta))

        # Con marcador: se borran el JSON y la carpeta.
        chat2 = self.crear_chat()
        codigo, _, datos = self.enviar_dorado(chat2["id"])
        self.assertTrue(json.loads(datos)["ok"])
        carpeta2 = self.carpeta_de(chat2["id"])
        codigo, _, cuerpo = self.peticion(
            "DELETE", "/api/chats/" + chat2["id"], token=self.token
        )
        self.assertEqual(codigo, 200)
        self.assertFalse(os.path.exists(os.path.join(self.home, "chats", chat2["id"] + ".json")))
        self.assertFalse(os.path.isdir(carpeta2))


class TestLimites(ServidorBase):
    """Items 6, 7 y 9 de 08 F."""

    def test_6_cuerpo_grande_y_json_invalido(self):
        chat = self.crear_chat()
        ruta = "/api/chats/%s/enviar" % chat["id"]
        codigo, _, _ = self.post(ruta, bruto=b"x" * (5 * 1024 * 1024 + 1))
        self.assertEqual(codigo, 413)
        codigo, _, cuerpo = self.post(ruta, bruto=b"{no es json")
        self.assertEqual(codigo, 400)
        self.assertIn("error", json.loads(cuerpo))

    def test_7_web_sin_urls_externas(self):
        nombres = (
            "index.html",
            "app.js",
            "core.js",
            "chats.js",
            "snippets.js",
            "preview.js",
            "style.css",
        )
        for nombre in nombres:
            with open(os.path.join(str(WEB_DIR), nombre), "r", encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("http://", text)
            self.assertNotIn("https://", text)

    def test_9_id_invalido(self):
        self.crear_chat()
        codigo, _, cuerpo = self.post("/api/chats/novalido/enviar", {})
        self.assertEqual(codigo, 400)
        self.assertIn("error", json.loads(cuerpo))
        codigo, _, _ = self.post("/api/chats/../x/enviar", {})
        self.assertEqual(codigo, 400)

    def test_config_y_vista(self):
        chat = self.crear_chat()
        codigo, _, cuerpo = self.get("/api/config")
        self.assertEqual(codigo, 200)
        datos = json.loads(cuerpo)
        self.assertEqual(datos["workspace_root"], self.workspace)
        self.assertEqual(datos["default_mode"], "carpeta")
        codigo, _, cuerpo = self.get("/api/chats/" + chat["id"])
        self.assertEqual(codigo, 200)
        vista = json.loads(cuerpo)
        self.assertEqual(vista["starter_message"], STARTER_MESSAGE)
        self.assertEqual(vista["mode"], "carpeta")


class TestVistaPrevia(ServidorBase):
    """Vista previa: terminos detectados, id invalido y chat cerrado."""

    def test_termino_sensible_sobrevive(self):
        chat = self.crear_chat(terms=["bancoxyz"])
        entrada = {
            "message": "revisa la pasarela y avisa en https://ejemplo.com/flujo",
            "fragments": GOLDEN_FRAGMENTS,
            "proveedor": None,
            "modelo": None,
        }
        codigo, _, cuerpo = self.post(
            "/api/chats/%s/previsualizar" % chat["id"], entrada
        )
        self.assertEqual(codigo, 200)
        previa = json.loads(cuerpo)
        self.assertFalse(previa["ok"])
        self.assertTrue(any("URL" in e for e in previa["report"]["errors"]))

    def test_modo_api_vista_previa_sin_efectos(self):
        chat = self.crear_chat(mode="api")
        ruta = "/api/chats/%s/previsualizar" % chat["id"]
        snapshot = self.leer_chat(chat["id"])
        codigo, _, cuerpo = self.post(ruta, ENTRADA)
        self.assertEqual(codigo, 200)
        previa = json.loads(cuerpo)
        self.assertTrue(previa["ok"], previa)
        self.assertEqual([m["role"] for m in previa["mensajes"]], ["user"])
        self.assertIn("Archivo: Cls1.kt", previa["markdown"])
        for nombre in NOMBRES_REALES:
            self.assertNotIn(nombre, previa["markdown"])
        self.assertEqual(self.leer_chat(chat["id"]), snapshot)
        self.assertFalse(os.path.exists(self.workspace))

    def test_modo_api_sin_proveedores(self):
        chat = self.crear_chat(mode="api")
        codigo, _, cuerpo = self.enviar_dorado(chat["id"])
        self.assertEqual(codigo, 200)
        datos = json.loads(cuerpo)
        self.assertFalse(datos["ok"])
        self.assertIn("no hay proveedores configurados", datos["error"])
        self.assertEqual(self.leer_chat(chat["id"])["turns"], [])

    def test_chat_nuevo_por_defecto_es_api(self):
        codigo, _, cuerpo = self.post("/api/chats", {"title": "t", "goal": "g"})
        self.assertEqual(codigo, 200)
        vista = json.loads(cuerpo)
        self.assertEqual(vista["mode"], "api")
        self.assertEqual(vista["starter_message"], "")
        codigo, _, _ = self.post("/api/chats/%s/recoger" % vista["id"], {})
        self.assertEqual(codigo, 400)

    def test_chat_cerrado_rechaza_previsualizar(self):
        chat = self.crear_chat()
        self.post("/api/chats/%s/cerrar" % chat["id"], {})
        codigo, _, cuerpo = self.post(
            "/api/chats/%s/previsualizar" % chat["id"],
            {"message": "hola", "fragments": []},
        )
        self.assertEqual(codigo, 400)
        self.assertIn("error", json.loads(cuerpo))


if __name__ == "__main__":
    unittest.main()
