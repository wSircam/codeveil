"""Razonamiento y respuesta en vivo (streaming SSE).

- Parser SSE (proveedor_stream.SSEReader) y acumuladores de openai y
  anthropic, con los bytes partidos en cualquier punto.
- Restauracion incremental (envivo.LiveStream): ningun alias llega a la
  pagina aunque el flujo se parta en cualquier caracter.
- Pedido de razonamiento en el cuerpo (reasoning_effort / thinking) y
  el error 400 que sugiere ponerlo en defecto.
- Endpoint /enviar?stream=1 con un proveedor falso SSE.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import (  # noqa: E402
    CODIGO, KEY, NOMBRES_REALES, RESPUESTA_IA, BaseApi, ProveedorFalso, config_para,
)
from test_api_servidor import ENTRADA, BaseServidorApi  # noqa: E402

from codeveil import proveedor as prov  # noqa: E402
from codeveil.api import send_turn_api  # noqa: E402
from codeveil.carpeta import Fragment  # noqa: E402
from codeveil.envivo import LiveStream, prefijo_seguro  # noqa: E402
from codeveil.proveedor_stream import (  # noqa: E402
    SSEReader, cerrar_resultado, estado_para, llamar_en_vivo,
)
from codeveil.respuesta import restaurar  # noqa: E402
from codeveil.restore import WORD_RE, _alias_tables, restore_prose  # noqa: E402
from codeveil.server import ESTATICOS, WEB_DIR  # noqa: E402


def sse_openai(contenido, razon="", uso=True, fin=True, crlf=False):
    """Bytes SSE de openai: razonamiento y texto en pedazos de 5."""
    lineas = []
    for i in range(0, len(razon), 5):
        lineas.append({"choices": [{"delta": {"reasoning_content": razon[i:i + 5]}}]})
    for i in range(0, len(contenido), 5):
        lineas.append({"choices": [{"delta": {"content": contenido[i:i + 5]}}]})
    if uso:
        lineas.append({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7}})
    salto = "\r\n" if crlf else "\n"
    texto = ": comentario" + salto + salto
    texto += "".join("data: " + json.dumps(x) + salto + salto for x in lineas)
    if fin:
        texto += "data: [DONE]" + salto + salto
    return texto.encode("utf-8")


def sse_anthropic(contenido, razon="", fin=True):
    eventos = [
        {"type": "message_start", "message": {"usage": {
            "input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 1}}},
    ]
    indice = 0
    if razon:
        eventos.append({"type": "content_block_start", "index": 0,
                        "content_block": {"type": "thinking", "thinking": ""}})
        for i in range(0, len(razon), 4):
            eventos.append({"type": "content_block_delta", "index": 0,
                            "delta": {"type": "thinking_delta", "thinking": razon[i:i + 4]}})
        indice = 1
    eventos.append({"type": "content_block_start", "index": indice,
                    "content_block": {"type": "text", "text": ""}})
    for i in range(0, len(contenido), 4):
        eventos.append({"type": "content_block_delta", "index": indice,
                        "delta": {"type": "text_delta", "text": contenido[i:i + 4]}})
    eventos.append({"type": "message_delta", "usage": {"output_tokens": 7}})
    if fin:
        eventos.append({"type": "message_stop"})
    return "".join("event: %s\ndata: %s\n\n" % (e["type"], json.dumps(e))
                   for e in eventos).encode("utf-8")


def procesar(tipo, bruto, cortes):
    """Alimenta el parser con bruto partido en cortes; (resultado, deltas)."""
    deltas = {"texto": "", "razonamiento": ""}

    def al_delta(clase, pedazo):
        deltas[clase] += pedazo

    estado = estado_para(tipo, al_delta)
    lector = SSEReader()
    previo = 0
    for corte in list(cortes) + [len(bruto)]:
        for nombre, datos in lector.alimentar(bruto[previo:corte]):
            estado.evento(nombre, datos)
        previo = corte
    for nombre, datos in lector.terminar():
        estado.evento(nombre, datos)
    return cerrar_resultado(estado), deltas


class TestParserSSE(unittest.TestCase):
    def test_openai_partido_en_cada_byte(self):
        contenido = "Hola mundo, aqui va \u00f1 y m\u00e1s."
        bruto = sse_openai(contenido, razon="pienso un rato")
        esperado = (contenido, {"entrada": 11, "salida": 7}, "pienso un rato")
        for corte in range(len(bruto) + 1):
            resultado, deltas = procesar("openai", bruto, [corte])
            self.assertEqual(resultado, esperado, corte)
            self.assertEqual(deltas["texto"], esperado[0])
            self.assertEqual(deltas["razonamiento"], esperado[2])
        resultado, _ = procesar("openai", bruto, range(len(bruto)))
        self.assertEqual(resultado, esperado)

    def test_openai_crlf_y_sin_usage(self):
        resultado, _ = procesar("openai", sse_openai("abc", uso=False, crlf=True), [7, 30])
        self.assertEqual(resultado, ("abc", None, None))

    def test_think_inicial_partido_en_cualquier_punto(self):
        contenido = "  <think>dudo de fn1</think>\n\nRespuesta final"
        bruto = sse_openai(contenido)
        for corte in range(len(bruto) + 1):
            (texto, _, razon), deltas = procesar("openai", bruto, [corte])
            self.assertEqual((texto, razon), ("Respuesta final", "dudo de fn1"))
            self.assertEqual(deltas["razonamiento"], "dudo de fn1")
            self.assertEqual(deltas["texto"], "Respuesta final")

    def test_think_no_inicial_queda_en_el_texto(self):
        (texto, _, razon), deltas = procesar("openai", sse_openai("hola <think>x</think>"), [])
        self.assertEqual((texto, razon), ("hola <think>x</think>", None))
        self.assertEqual(deltas["texto"], texto)

    def test_anthropic_partido_en_cada_byte(self):
        bruto = sse_anthropic("Texto de la respuesta", razon="analizo esto")
        esperado = ("Texto de la respuesta", {"entrada": 15, "salida": 7}, "analizo esto")
        for corte in range(0, len(bruto) + 1, 3):
            resultado, deltas = procesar("anthropic", bruto, [corte, corte + 1])
            self.assertEqual(resultado, esperado, corte)
            self.assertEqual(deltas["razonamiento"], "analizo esto")

    def test_error_a_mitad(self):
        bruto = sse_openai("abc", fin=False, uso=False) + b'data: {"error": {"message": "x"}}\n\n'
        with self.assertRaises(prov.ProviderError) as ctx:
            procesar("openai", bruto, [3])
        self.assertIn("corto la respuesta con un error", str(ctx.exception))
        bruto = sse_anthropic("abc", fin=False) + b'event: error\ndata: {"type": "error"}\n\n'
        with self.assertRaises(prov.ProviderError):
            procesar("anthropic", bruto, [])

    def test_json_roto_y_respuesta_vacia(self):
        with self.assertRaises(prov.ProviderError):
            procesar("openai", b"data: {no json\n\n", [])
        with self.assertRaises(prov.ProviderError):
            procesar("openai", sse_openai(""), [])


class TestRestauracionIncremental(BaseApi):
    def mapa(self):
        falso = self.proveedor()
        self.assertTrue(self.enviar(falso).ok)
        return self.chat.mapping

    def alias(self, mapping):
        symbols, terms, strings = _alias_tables(mapping)
        reales = set(symbols.values()) | set(terms.values())
        return (set(symbols) | set(terms) | set(strings)) - reales

    def correr(self, mapping, tipo, texto, cortes):
        vista = {"texto": "", "razonamiento": ""}
        alias = self.alias(mapping)

        def emitir(clase, datos):
            vista[clase] = datos["todo"] if "todo" in datos else vista[clase] + datos["mas"]
            filtrados = set(WORD_RE.findall(vista[clase])) & alias
            self.assertFalse(filtrados, (cortes, vista[clase]))

        vivo = LiveStream(mapping, emitir, intervalo=0)
        previo = 0
        for corte in list(cortes) + [len(texto)]:
            vivo.delta(tipo, texto[previo:corte])
            previo = corte
        vivo.terminar()
        return vista[tipo]

    def test_respuesta_partida_en_todos_los_puntos(self):
        mapping = self.mapa()
        final = restaurar(RESPUESTA_IA, mapping)["text"]
        self.assertIn("MascotaRepositorio", final)
        for corte in range(len(RESPUESTA_IA) + 1):
            self.assertEqual(self.correr(mapping, "texto", RESPUESTA_IA, [corte]), final)
        self.assertEqual(self.correr(mapping, "texto", RESPUESTA_IA,
                                     range(len(RESPUESTA_IA))), final)

    def test_razonamiento_partido_en_todos_los_puntos(self):
        mapping = self.mapa()
        razon = "reviso Cls1 y fn1, luego STR_1 y prop1"
        final = restore_prose(razon, mapping).text
        for corte in range(len(razon) + 1):
            self.assertEqual(self.correr(mapping, "razonamiento", razon, [corte, corte + 2]), final)

    def test_prefijo_seguro(self):
        self.assertEqual(prefijo_seguro("usa Cls"), "usa ")
        self.assertEqual(prefijo_seguro("usa Cls1."), "usa Cls1.")
        self.assertEqual(prefijo_seguro(""), "")


class TestPedidoDeRazonamiento(unittest.TestCase):
    def destino(self, tipo, pedir, max_tokens=4096):
        return prov.Destination(nombre="p", tipo=tipo, base_url="https://x.test", modelo="m",
                            timeout=5, max_tokens=max_tokens, razonamiento_pedir=pedir)

    def cuerpo(self, destino, stream=False):
        return json.loads(prov.armar_peticion(destino, "k", "s", [], stream=stream)[2])

    def test_openai(self):
        self.assertNotIn("reasoning_effort", self.cuerpo(self.destino("openai", "default")))
        for pedir in ("low", "medium", "high"):
            self.assertEqual(self.cuerpo(self.destino("openai", pedir))["reasoning_effort"], pedir)
        con_stream = self.cuerpo(self.destino("openai", "default"), stream=True)
        self.assertTrue(con_stream["stream"])
        self.assertEqual(con_stream["stream_options"], {"include_usage": True})

    def test_anthropic(self):
        self.assertNotIn("thinking", self.cuerpo(self.destino("anthropic", "default")))
        for pedir, budget in (("low", 1024), ("medium", 4096), ("high", 16384)):
            cuerpo = self.cuerpo(self.destino("anthropic", pedir))
            self.assertEqual(cuerpo["thinking"], {"type": "enabled", "budget_tokens": budget})
            self.assertGreater(cuerpo["max_tokens"], budget)
        cuerpo = self.cuerpo(self.destino("anthropic", "low", max_tokens=8000))
        self.assertEqual(cuerpo["max_tokens"], 8000)
        self.assertTrue(self.cuerpo(self.destino("anthropic", "low"), stream=True)["stream"])

    def test_resolver_lee_el_modelo(self):
        config = {"providers": [{"name": "p", "type": "openai", "baseURL": "https://x.test",
                                 "models": [{"id": "m", "reasoning_display": "live",
                                             "reasoning_effort": "high"}, {"id": "n"}]}]}
        destino = prov.resolver(config, "p", "m")
        self.assertEqual((destino.razonamiento_mostrar, destino.razonamiento_pedir), ("live", "high"))
        destino = prov.resolver(config, "p", "n")
        self.assertEqual((destino.razonamiento_mostrar, destino.razonamiento_pedir),
                         ("final", "default"))


class TestError400(BaseApi):
    def test_400_con_pedido_sugiere_defecto(self):
        falso = self.proveedor()
        falso.respuesta = lambda: (400, {"error": {"message": "unknown field"}})
        for pedir, sugiere in (("high", True), ("default", False)):
            config = config_para(falso)
            config["providers"][0]["models"][0]["reasoning_effort"] = pedir
            resultado = send_turn_api(self.chat, "hola", [Fragment("MascotaRepositorio.kt", CODIGO)],
                                      None, config, self.home, store=self.store)
            self.assertFalse(resultado.ok)
            self.assertIn("HTTP 400", resultado.error)
            self.assertEqual("defecto" in resultado.error, sugiere, resultado.error)
            self.assertNotIn(KEY, resultado.error)
        self.assertEqual(self.chat.turns, [])


class ProveedorSSE(ProveedorFalso):
    """Proveedor falso que contesta en SSE cuando se le pide stream."""

    def __init__(self, tipo="openai", razon="reviso Cls1 y fn1", corte=None, error=False):
        super().__init__(tipo=tipo)
        self.razon, self.corte, self.error = razon, corte, error

    def respuesta(self):
        codigo, datos = super().respuesta()
        if self.tipo == "openai" and codigo == 200:
            datos["choices"][0]["message"]["reasoning_content"] = self.razon
        return codigo, datos

    def flujo(self, cuerpo):
        if not cuerpo.get("stream"):
            return None
        if self.tipo == "anthropic":
            bruto = sse_anthropic(RESPUESTA_IA, razon=self.razon)
        else:
            bruto = sse_openai(RESPUESTA_IA, razon=self.razon)
        if self.error:
            mitad = bruto[:len(bruto) // 2]
            return [mitad[:mitad.rfind(b"\n\n") + 2], b'data: {"error": {"message": "x"}}\n\n']
        if self.corte is not None:
            bruto = bruto[:self.corte]
        return [bruto[i:i + 97] for i in range(0, len(bruto), 97)]


class TestLlamarEnVivo(BaseApi):
    def test_igual_que_sin_streaming(self):
        for tipo in ("openai", "anthropic"):
            falso = ProveedorSSE(tipo=tipo)
            self.addCleanup(falso.cerrar)
            destino = prov.resolver(config_para(falso), "falso", "modelo-uno")
            deltas = []
            texto, uso, razon = llamar_en_vivo(destino, KEY, "s", [{"role": "user", "content": "x"}],
                                               lambda t, p: deltas.append((t, p)))
            self.assertEqual((texto, razon), (RESPUESTA_IA, "reviso Cls1 y fn1"))
            self.assertIsNotNone(uso)
            self.assertTrue(deltas)
            self.assertTrue(falso.recibidas[-1]["body"]["stream"])

    def test_proveedor_que_ignora_stream(self):
        falso = self.proveedor()
        destino = prov.resolver(config_para(falso), "falso", "modelo-uno")
        deltas = []
        texto, _, _ = llamar_en_vivo(destino, KEY, "s", [], lambda t, p: deltas.append((t, p)))
        self.assertEqual(texto, RESPUESTA_IA)
        self.assertEqual(deltas, [("texto", RESPUESTA_IA)])


def config_en_vivo(falso, mostrar="live"):
    config = config_para(falso)
    config["providers"][0]["models"][0]["reasoning_display"] = mostrar
    return config


class BaseEnVivoServidor(BaseServidorApi):
    def setUp(self):
        super().setUp()
        self.falso.cerrar()
        self.usar(ProveedorSSE())

    def usar(self, falso, mostrar="live"):
        self.falso = falso
        self.addCleanup(falso.cerrar)
        config = config_en_vivo(falso, mostrar)
        config["workspace_root"] = self.workspace
        self.servidor.app.config = config

    def chat(self):
        return self.post("/api/chats", {"title": "t", "goal": "mejorar buscarMascotas", "terms": []})

    def en_vivo(self, chat_id, accion="enviar", cuerpo=ENTRADA):
        datos = json.dumps(cuerpo).encode("utf-8")
        conexion = http.client.HTTPConnection("127.0.0.1", self.servidor.server_address[1], timeout=20)
        try:
            conexion.request("POST", "/api/chats/%s/%s?stream=1" % (chat_id, accion), body=datos,
                             headers={"X-Token": self.servidor.app.token,
                                      "Content-Type": "application/json"})
            respuesta = conexion.getresponse()
            tipo = respuesta.getheader("Content-Type")
            texto = respuesta.read().decode("utf-8")
        finally:
            conexion.close()
        self.respuestas += texto
        if "ndjson" not in tipo:
            return respuesta.status, json.loads(texto)
        return respuesta.status, [json.loads(linea) for linea in texto.splitlines() if linea]


class TestEndpointEnVivo(BaseEnVivoServidor):
    def vista(self, eventos, clase):
        texto = ""
        for evento in eventos:
            if evento["evento"] == clase:
                texto = evento["todo"] if "todo" in evento else texto + evento["mas"]
        return texto

    def test_eventos_fin_y_guardado(self):
        chat = self.chat()
        codigo, eventos = self.en_vivo(chat["id"])
        self.assertEqual(codigo, 200)
        self.assertEqual(eventos[-1]["evento"], "fin")
        self.assertTrue(eventos[-1]["resultado"]["ok"], eventos[-1])
        self.assertEqual(sum(1 for e in eventos if e["evento"] == "fin"), 1)
        razon = self.vista(eventos, "razonamiento")
        texto = self.vista(eventos, "texto")
        self.assertIn("MascotaRepositorio", razon)
        self.assertIn("buscarMascotas", texto)
        for alias in ("Cls1", "fn1", "fn2", "prop1", "STR_1"):
            self.assertNotIn(alias, json.dumps(eventos[:-1]))
        cuerpo = self.falso.recibidas[0]["body"]
        self.assertTrue(cuerpo["stream"])
        for nombre in NOMBRES_REALES:
            self.assertNotIn(nombre, self.falso.recibidas[0]["bruto"])
        vista = self.get("/api/chats/" + chat["id"])
        self.assertEqual([t["role"] for t in vista["turns"]], ["mensaje", "respuesta"])
        self.assertIn("MascotaRepositorio", vista["turns"][1]["razonamiento"])
        self.assertEqual(vista["turns"][1]["tokens"], {"entrada": 11, "salida": 7})
        self.assertNotIn(KEY, self.respuestas)
        self.assertNotIn(KEY, self.salida.getvalue())

    def test_error_a_mitad_no_cambia_el_chat(self):
        self.usar(ProveedorSSE(error=True))
        chat = self.chat()
        _, eventos = self.en_vivo(chat["id"])
        fin = eventos[-1]
        self.assertEqual(fin["evento"], "fin")
        self.assertFalse(fin["resultado"]["ok"])
        self.assertIn("error", fin["resultado"]["error"])
        self.assertEqual(self.get("/api/chats/" + chat["id"])["turns"], [])

    def test_flujo_cortado_no_guarda(self):
        self.usar(ProveedorSSE(corte=300))
        chat = self.chat()
        _, eventos = self.en_vivo(chat["id"])
        self.assertFalse(eventos[-1]["resultado"]["ok"])
        self.assertIn("se corto", eventos[-1]["resultado"]["error"])
        self.assertEqual(self.get("/api/chats/" + chat["id"])["turns"], [])

    def test_modelo_final_no_usa_streaming(self):
        self.usar(ProveedorSSE(), mostrar="final")
        chat = self.chat()
        _, eventos = self.en_vivo(chat["id"])
        self.assertEqual([e["evento"] for e in eventos], ["fin"])
        self.assertTrue(eventos[0]["resultado"]["ok"])
        self.assertNotIn("stream", self.falso.recibidas[0]["body"])

    def test_error_antes_de_empezar_es_json(self):
        chat = self.chat()
        codigo, datos = self.en_vivo(chat["id"], cuerpo={"message": "", "fragments": []})
        self.assertEqual(codigo, 400)
        self.assertIn("error", datos)

    def test_reconstruir_en_vivo(self):
        chat = self.chat()
        self.assertTrue(self.en_vivo(chat["id"])[1][-1]["resultado"]["ok"])
        _, eventos = self.en_vivo(chat["id"], "reconstruir", {"message": "", "fragments": []})
        self.assertTrue(eventos[-1]["resultado"]["ok"], eventos[-1])
        self.assertTrue(any(e["evento"] == "texto" for e in eventos))
        self.assertTrue(self.get("/api/chats/" + chat["id"])["turns"][2]["rebuild"])


class TestMostrarNo(BaseEnVivoServidor):
    def test_se_guarda_pero_no_se_muestra(self):
        self.usar(ProveedorSSE(), mostrar="final")
        chat = self.chat()
        self.en_vivo(chat["id"])
        self.assertIn("razonamiento", self.get("/api/chats/" + chat["id"])["turns"][1])
        self.servidor.app.config["providers"][0]["models"][0]["reasoning_display"] = "hidden"
        vista = self.get("/api/chats/" + chat["id"])
        self.assertNotIn("razonamiento", vista["turns"][1])
        self.assertEqual(vista["turns"][1]["role"], "respuesta")



NODE = shutil.which("node")
SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {window: {}};
vm.createContext(ctx);
for (const ruta of process.argv.slice(1)) { vm.runInContext(fs.readFileSync(ruta, "utf8"), ctx); }
const r = vm.runInContext(`(function () {
  estado.config = {proveedores: [{nombre: "p", modelos: [
    {id: "a", razonamiento_mostrar: "vivo"}, {id: "b", razonamiento_mostrar: "final"}]}],
    modelo_por_defecto: {proveedor: "p", modelo: "a"}};
  return JSON.stringify({
    lineas: [partirLineas(""), partirLineas('{"a":1}\\n{"b"'), partirLineas('x\\n\\ny\\n')],
    eventos: [aplicarEvento("ab", {mas: "c"}), aplicarEvento("ab", {todo: "z"}), aplicarEvento("ab", {})],
    vivo: [modeloEnVivo({proveedor: "p", modelo: "a"}), modeloEnVivo({proveedor: "p", modelo: "b"}),
      modeloEnVivo({proveedor: null, modelo: null}), modeloEnVivo({proveedor: "q", modelo: "a"})]
  });
})()`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node no esta instalado")
class TestPaginaEnVivo(unittest.TestCase):
    def test_funciones_puras(self):
        rutas = [os.path.join(str(WEB_DIR), n) for n in ("core.js", "envivo.js")]
        salida = subprocess.run([NODE, "-e", SCRIPT_NODE] + rutas, capture_output=True,
                                text=True, timeout=30, check=True)
        r = json.loads(salida.stdout)
        self.assertEqual(r["lineas"], [
            {"lineas": [], "resto": ""},
            {"lineas": ['{"a":1}'], "resto": '{"b"'},
            {"lineas": ["x", "y"], "resto": ""},
        ])
        self.assertEqual(r["eventos"], ["abc", "z", "ab"])
        self.assertEqual(r["vivo"], [True, False, True, False])

    def test_pagina_enlaza_envivo(self):
        self.assertIn("envivo.js", ESTATICOS)
        with open(os.path.join(str(WEB_DIR), "index.html"), encoding="utf-8") as handle:
            html = handle.read()
        self.assertLess(html.index("envivo.js"), html.index("preview.js"))


if __name__ == "__main__":
    unittest.main()
