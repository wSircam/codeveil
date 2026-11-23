"""Tests de "Recrear contexto" con resumen (rebuild con resumen=True).

Proveedor falso local (el de test_api) que distingue el pedido de
resumen (ultimo mensaje = instruccion de templates/resumen_api.md) y
responde un resumen en alias; se revisa el cuerpo crudo que recibe.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import (  # noqa: E402
    CODIGO_RAZA, NOMBRES_TURNO_2, RESPUESTA_IA, BaseApi, ProveedorFalso, config_para,
)
from test_api_servidor import BaseServidorApi, ENTRADA  # noqa: E402

from ofuscador import api  # noqa: E402
from ofuscador.api import TITULO_RESUMEN, preview_turn_api, send_turn_api  # noqa: E402
from ofuscador.carpeta import Fragment  # noqa: E402
from ofuscador.template import load_api_resumen  # noqa: E402
from ofuscador.views import chat_view, tokens_chat  # noqa: E402

RESUMEN_IA = (
    "## Objetivo\n"
    "Agregar un filtro por edad en `fn1` de Cls1.\n\n"
    "## Pendientes\n"
    "- revisar fn2 en Cls1.kt\n"
)
USO_RESPUESTA = {"prompt_tokens": 100, "completion_tokens": 20}
USO_RESUMEN = {"prompt_tokens": 300, "completion_tokens": 40}


class FalsoConResumen(ProveedorFalso):
    """Responde el resumen al pedido de resumen; modo_resumen="500" lo
    hace fallar y modo_principal="500" hace fallar el resto."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.modo_resumen = "ok"
        self.modo_principal = "ok"

    def es_resumen(self, pedido) -> bool:
        mensajes = pedido["body"]["messages"]
        return mensajes[-1]["content"].endswith(load_api_resumen())

    def respuesta(self):
        pedido = self.recibidas[-1]
        if self.es_resumen(pedido):
            if self.modo_resumen == "500":
                return 500, {"error": "fallo"}
            texto, uso = RESUMEN_IA, USO_RESUMEN
        else:
            if self.modo_principal == "500":
                return 500, {"error": "fallo"}
            texto, uso = RESPUESTA_IA, USO_RESPUESTA
        return 200, {"choices": [{"message": {"role": "assistant", "content": texto}}],
                     "usage": uso}

    def resumenes(self) -> int:
        return sum(1 for pedido in self.recibidas if self.es_resumen(pedido))


class BaseResumen(BaseApi):
    def setUp(self):
        super().setUp()
        api._RESUMENES_PENDIENTES.clear()
        self.addCleanup(api._RESUMENES_PENDIENTES.clear)
        self.falso = FalsoConResumen()
        self.addCleanup(self.falso.cerrar)

    def enviar(self, falso, message="sigue", fragments=None, rebuild=False, timeout=5,
               resumen=False):
        if fragments is None:
            fragments = []
        return send_turn_api(
            self.chat, message, fragments, None, config_para(falso, timeout),
            self.home, rebuild=rebuild, store=self.store, resumen=resumen,
        )

    def dos_turnos(self):
        from test_api import CODIGO, MENSAJE
        self.assertTrue(self.enviar(self.falso, MENSAJE,
                                    [Fragment("MascotaRepositorio.kt", CODIGO)]).ok)
        self.assertTrue(self.enviar(self.falso, "otro", [Fragment("Raza.kt", CODIGO_RAZA)]).ok)


