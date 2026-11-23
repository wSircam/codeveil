"""Respuesta del modo api en la pagina: avisos de restauracion, NEW_
pendientes y pedidos de la IA (chats api).

Dominio ficticio: una tienda de mascotas (ver test_api.py).
"""

from __future__ import annotations

import json
import unittest

from ofuscador.carpeta import Fragment
from ofuscador.respuesta import restaurar
from ofuscador.views import chat_view

from test_api import KEY, BaseApi


def respuesta_openai(texto):
    """Funcion de respuesta para ProveedorFalso con un texto fijo."""
    return lambda: (200, {"choices": [{"message": {"role": "assistant", "content": texto}}]})


CON_AVISOS = (
    "Revise Cls9 y tambien Cls1Impl en fn1.\n\n"
    "Archivo: Cls7.kt\n"
    "```kotlin\n"
    "fun fn1() {\n"
    "    ...\n"
    "}\n"
    "```\n"
    "```kotlin\n"
    "val x = Cls9()\n"
    "```\n"
    "Otra vez Cls9."
)


class TestAvisosRestauracion(BaseApi):
    """Item 1: los avisos de restore_prose / restore_code llegan a la vista."""

    def enviar_texto(self, texto):
        falso = self.proveedor()
        falso.respuesta = respuesta_openai(texto)
        resultado = self.enviar(falso)
        self.assertTrue(resultado.ok, resultado.error)
        return resultado

    def test_restaurar_junta_avisos(self):
        resultado = self.enviar_texto(CON_AVISOS)
        avisos = resultado.respuesta["avisos"]
        self.assertIn("alias desconocido: Cls9", avisos)
        self.assertIn("nombre compuesto: Cls1Impl (quizas MascotaRepositorioImpl)", avisos)
        self.assertIn("archivo desconocido: Cls7.kt", avisos)
        self.assertTrue(any(a.startswith("Cls7.kt: codigo incompleto (linea 2)") for a in avisos), avisos)
        self.assertIn("bloque de codigo: alias desconocido: Cls9", avisos)
        # Sin duplicados (Cls9 aparece dos veces en la prosa).
        self.assertEqual(len(avisos), len(set(avisos)))

    def test_avisos_en_chat_view(self):
        self.enviar_texto(CON_AVISOS)
        vista = chat_view(self.chat)
        self.assertEqual(vista["turns"][0].get("avisos"), None)
        avisos = vista["turns"][1]["avisos"]
        self.assertIn("alias desconocido: Cls9", avisos)
        self.assertNotIn(KEY, json.dumps(vista))

    def test_sin_avisos_lista_vacia(self):
        resultado = self.enviar_texto("Listo, `fn1` en Cls1 queda igual.")
        self.assertEqual(resultado.respuesta["avisos"], [])
        self.assertEqual(chat_view(self.chat)["turns"][1]["avisos"], [])

    def test_restaurar_sin_mapa_no_falla(self):
        from ofuscador.mapping import Mapping

        restaurada = restaurar("usa Cls3 y STR_9\n```\nval y = \"STR_9\"\n```", Mapping())
        self.assertIn("alias desconocido: Cls3", restaurada["avisos"])
        self.assertIn("bloque de codigo: alias desconocido: STR_9", restaurada["avisos"])


R1_NEW = (
    "Agrego NEW_validar y NEW_solo.\n\n"
    "Archivo: Cls1.kt\n```kotlin\nfun NEW_validar() = 1\n```\n"
)
R2_NEW = (
    "Usa NEW_validar otra vez; NEW_solo tambien y NEW_otro.\n"
    "```kotlin\nval NEW_otro = 2\n```\n"
    "Archivo: NEW_Ayuda.kt\n```kotlin\nobject NEW_Ayuda\n```"
)


