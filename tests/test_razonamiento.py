"""Razonamiento del modelo: lectura tolerante, guardado y vista."""

import unittest

from ofuscador import api
from ofuscador.proveedor import _razonamiento, _separar_think
from ofuscador.views import chat_view

from test_api import BaseApi


def con_mensaje(falso, cambio):
    """Aplica cambio(datos) a la respuesta del proveedor falso."""
    original = falso.respuesta

    def respuesta():
        codigo, datos = original()
        cambio(datos)
        return codigo, datos

    falso.respuesta = respuesta
    return falso


def openai_campo(clave, valor):
    return lambda datos: datos["choices"][0]["message"].__setitem__(clave, valor)


class TestLectura(unittest.TestCase):
    def test_openai_reasoning_content_y_reasoning(self):
        for clave in ("reasoning_content", "reasoning"):
            datos = {"choices": [{"message": {"content": "x", clave: "pienso"}}]}
            self.assertEqual(_razonamiento("openai", datos), "pienso")

    def test_ausencia_y_datos_raros(self):
        self.assertIsNone(_razonamiento("openai", {"choices": [{"message": {"content": "x"}}]}))
        self.assertIsNone(_razonamiento("openai", {"choices": [{"message": {"reasoning": 5}}]}))
        self.assertIsNone(_razonamiento("openai", {"choices": []}))
        self.assertIsNone(_razonamiento("anthropic", {"content": [{"type": "text", "text": "x"}]}))

    def test_anthropic_thinking_ignora_redacted(self):
        datos = {"content": [
            {"type": "thinking", "thinking": "uno"},
            {"type": "redacted_thinking", "data": "xx"},
            {"type": "thinking", "thinking": "dos"},
            {"type": "text", "text": "hola"},
        ]}
        self.assertEqual(_razonamiento("anthropic", datos), "uno\n\ndos")

    def test_think_solo_al_inicio(self):
        self.assertEqual(_separar_think("<think>a b</think>\nhola"), ("hola", "a b"))
        self.assertEqual(_separar_think("hola <think>a</think>"), ("hola <think>a</think>", None))


class TestEnvio(BaseApi):
    def test_openai_guarda_y_la_vista_restaura(self):
        falso = con_mensaje(self.proveedor(), openai_campo(
            "reasoning_content", "reviso Cls1 y fn1"))
        resultado = self.enviar(falso)
        self.assertTrue(resultado.ok, resultado.error)
        meta = self.chat.turns[-1].meta
        self.assertEqual(meta["razonamiento"], "reviso Cls1 y fn1")
        vista = chat_view(self.chat)["turns"][1]
        self.assertIn("razonamiento", vista)
        self.assertNotIn("Cls1", vista["razonamiento"])
        self.assertIn("MascotaRepositorio", vista["razonamiento"])
        self.assertNotIn("razonamiento", chat_view(self.chat)["turns"][0])

    def test_think_en_content_se_separa_del_texto(self):
        def cambio(datos):
            msg = datos["choices"][0]["message"]
            msg["content"] = "<think>dudo</think>" + msg["content"]
        resultado = self.enviar(con_mensaje(self.proveedor(), cambio))
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(self.chat.turns[-1].meta["razonamiento"], "dudo")
        self.assertNotIn("<think>", self.chat.turns[-1].text)

    def test_anthropic(self):
        def cambio(datos):
            datos["content"].insert(0, {"type": "thinking", "thinking": "analizo"})
        resultado = self.enviar(con_mensaje(self.proveedor(tipo="anthropic"), cambio))
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(self.chat.turns[-1].meta["razonamiento"], "analizo")

    def test_sin_razonamiento_no_hay_clave(self):
        resultado = self.enviar(self.proveedor())
        self.assertTrue(resultado.ok, resultado.error)
        self.assertNotIn("razonamiento", self.chat.turns[-1].meta)
        self.assertNotIn("razonamiento", chat_view(self.chat)["turns"][1])

    def test_tope_de_tamano(self):
        grande = "a" * (api.MAX_RAZONAMIENTO + 5000)
        resultado = self.enviar(con_mensaje(self.proveedor(), openai_campo("reasoning", grande)))
        self.assertTrue(resultado.ok, resultado.error)
        guardado = self.chat.turns[-1].meta["razonamiento"]
        self.assertLessEqual(len(guardado), api.MAX_RAZONAMIENTO + 100)
        self.assertTrue(guardado.endswith(api.AVISO_RAZONAMIENTO))

    def test_no_ensucia_pendientes(self):
        self.enviar(self.proveedor())
        sin = chat_view(self.chat)["new_pending"]
        self.setUp()
        falso = con_mensaje(self.proveedor(), openai_campo(
            "reasoning_content", "pienso en NEW_Algo y Algo"))
        self.enviar(falso)
        vista = chat_view(self.chat)
        self.assertEqual(vista["new_pending"], sin)
        self.assertEqual([b["version"] for b in vista["blocks"]], [1])


if __name__ == "__main__":
    unittest.main()