class TestResumen(BaseResumen):
    def test_resumen_guardado_y_reenviado(self):
        self.dos_turnos()
        anterior = [dict(m) for m in self.falso.recibidas[1]["body"]["messages"]]
        resultado = self.enviar(self.falso, "", [], rebuild=True, resumen=True)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(len(self.falso.recibidas), 4)

        # Primera llamada: historial tal como viajaria + instruccion de resumen.
        pedido = self.falso.recibidas[2]["body"]["messages"]
        self.assertEqual([m["role"] for m in pedido],
                         ["system", "user", "assistant", "user", "assistant", "user"])
        self.assertEqual(pedido[0], anterior[0])
        self.assertEqual(pedido[1:4], anterior[1:4])
        self.assertEqual(pedido[5]["content"], load_api_resumen())

        # Segunda llamada: rebuild con el resumen tal como llego.
        rebuild = self.falso.recibidas[3]["body"]["messages"]
        self.assertEqual([m["role"] for m in rebuild], ["system", "user"])
        contenido = rebuild[1]["content"]
        self.assertIn(TITULO_RESUMEN + "\n" + RESUMEN_IA.strip(), contenido)
        self.assertTrue(contenido.startswith("Objetivo: mejorar fn1\n\n" + TITULO_RESUMEN))
        self.assertIn("Archivo: Cls1.kt", contenido)
        self.assertIn("Archivo: Cls4.kt", contenido)

        meta = self.chat.turns[-2].meta
        self.assertTrue(meta["rebuild"])
        self.assertEqual(meta["resumen"], RESUMEN_IA.strip())
        guardado = json.loads(self.json_chat())["turns"][-2]["meta"]
        self.assertEqual(guardado["resumen"], RESUMEN_IA.strip())

        # El envio siguiente reconstruye el mismo mensaje (historial estable).
        self.assertTrue(self.enviar(self.falso, "sigue", []).ok)
        siguiente = self.falso.recibidas[4]["body"]["messages"]
        self.assertEqual([m["role"] for m in siguiente], ["system", "user", "assistant", "user"])
        self.assertEqual(siguiente[1]["content"], contenido)
        previa = preview_turn_api(self.chat, "y ahora?", [])
        self.assertEqual(previa.mensajes[0]["content"], contenido)

        # Nada del texto real viaja en ninguna llamada.
        for pedido in self.falso.recibidas:
            self.assert_sin_reales(pedido["bruto"], NOMBRES_TURNO_2)

    def test_fallo_del_resumen_no_cambia_nada(self):
        self.dos_turnos()
        antes = self.json_chat()
        turnos = len(self.chat.turns)
        mapa = self.chat.mapping.to_dict() if hasattr(self.chat.mapping, "to_dict") else None
        self.falso.modo_resumen = "500"
        resultado = self.enviar(self.falso, "mensaje", [], rebuild=True, resumen=True)
        self.assertFalse(resultado.ok)
        self.assertTrue(resultado.error.startswith(api.MSG_RESUMEN), resultado.error)
        self.assertEqual(len(self.falso.recibidas), 3)
        self.assertEqual(len(self.chat.turns), turnos)
        self.assertEqual(self.json_chat(), antes)
        if mapa is not None:
            self.assertEqual(self.chat.mapping.to_dict(), mapa)
        # Reintentar (o desmarcar la casilla) funciona.
        self.falso.modo_resumen = "ok"
        self.assertTrue(self.enviar(self.falso, "mensaje", [], rebuild=True, resumen=True).ok)

    def test_sin_casilla_identico_a_hoy(self):
        self.dos_turnos()
        previa = preview_turn_api(self.chat, "", [], rebuild=True)
        resultado = self.enviar(self.falso, "", [], rebuild=True, resumen=False)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(len(self.falso.recibidas), 3)
        self.assertEqual(self.falso.recibidas[2]["body"]["messages"][1:], previa.mensajes)
        self.assertNotIn(TITULO_RESUMEN, self.falso.recibidas[2]["bruto"])
        meta = self.chat.turns[-2].meta
        self.assertNotIn("resumen", meta)
        self.assertNotIn("tokens_resumen", meta)
        vista = chat_view(self.chat)["turns"][-2]
        self.assertNotIn("resumen_contexto", vista)
        self.assertIsNone(resultado.tokens_resumen)

    def test_tokens_sumados(self):
        self.dos_turnos()
        resultado = self.enviar(self.falso, "", [], rebuild=True, resumen=True)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(resultado.tokens, {"entrada": 100, "salida": 20})
        self.assertEqual(resultado.tokens_resumen, {"entrada": 300, "salida": 40})
        self.assertEqual(self.chat.turns[-2].meta["tokens_resumen"], {"entrada": 300, "salida": 40})
        total = tokens_chat(self.chat)
        self.assertEqual(total, {"entrada": 3 * 100 + 300, "salida": 3 * 20 + 40, "parcial": False})
        vista = chat_view(self.chat)
        self.assertEqual(vista["tokens"], total)
        self.assertEqual(vista["turns"][-2]["tokens_resumen"], {"entrada": 300, "salida": 40})

    def test_resumen_sin_tokens_marca_parcial(self):
        self.dos_turnos()
        self.assertTrue(self.enviar(self.falso, "", [], rebuild=True, resumen=True).ok)
        del self.chat.turns[-2].meta["tokens_resumen"]
        self.assertTrue(tokens_chat(self.chat)["parcial"])

    def test_vista_restaurada_sin_alias(self):
        self.dos_turnos()
        self.assertTrue(self.enviar(self.falso, "", [], rebuild=True, resumen=True).ok)
        vista = chat_view(self.chat)["turns"][-2]
        self.assertTrue(vista["rebuild"])
        texto = vista["resumen_contexto"]
        self.assertIn("`buscarMascotas` de MascotaRepositorio", texto)
        self.assertIn("MascotaRepositorio.kt", texto)
        for alias in ("fn1", "Cls1", "fn2"):
            self.assertNotIn(alias, texto)
            self.assertNotIn(alias, json.dumps(vista["resumen_segmentos"]))
        # "resumen" sigue siendo el resumen de lo enviado.
        self.assertIn("nuevos", vista["resumen"])

    def test_reintento_no_paga_el_resumen_dos_veces(self):
        self.dos_turnos()
        self.falso.modo_principal = "500"
        resultado = self.enviar(self.falso, "", [], rebuild=True, resumen=True)
        self.assertFalse(resultado.ok)
        self.assertEqual(self.falso.resumenes(), 1)
        self.assertFalse(self.chat.turns[-2].meta.get("rebuild"))
        self.falso.modo_principal = "ok"
        resultado = self.enviar(self.falso, "", [], rebuild=True, resumen=True)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(self.falso.resumenes(), 1)
        self.assertEqual(self.chat.turns[-2].meta["resumen"], RESUMEN_IA.strip())
        self.assertEqual(api._RESUMENES_PENDIENTES, {})

    def test_fugas_en_el_resumen_bloquean_sin_force(self):
        self.dos_turnos()
        # El modelo "escribe" un nombre real (que el humano uso en su
        # mensaje): el escaneo lo ve en el rebuild.
        original = self.falso.respuesta

        def con_fuga():
            codigo, datos = original()
            if self.falso.es_resumen(self.falso.recibidas[-1]):
                datos["choices"][0]["message"]["content"] += "\nVer buscarMascotas."
            return codigo, datos
        self.falso.respuesta = con_fuga
        resultado = self.enviar(self.falso, "", [], rebuild=True, resumen=True)
        self.assertFalse(resultado.ok)
        self.assertEqual(resultado.error, api.MSG_FUGAS)
        self.assertTrue(resultado.report.errors)
        self.assertEqual(len(self.falso.recibidas), 3)
        # Con force se reusa el resumen ya pagado.
        resultado = send_turn_api(
            self.chat, "", [], None, config_para(self.falso), self.home,
            force=True, rebuild=True, store=self.store, resumen=True,
        )
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(self.falso.resumenes(), 1)

    def test_sin_historial_no_pide_resumen(self):
        # Un rebuild como primer envio no tiene nada que resumir.
        resultado = self.enviar(self.falso, "hola", [], rebuild=True, resumen=True)
        self.assertTrue(resultado.ok, resultado.error)
        self.assertEqual(self.falso.resumenes(), 0)
        self.assertNotIn("resumen", self.chat.turns[-2].meta)


