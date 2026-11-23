"""Tokens por turno y total del chat (uso que devuelve el proveedor)."""

import json
import os
import shutil
import subprocess
import unittest

from types import SimpleNamespace

from ofuscador.chats import Turn
from ofuscador.proveedor import extraer_uso
from ofuscador.server import WEB_DIR
from ofuscador.views import api_result_view, chat_view, tokens_chat

from test_api import BaseApi

NODE = shutil.which("node")


class TestExtraerUso(unittest.TestCase):
    def test_openai(self):
        datos = {"usage": {"prompt_tokens": 12480, "completion_tokens": 1203, "total_tokens": 1}}
        self.assertEqual(extraer_uso("openai", datos), {"entrada": 12480, "salida": 1203})

    def test_anthropic_suma_cache_a_la_entrada(self):
        uso = {"input_tokens": 10, "output_tokens": 5,
               "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000}
        self.assertEqual(extraer_uso("anthropic", {"usage": uso}), {"entrada": 1110, "salida": 5})
        self.assertEqual(extraer_uso("anthropic", {"usage": {"input_tokens": 3, "output_tokens": 4}}),
                         {"entrada": 3, "salida": 4})

    def test_cache_invalido_se_ignora(self):
        uso = {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": "x"}
        self.assertEqual(extraer_uso("anthropic", {"usage": uso}), {"entrada": 10, "salida": 5})

    def test_ausente_o_raro_es_none(self):
        raros = [
            {}, {"usage": None}, {"usage": []}, {"usage": {}},
            {"usage": {"prompt_tokens": 5}},
            {"usage": {"prompt_tokens": "5", "completion_tokens": 1}},
            {"usage": {"prompt_tokens": -1, "completion_tokens": 1}},
            {"usage": {"prompt_tokens": 1.5, "completion_tokens": 1}},
            {"usage": {"prompt_tokens": True, "completion_tokens": 1}},
            {"usage": {"prompt_tokens": None, "completion_tokens": 1}},
        ]
        for datos in raros:
            self.assertIsNone(extraer_uso("openai", datos), datos)
        self.assertIsNone(extraer_uso("anthropic", {"usage": {"input_tokens": 1}}))
        self.assertIsNone(extraer_uso("openai", None))
        # Un 0 informado por el proveedor es dato valido.
        self.assertEqual(extraer_uso("openai", {"usage": {"prompt_tokens": 0, "completion_tokens": 0}}),
                         {"entrada": 0, "salida": 0})


def con_uso(falso, uso):
    original = falso.respuesta

    def respuesta():
        codigo, datos = original()
        if uso is not None:
            datos["usage"] = uso
        return codigo, datos

    falso.respuesta = respuesta
    return falso


class TestEnvioConTokens(BaseApi):
    def test_openai_guarda_tokens_en_la_respuesta(self):
        falso = con_uso(self.proveedor(), {"prompt_tokens": 12480, "completion_tokens": 1203})
        resultado = self.enviar(falso)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(resultado.tokens, {"entrada": 12480, "salida": 1203})
        respuesta = self.chat.turns[-1]
        self.assertEqual(respuesta.meta["tokens"], {"entrada": 12480, "salida": 1203})
        self.assertNotIn("tokens", self.chat.turns[0].meta)
        self.assertIn('"tokens"', self.json_chat())
        self.assertEqual(api_result_view(resultado)["tokens"], {"entrada": 12480, "salida": 1203})
        vista = chat_view(self.chat)
        self.assertEqual(vista["turns"][1]["tokens"], {"entrada": 12480, "salida": 1203})
        self.assertEqual(vista["tokens"], {"entrada": 12480, "salida": 1203, "parcial": False})

    def test_anthropic(self):
        falso = con_uso(self.proveedor(tipo="anthropic"),
                        {"input_tokens": 20, "output_tokens": 7, "cache_read_input_tokens": 80})
        resultado = self.enviar(falso)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(self.chat.turns[-1].meta["tokens"], {"entrada": 100, "salida": 7})

    def test_sin_usage_no_guarda_nada(self):
        resultado = self.enviar(self.proveedor())
        self.assertTrue(resultado.ok, resultado.error)
        self.assertIsNone(resultado.tokens)
        self.assertNotIn("tokens", self.chat.turns[-1].meta)
        self.assertNotIn("tokens", chat_view(self.chat)["turns"][1])
        self.assertIsNone(chat_view(self.chat)["tokens"])

    def test_total_parcial_si_falta_un_turno(self):
        self.enviar(con_uso(self.proveedor(), {"prompt_tokens": 100, "completion_tokens": 10}))
        self.enviar(self.proveedor(), message="sigamos con otra cosa")
        self.enviar(con_uso(self.proveedor(), {"prompt_tokens": 50, "completion_tokens": 5}),
                    message="y una mas")
        self.assertEqual(chat_view(self.chat)["tokens"],
                         {"entrada": 150, "salida": 15, "parcial": True})


def turno(n, role, tokens=None):
    meta = {"tokens": tokens} if tokens is not None else {}
    return Turn(n=n, role=role, text="x", at="2026-11-22T00:00:00", meta=meta)


class TestTotalDelChat(unittest.TestCase):
    def chat(self, turnos):
        return SimpleNamespace(turns=turnos)

    def test_vacio_es_none(self):
        self.assertIsNone(tokens_chat(self.chat([])))
        self.assertIsNone(tokens_chat(self.chat([turno(1, "mensaje"), turno(2, "respuesta")])))

    def test_mixto(self):
        chat = self.chat([
            turno(1, "mensaje"), turno(2, "respuesta", {"entrada": 10, "salida": 2}),
            turno(3, "mensaje"), turno(4, "respuesta"),
            turno(5, "mensaje"), turno(6, "respuesta", {"entrada": 30, "salida": 3}),
        ])
        self.assertEqual(tokens_chat(chat), {"entrada": 40, "salida": 5, "parcial": True})

    def test_completo_no_es_parcial(self):
        chat = self.chat([turno(1, "respuesta", {"entrada": 1, "salida": 0})])
        self.assertEqual(tokens_chat(chat), {"entrada": 1, "salida": 0, "parcial": False})

    def test_dato_corrupto_no_cuenta(self):
        chat = self.chat([turno(1, "respuesta", {"entrada": "9", "salida": 1}),
                          turno(2, "respuesta", "raro")])
        self.assertIsNone(tokens_chat(chat))


SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
console.log(vm.runInContext(`JSON.stringify([
  textoTokens({entrada: 12480, salida: 1203}),
  textoTokens({entrada: 0, salida: 999}),
  textoTokens({entrada: 1234567, salida: 12}),
  textoTokens(null)
])`, ctx));
"""


class TestPagina(unittest.TestCase):
    def leer(self, nombre):
        with open(os.path.join(str(WEB_DIR), nombre), encoding="utf-8") as handle:
            return handle.read()

    @unittest.skipUnless(NODE, "node no esta instalado")
    def test_formato_con_separador_de_miles(self):
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, os.path.join(str(WEB_DIR), "core.js")],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        self.assertEqual(json.loads(salida), [
            "entrada 12.480 \u00b7 salida 1.203",
            "entrada 0 \u00b7 salida 999",
            "entrada 1.234.567 \u00b7 salida 12",
            "",
        ])

    def test_la_pagina_muestra_el_total_en_el_icono(self):
        chats = self.leer("chats.js")
        self.assertIn("actualizarTokens()", chats)
        self.assertIn("chat.tokens", chats)
        html = self.leer("index.html")
        self.assertIn('id="btn-tokens"', html)
        self.assertNotIn('id="chat-tokens"', html)
        # El desglose vive en el popover: ya no hay nota bajo cada respuesta.
        self.assertNotIn("turno.tokens", self.leer("linea.js"))
