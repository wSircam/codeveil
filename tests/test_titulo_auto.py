"""Titulo automatico de un chat nuevo (titulo.py).

Proveedor falso de test_api: el pedido del titulo se reconoce por su
mensaje de sistema (templates/titulo_api.md) y se contesta con un titulo
en alias; la llamada principal tarda un poco para comprobar que el
titulo se pide en paralelo.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import (  # noqa: E402
    CODIGO, MENSAJE, NOMBRES_REALES, RESPUESTA_IA, BaseApi, ProveedorFalso, config_para,
)
from test_api_servidor import ENTRADA, BaseServidorApi  # noqa: E402

from ofuscador import titulo as modulo_titulo  # noqa: E402
from ofuscador.api import send_turn_api  # noqa: E402
from ofuscador.carpeta import Fragment  # noqa: E402
from ofuscador.titulo import MAX_TITULO, TituloAuto, limpiar_titulo  # noqa: E402
from ofuscador.views import chat_view  # noqa: E402

INICIO_TITULO = "Escribe un titulo corto"


def es_titulo(cuerpo) -> bool:
    if "system" in cuerpo:
        return str(cuerpo["system"]).startswith(INICIO_TITULO)
    return str(cuerpo["messages"][0]["content"]).startswith(INICIO_TITULO)


class TituloFalso(ProveedorFalso):
    """Contesta el titulo o la respuesta segun el pedido; la llamada
    principal tarda `espera_principal` segundos."""

    def __init__(self, titulo='"Filtro por edad en `fn1`."', modo_titulo="ok",
                 uso_titulo=None, espera_principal=0.4, **kwargs):
        super().__init__(**kwargs)
        self.titulo, self.modo_titulo, self.uso_titulo = titulo, modo_titulo, uso_titulo
        self.espera_principal = espera_principal
        self.local = threading.local()
        self.llegadas = []

    def flujo(self, cuerpo):
        titulo = es_titulo(cuerpo)
        self.local.titulo = titulo
        self.llegadas.append(("titulo" if titulo else "principal", time.monotonic()))
        if not titulo and self.espera_principal:
            time.sleep(self.espera_principal)
        return None

    def respuesta(self):
        if not getattr(self.local, "titulo", False):
            return super().respuesta()
        if self.modo_titulo == "500":
            return 500, {"error": "fallo"}
        if self.tipo == "anthropic":
            return 200, {"content": [{"type": "text", "text": self.titulo}]}
        datos = {"choices": [{"message": {"role": "assistant", "content": self.titulo}}]}
        if self.uso_titulo:
            datos["usage"] = self.uso_titulo
        return 200, datos

    def pedidos_titulo(self):
        return [r for r in self.recibidas if es_titulo(r["body"])]


class BaseTitulo(BaseApi):
    def setUp(self):
        super().setUp()
        self.chat.title = "Nuevo chat"
        self.chat.title_auto = True
        self.store.save(self.chat)
        self.candado = threading.Lock()

    def falso(self, **kwargs):
        falso = TituloFalso(tipo=kwargs.pop("tipo", self.tipo), **kwargs)
        self.addCleanup(falso.cerrar)
        return falso

    def enviar_con_titulo(self, falso, message=MENSAJE, force=False, terminar=True):
        titulo = TituloAuto(self.store, self.candado, self.chat.id)
        resultado = send_turn_api(
            self.chat, message, [Fragment("MascotaRepositorio.kt", CODIGO)], None,
            config_para(falso), self.home, force=force, store=self.store, titulo=titulo,
        )
        if terminar:
            titulo.terminar(resultado.ok)
            titulo.esperar(10)
        return resultado, titulo


class TestTituloAuto(BaseTitulo):
    def test_se_pide_en_paralelo_y_se_restaura(self):
        falso = self.falso()
        resultado, titulo = self.enviar_con_titulo(falso)
        self.assertTrue(resultado.ok, resultado.error)
        llegadas = dict(falso.llegadas)
        # El titulo llego mientras la llamada principal seguia esperando.
        self.assertLess(llegadas["titulo"], llegadas["principal"] + falso.espera_principal)
        chat = self.store.load(self.chat.id)
        self.assertEqual(chat.title, "Filtro por edad en buscarMascotas")
        self.assertFalse(chat.title_auto)

    def test_solo_mensaje_ofuscado_y_nombres_alias(self):
        falso = self.falso()
        _, titulo = self.enviar_con_titulo(falso)
        pedidos = falso.pedidos_titulo()
        self.assertEqual(len(pedidos), 1)
        bruto = pedidos[0]["bruto"]
        self.assert_sin_reales(bruto)
        self.assertIn("`fn1`", bruto)
        self.assertIn("Archivos: Cls1.kt", bruto)
        # Nada del codigo: ni el cuerpo de la clase ni el texto literal.
        usuario = titulo.pedido[1][0]["content"]
        for pedazo in ("class Cls1", "fun fn1", "STR_1", "```", "package"):
            self.assertNotIn(pedazo, usuario)
        self.assertNotIn("class Cls1", bruto)
        self.assertEqual(titulo.pedido[1][0]["role"], "user")
        self.assertNotIn("max_tokens", pedidos[0]["body"])  # openai: no se manda

    def test_no_pisa_un_titulo_manual(self):
        falso = self.falso()
        resultado, titulo = self.enviar_con_titulo(falso, terminar=False)
        self.assertTrue(resultado.ok)
        chat = self.store.load(self.chat.id)
        chat.title, chat.title_auto = "Mi titulo", False
        self.store.save(chat)
        titulo.terminar(True)
        titulo.esperar(10)
        self.assertEqual(self.store.load(self.chat.id).title, "Mi titulo")

    def test_falla_silenciosa(self):
        for modo, texto in (("500", "x"), ("ok", "   \n "), ("ok", '"**"')):
            with self.subTest(modo=modo, texto=texto):
                self.setUp()
                falso = self.falso(modo_titulo=modo, titulo=texto)
                resultado, _ = self.enviar_con_titulo(falso)
                self.assertTrue(resultado.ok, resultado.error)
                chat = self.store.load(self.chat.id)
                self.assertEqual(chat.title, "Nuevo chat")
                self.assertFalse(chat.title_auto)
                self.assertEqual(len(chat.turns), 2)

    def test_envio_fallido_no_aplica_nada(self):
        falso = self.falso(modo="500")
        resultado, _ = self.enviar_con_titulo(falso)
        self.assertFalse(resultado.ok)
        chat = self.store.load(self.chat.id)
        self.assertEqual((chat.title, chat.title_auto, chat.turns), ("Nuevo chat", True, []))

    def test_fugas_forzadas_no_piden_titulo(self):
        falso = self.falso()
        resultado, titulo = self.enviar_con_titulo(
            falso, message=MENSAJE + " en 192.168.10.20", force=True)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertTrue(resultado.report.errors)
        self.assertIsNone(titulo.pedido)
        self.assertEqual(falso.pedidos_titulo(), [])
        chat = self.store.load(self.chat.id)
        self.assertEqual(chat.title, "Nuevo chat")
        self.assertFalse(chat.title_auto)

    def test_el_escaneo_del_pedido_bloquea_el_titulo(self):
        def con_fuga(texto, work, message, report, prose):
            report.errors.append("fuga simulada")

        falso = self.falso()
        with mock.patch.object(modulo_titulo, "_scan_written_text", side_effect=con_fuga) as scan:
            resultado, titulo = self.enviar_con_titulo(falso)
        self.assertTrue(resultado.ok)
        self.assertTrue(scan.called)
        self.assertIn(INICIO_TITULO, scan.call_args[0][0])
        self.assertIsNone(titulo.pedido)
        self.assertEqual(falso.pedidos_titulo(), [])

    def test_tokens_del_titulo_suman_al_chat(self):
        falso = self.falso(uso_titulo={"prompt_tokens": 30, "completion_tokens": 5})
        self.enviar_con_titulo(falso)
        chat = self.store.load(self.chat.id)
        self.assertEqual(chat.turns[0].meta["tokens_titulo"], {"entrada": 30, "salida": 5})
        # La respuesta principal no trae uso: total parcial con el titulo.
        self.assertEqual(chat_view(chat)["tokens"], {"entrada": 30, "salida": 5, "parcial": True})


class TestTituloAnthropic(BaseTitulo):
    tipo = "anthropic"

    def test_max_tokens_bajo(self):
        falso = self.falso()
        self.enviar_con_titulo(falso)
        pedido = falso.pedidos_titulo()[0]["body"]
        self.assertEqual(pedido["max_tokens"], modulo_titulo.MAX_TOKENS_TITULO)
        self.assertNotIn("thinking", pedido)
        self.assertEqual(self.store.load(self.chat.id).title, "Filtro por edad en buscarMascotas")


class TestLimpiar(unittest.TestCase):
    def test_limpieza(self):
        casos = {
            '"Filtro por edad"': "Filtro por edad",
            "Titulo: **Arreglar login**.": "Arreglar login",
            "# Revisar `Cls1`\nsegunda linea": "Revisar Cls1",
            "\n\n- Mejorar   la   lista  \n": "Mejorar la lista",
            "\u201cCorregir fallo\u201d": "Corregir fallo",
            "": "",
            "  ": "",
        }
        for entrada, esperado in casos.items():
            self.assertEqual(limpiar_titulo(entrada), esperado, entrada)

    def test_tope(self):
        largo = limpiar_titulo("palabra " * 30)
        self.assertLessEqual(len(largo), MAX_TITULO)
        self.assertFalse(largo.endswith(" "))
        self.assertLessEqual(len(limpiar_titulo("x" * 200)), MAX_TITULO)


class TestTituloServidor(BaseServidorApi):
    """El borrador enviado por la pagina obtiene su titulo."""

    def esperar_titulo(self, chat_id):
        for _ in range(100):
            datos = self.get("/api/chats/%s/titulo" % chat_id)
            if not datos["title_auto"]:
                return datos
            time.sleep(0.05)
        self.fail("el titulo no llego")

    def test_borrador_recibe_titulo(self):
        datos = self.post("/api/chats/nuevo/enviar", dict(ENTRADA))
        self.assertTrue(datos["ok"], datos)
        titulo = self.esperar_titulo(datos["chat_id"])
        # El proveedor falso contesta RESPUESTA_IA tambien al titulo:
        # se limpia a su primera linea, restaurada y con tope.
        esperado = limpiar_titulo(RESPUESTA_IA.split("\n")[0].replace("fn1", "buscarMascotas")
                                  .replace("Cls1", "MascotaRepositorio"))
        self.assertEqual(titulo["title"], esperado)
        chat = self.get("/api/chats/" + datos["chat_id"])
        self.assertEqual(chat["title"], titulo["title"])
        self.assertFalse(chat["title_auto"])
        for nombre in NOMBRES_REALES:
            self.assertNotIn(nombre, self.falso.recibidas[0]["bruto"] + self.falso.recibidas[1]["bruto"])

    def test_editar_apaga_el_titulo_automatico(self):
        chat = self.post("/api/chats", {"mode": "api"})
        self.assertEqual((chat["title"], chat["title_auto"]), ("Nuevo chat", True))
        # Guardar sin cambiar el nombre (solo objetivo) no lo apaga.
        chat = self.post("/api/chats/%s/editar" % chat["id"], {"title": "Nuevo chat", "goal": "g"})
        self.assertTrue(chat["title_auto"])
        chat = self.post("/api/chats/%s/editar" % chat["id"], {"title": "Mio", "goal": "g"})
        self.assertFalse(chat["title_auto"])
        # Con titulo manual, el primer envio no pide titulo.
        self.post("/api/chats/%s/enviar" % chat["id"], dict(ENTRADA))
        self.assertEqual(len(self.falso.recibidas), 1)
        self.assertEqual(self.get("/api/chats/%s/titulo" % chat["id"])["title"], "Mio")


if __name__ == "__main__":
    unittest.main()