class TestResumenServidor(BaseServidorApi):
    def test_reconstruir_con_y_sin_resumen(self):
        api._RESUMENES_PENDIENTES.clear()
        chat = self.post("/api/chats", {"title": "t", "goal": "mejorar buscarMascotas", "terms": []})
        ruta = "/api/chats/%s/" % chat["id"]
        self.assertTrue(self.post(ruta + "enviar", ENTRADA)["ok"])
        # Cliente viejo (sin el campo): igual que hoy, una sola llamada.
        self.assertTrue(self.post(ruta + "reconstruir", {"message": "", "fragments": []})["ok"])
        self.assertEqual(len(self.falso.recibidas), 2)
        rehecho = self.post(ruta + "reconstruir",
                            {"message": "", "fragments": [], "resumen": True})
        self.assertTrue(rehecho["ok"], rehecho)
        self.assertEqual(len(self.falso.recibidas), 4)
        self.assertIn(TITULO_RESUMEN, self.falso.recibidas[3]["bruto"])
        vista = self.get("/api/chats/" + chat["id"])
        self.assertIn("resumen_contexto", vista["turns"][4])
        self.assertNotIn("resumen_contexto", vista["turns"][2])
        self.assertIn("buscarMascotas", vista["turns"][4]["resumen_contexto"])


if __name__ == "__main__":
    unittest.main()