class TestNewPendientes(BaseApi):
    """Item 3: solo archivos reales, o "mencionado en la respuesta N"."""

    def enviar_dos(self):
        falso = self.proveedor()
        falso.respuesta = respuesta_openai(R1_NEW)
        self.assertTrue(self.enviar(falso).ok)
        falso.respuesta = respuesta_openai(R2_NEW)
        self.assertTrue(self.enviar(falso, "sigue", []).ok)

    def test_archivos_y_menciones(self):
        self.enviar_dos()
        pendientes = chat_view(self.chat)["new_pending"]
        self.assertEqual(pendientes, {
            "NEW_validar": ["MascotaRepositorio.kt"],
            "NEW_solo": ["mencionado en las respuestas 1 y 2"],
            "NEW_otro": ["mencionado en la respuesta 2"],
            "NEW_Ayuda": ["NEW_Ayuda.kt"],
        })
        for lugares in pendientes.values():
            self.assertNotIn("respuesta", lugares)
            self.assertEqual(len(lugares), len(set(lugares)))

    def test_archivo_del_humano_y_resueltos(self):
        codigo = "class MascotaRepositorio {\n    fun NEW_validar() = 0\n}"
        falso = self.proveedor()
        falso.respuesta = respuesta_openai("Uso NEW_validar y NEW_solo.")
        self.assertTrue(self.enviar(falso, fragments=[Fragment("MascotaRepositorio.kt", codigo)]).ok)
        self.chat.resolved_new.append("NEW_solo")
        self.assertEqual(chat_view(self.chat)["new_pending"],
                         {"NEW_validar": ["MascotaRepositorio.kt"]})

    def test_mencion(self):
        from ofuscador.respuesta import mencion

        self.assertEqual(mencion([3]), "mencionado en la respuesta 3")
        self.assertEqual(mencion([1, 2, 4]), "mencionado en las respuestas 1, 2 y 4")


class TestPedidos(unittest.TestCase):
    """Item 4: extractor de preguntas de la ultima respuesta."""

    def test_extractor(self):
        from ofuscador.respuesta import pedidos

        texto = (
            "## Dudas?\n\n"
            "Listo el cambio. Puedes mandarme `buscar`?\n\n"
            "Un parrafo largo que sigue\nen otra linea y pregunta algo?\n\n"
            "- Usas Retrofit 2?\n"
            "- otra cosa\n"
            "  que continua aca?\n"
            "1. **Confirmas el nombre?**\n"
            "2. No es pregunta.\n"
            "Esto no?, termina en punto.\n\n"
            "- Usas Retrofit 2?"
        )
        segmentos = [
            {"tipo": "texto", "text": texto},
            {"tipo": "codigo", "lang": "kotlin", "nombre": "", "code": "val x = y?"},
            {"tipo": "texto", "text": "(lo ves bien?)"},
        ]
        self.assertEqual(pedidos(segmentos), [
            "Dudas?",
            "Listo el cambio. Puedes mandarme `buscar`?",
            "Un parrafo largo que sigue en otra linea y pregunta algo?",
            "Usas Retrofit 2?",
            "otra cosa que continua aca?",
            "Confirmas el nombre?",
            "(lo ves bien?)",
        ])
        self.assertEqual(pedidos([]), [])
        self.assertEqual(pedidos([{"tipo": "texto", "text": "Sin preguntas."}]), [])


class TestPedidosEnVista(BaseApi):
    def test_solo_ultima_respuesta(self):
        falso = self.proveedor()
        falso.respuesta = respuesta_openai("Me pasas Cls1?")
        self.assertTrue(self.enviar(falso).ok)
        self.assertEqual(chat_view(self.chat)["pending_requests"],
                         ["Me pasas MascotaRepositorio?"])
        falso.respuesta = respuesta_openai("Hecho.\n\n- Quieres tests de fn1?")
        self.assertTrue(self.enviar(falso, "sigue", []).ok)
        self.assertEqual(chat_view(self.chat)["pending_requests"],
                         ["Quieres tests de buscarMascotas?"])

    def test_sin_respuestas(self):
        self.assertEqual(chat_view(self.chat)["pending_requests"], [])


if __name__ == "__main__":
    unittest.main()
