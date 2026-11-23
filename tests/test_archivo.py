"""Chats archivados (10, seccion 3; 06, seccion 4): estados activo y
archivado, migracion de "abierto"/"cerrado", mantenimiento (archivar
y borrar con fechas simuladas), acciones del servidor y la pagina.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from ofuscador.chats import (
    ARCHIVED_MESSAGE,
    MARKER_NAME,
    TIME_FORMAT,
    Chat,
    ChatStore,
)
from ofuscador.server import ESTATICOS, INTERVALO_MANTENIMIENTO, WEB_DIR

from test_chats import build_chat
from test_server import ENTRADA, ServidorBase

AHORA = datetime(2026, 11, 21, 12, 0, 0, tzinfo=timezone.utc)


def hace(dias: float) -> str:
    return (AHORA - timedelta(days=dias)).strftime(TIME_FORMAT)


def leer_web(nombre: str) -> str:
    with open(os.path.join(str(WEB_DIR), nombre), "r", encoding="utf-8") as handle:
        return handle.read()


class TestMigracion(unittest.TestCase):
    def cargar(self, **campos):
        data = json.loads(build_chat().to_json())
        data.pop("archived_at", None)
        data.update(campos)
        return Chat.from_json(json.dumps(data))

    def test_abierto_pasa_a_activo(self):
        chat = self.cargar(status="abierto")
        self.assertEqual(chat.status, "activo")
        self.assertIsNone(chat.archived_at)

    def test_cerrado_pasa_a_archivado_con_fecha_de_updated(self):
        chat = self.cargar(status="cerrado", updated="2026-10-01T08:00:00")
        self.assertEqual(chat.status, "archivado")
        self.assertEqual(chat.archived_at, "2026-10-01T08:00:00")
        self.assertTrue(chat.archived)

    def test_archivado_conserva_su_fecha(self):
        chat = self.cargar(status="archivado", archived_at="2026-11-02T00:00:00")
        self.assertEqual(chat.archived_at, "2026-11-02T00:00:00")

    def test_sin_estado_o_desconocido_es_activo(self):
        self.assertEqual(self.cargar(status=None).status, "activo")
        self.assertEqual(self.cargar(status="raro").status, "activo")
        # Un activo nunca lleva fecha de archivado.
        self.assertIsNone(self.cargar(status="activo", archived_at="x").archived_at)

    def test_migrado_ida_y_vuelta_estable(self):
        chat = self.cargar(status="cerrado")
        otra = Chat.from_json(chat.to_json())
        self.assertEqual(json.loads(otra.to_json()), json.loads(chat.to_json()))

    def test_archivar_y_desarchivar(self):
        chat = build_chat()
        chat.archive("2026-11-20T00:00:00")
        self.assertEqual((chat.status, chat.archived_at), ("archivado", "2026-11-20T00:00:00"))
        chat.unarchive()
        self.assertEqual((chat.status, chat.archived_at), ("activo", None))


class BaseStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = os.path.join(self._tmp.name, "home")
        os.makedirs(self.home)
        self.store = ChatStore(self.home)

    def ruta(self, chat_id):
        return os.path.join(self.home, "chats", chat_id + ".json")

    def fechar(self, chat_id, **campos):
        """Reescribe campos del JSON en disco (simula el paso del tiempo)."""
        with open(self.ruta(chat_id), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data.update(campos)
        with open(self.ruta(chat_id), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def nuevo(self, **campos):
        chat = self.store.create("t", "g", "api", [])
        self.store.save(chat)
        if campos:
            self.fechar(chat.id, **campos)
        return chat.id


class TestMantenimiento(BaseStore):
    def test_activo_viejo_se_archiva_sin_mover_updated(self):
        viejo = self.nuevo(updated=hace(8))
        reciente = self.nuevo(updated=hace(6))
        resultado = self.store.maintain(7, 30, now=AHORA)
        self.assertEqual(resultado, {"archived": [viejo], "deleted": []})
        chat = self.store.load(viejo)
        self.assertEqual(chat.status, "archivado")
        self.assertEqual(chat.archived_at, AHORA.strftime(TIME_FORMAT))
        self.assertEqual(chat.updated, hace(8))
        self.assertEqual(self.store.load(reciente).status, "activo")

    def test_archivado_viejo_se_borra(self):
        viejo = self.nuevo(status="archivado", archived_at=hace(31), updated=hace(40))
        reciente = self.nuevo(status="archivado", archived_at=hace(29), updated=hace(40))
        resultado = self.store.maintain(7, 30, now=AHORA)
        self.assertEqual(resultado, {"archived": [], "deleted": [viejo]})
        self.assertFalse(os.path.exists(self.ruta(viejo)))
        self.assertEqual(self.store.load(reciente).status, "archivado")

    def test_cerrado_viejo_migra_y_cuenta_desde_updated(self):
        viejo = self.nuevo(status="cerrado", updated=hace(45))
        self.assertEqual(self.store.maintain(7, 30, now=AHORA)["deleted"], [viejo])

    def test_activo_muy_viejo_primero_se_archiva(self):
        chat_id = self.nuevo(updated=hace(400))
        self.store.maintain(7, 30, now=AHORA)
        self.assertEqual(self.store.load(chat_id).status, "archivado")

    def test_recien_desarchivado_no_se_rearchiva(self):
        chat_id = self.nuevo(status="archivado", archived_at=hace(20), updated=hace(40))
        chat = self.store.load(chat_id)
        chat.unarchive()
        self.store.save(chat)
        resultado = self.store.maintain(7, 30)
        self.assertEqual(resultado, {"archived": [], "deleted": []})
        self.assertEqual(self.store.load(chat_id).status, "activo")

    def test_dias_configurables(self):
        chat_id = self.nuevo(updated=hace(3))
        self.assertEqual(self.store.maintain(2, 30, now=AHORA)["archived"], [chat_id])
        self.fechar(chat_id, archived_at=hace(2))
        self.assertEqual(self.store.maintain(2, 1, now=AHORA)["deleted"], [chat_id])

    def test_borrado_respeta_el_marcador_de_la_carpeta(self):
        carpeta = os.path.join(self._tmp.name, "trabajo", "x")
        os.makedirs(carpeta)
        with open(os.path.join(carpeta, MARKER_NAME), "w", encoding="utf-8") as handle:
            handle.write("otro-id")
        chat_id = self.nuevo(status="archivado", archived_at=hace(31), workspace_path=carpeta)
        self.assertEqual(self.store.maintain(7, 30, now=AHORA)["deleted"], [chat_id])
        self.assertFalse(os.path.exists(self.ruta(chat_id)))
        self.assertTrue(os.path.isdir(carpeta))

    def test_tolera_chats_rotos_y_fechas_invalidas(self):
        os.makedirs(os.path.join(self.home, "chats"), exist_ok=True)
        with open(self.ruta("20260101-000000-abcd"), "w", encoding="utf-8") as handle:
            handle.write("{roto")
        chat_id = self.nuevo(updated="no es fecha")
        self.assertEqual(self.store.maintain(7, 30, now=AHORA), {"archived": [], "deleted": []})
        self.assertEqual(self.store.load(chat_id).status, "activo")

    def test_sin_carpeta_de_chats(self):
        self.assertEqual(self.store.maintain(7, 30), {"archived": [], "deleted": []})

    def test_lista_incluye_estado_y_fecha(self):
        chat_id = self.nuevo(status="cerrado", updated=hace(1))
        item = self.store.list()[0]
        self.assertEqual((item["id"], item["status"], item["archived_at"]),
                         (chat_id, "archivado", hace(1)))


class TestServidorArchivo(ServidorBase):
    def setUp(self):
        super().setUp()
        self.store = self.servidor.app.store

    def fechar(self, chat_id, **campos):
        ruta = os.path.join(self.home, "chats", chat_id + ".json")
        with open(ruta, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data.update(campos)
        with open(ruta, "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def accion(self, chat_id, accion, cuerpo=None, esperado=200):
        codigo, _, datos = self.post("/api/chats/%s/%s" % (chat_id, accion), cuerpo or {})
        self.assertEqual(codigo, esperado, datos)
        return json.loads(datos)

    def test_archivar_y_desarchivar(self):
        chat = self.crear_chat(mode="api")
        self.fechar(chat["id"], updated="2026-01-01T00:00:00")
        datos = self.accion(chat["id"], "archivar")
        self.assertEqual(datos["status"], "archivado")
        disco = self.leer_chat(chat["id"])
        self.assertEqual(disco["status"], "archivado")
        self.assertTrue(disco["archived_at"])
        # Archivar no cuenta como actividad.
        self.assertEqual(disco["updated"], "2026-01-01T00:00:00")
        datos = self.accion(chat["id"], "desarchivar")
        self.assertEqual((datos["status"], datos["archived_at"]), ("activo", None))
        disco = self.leer_chat(chat["id"])
        self.assertIsNone(disco["archived_at"])
        # Desarchivar si: el mantenimiento no lo vuelve a archivar.
        self.assertNotEqual(disco["updated"], "2026-01-01T00:00:00")
        self.servidor.app.mantener(forzar=True)
        self.assertEqual(self.leer_chat(chat["id"])["status"], "activo")

    def test_alias_cerrar_y_reabrir(self):
        chat = self.crear_chat(mode="api")
        self.assertEqual(self.accion(chat["id"], "cerrar")["status"], "archivado")
        self.assertEqual(self.leer_chat(chat["id"])["status"], "archivado")
        self.assertEqual(self.accion(chat["id"], "reabrir")["status"], "activo")
        self.assertEqual(self.leer_chat(chat["id"])["status"], "activo")

    def test_archivado_rechaza_escribir_con_mensaje_claro(self):
        for modo in ("api", "carpeta"):
            chat = self.crear_chat(mode=modo)
            self.accion(chat["id"], "archivar")
            for accion in ("enviar", "previsualizar", "reconstruir"):
                datos = self.accion(chat["id"], accion, ENTRADA, esperado=400)
                self.assertEqual(datos["error"], ARCHIVED_MESSAGE, (modo, accion))
            self.assertFalse(os.path.exists(self.carpeta_de(chat["id"])))
            self.assertEqual(self.leer_chat(chat["id"])["turns"], [])

    def test_editar_en_archivado(self):
        chat = self.crear_chat(mode="api")
        self.accion(chat["id"], "archivar")
        vista = self.accion(chat["id"], "editar", {"title": "nuevo", "goal": "otro"})
        self.assertEqual((vista["title"], vista["goal"], vista["status"]),
                         ("nuevo", "otro", "archivado"))
        self.assertTrue(vista["archived_at"])

    def test_lista_y_vista_con_estado(self):
        chat = self.crear_chat(mode="api")
        self.accion(chat["id"], "archivar")
        codigo, _, datos = self.get("/api/chats")
        self.assertEqual(codigo, 200)
        item = json.loads(datos)[0]
        self.assertEqual(item["status"], "archivado")
        self.assertTrue(item["archived_at"])
        codigo, _, datos = self.get("/api/chats/%s" % chat["id"])
        self.assertEqual(json.loads(datos)["status"], "archivado")

    def test_ver_un_chat_no_cuenta_como_actividad(self):
        chat = self.crear_chat(mode="api")
        self.fechar(chat["id"], updated="2026-01-01T00:00:00")
        codigo, _, _ = self.get("/api/chats/%s" % chat["id"])
        self.assertEqual(codigo, 200)
        self.assertEqual(self.leer_chat(chat["id"])["updated"], "2026-01-01T00:00:00")
        self.servidor.app.mantener(forzar=True)
        self.assertEqual(self.leer_chat(chat["id"])["status"], "archivado")

    def test_mantenimiento_al_listar_como_mucho_una_vez_por_hora(self):
        app = self.servidor.app
        reloj = [1000.0]
        app.reloj = lambda: reloj[0]
        app._ultimo_mantenimiento = None
        uno = self.crear_chat(mode="api")
        self.fechar(uno["id"], updated="2026-01-01T00:00:00")
        self.get("/api/chats")
        self.assertEqual(self.leer_chat(uno["id"])["status"], "archivado")
        dos = self.crear_chat(mode="api")
        self.fechar(dos["id"], updated="2026-01-01T00:00:00")
        reloj[0] += INTERVALO_MANTENIMIENTO - 1
        self.get("/api/chats")
        self.assertEqual(self.leer_chat(dos["id"])["status"], "activo")
        reloj[0] += 2
        self.get("/api/chats")
        self.assertEqual(self.leer_chat(dos["id"])["status"], "archivado")

    def test_mantenimiento_usa_los_dias_de_la_config(self):
        chat = self.crear_chat(mode="api")
        hace_tres = (datetime.now(timezone.utc) - timedelta(days=3)).strftime(TIME_FORMAT)
        self.fechar(chat["id"], updated=hace_tres)
        self.servidor.app.mantener(forzar=True)
        self.assertEqual(self.leer_chat(chat["id"])["status"], "activo")
        self.servidor.app.config = dict(self.servidor.app.config, chat_archive_after_days=2)
        self.servidor.app.mantener(forzar=True)
        self.assertEqual(self.leer_chat(chat["id"])["status"], "archivado")


class TestPaginaArchivo(unittest.TestCase):
    def test_estaticos_y_html(self):
        self.assertIn("archivados.js", ESTATICOS)
        html = leer_web("index.html")
        self.assertIn('src="/static/archivados.js"', html)
        self.assertLess(html.index("archivados.js"), html.index("app.js"))
        self.assertNotIn('id="btn-editar"', html)
        self.assertNotIn("Editar nombre y objetivo", html)
        self.assertNotIn('id="aj-dias"', html)
        for ident in ("seccion-archivados", "resumen-archivados", "lista-archivados",
                      "aviso-archivado", "btn-desarchivar", "aj-archivar", "aj-borrar",
                      "dialog-editar"):
            self.assertIn('id="%s"' % ident, html)
        self.assertIn("Chat archivado: solo lectura", html)
        # La seccion de archivados va al pie de la lista de chats del menu
        # lateral (no en el contexto del chat), cerrada.
        lista = html[html.index('id="vista-lista"'):html.index("</nav>")]
        self.assertGreater(lista.index("seccion-archivados"), lista.index('id="lista-chats"'))
        self.assertNotIn("lista-bloques", lista)
        self.assertNotRegex(html, r'<details id="seccion-archivados"[^>]*\bopen\b')
        self.assertRegex(html, r'id="aj-archivar"[^>]*min="1" max="3650"')
        self.assertRegex(html, r'id="aj-borrar"[^>]*min="1" max="3650"')

    def test_js_de_archivo(self):
        chats = leer_web("chats.js")
        for texto in ('"Editar"', '"Archivar"', '"Desarchivar"',
                      '"Borrar"', '"desarchivar"', '"archivar"'):
            self.assertIn(texto, chats)
        self.assertNotIn('"Renombrar"', chats)
        self.assertNotIn('"Editar objetivo"', chats)
        self.assertNotIn('"abierto"', chats)
        self.assertNotIn('"cerrado"', chats)
        self.assertNotIn('"abierto"', leer_web("preview.js"))
        archivados = leer_web("archivados.js")
        # localStorage siempre dentro de try/catch.
        for funcion in re.findall(r"function \w+\(\w*\) \{.*?\n\}", archivados, re.S):
            if "localStorage" in funcion:
                self.assertIn("try {", funcion)
                self.assertIn("catch (e)", funcion)
        self.assertIn("movimientoReducido()", archivados)
        ajustes = leer_web("ajustes.js")
        self.assertIn("archivar_dias", ajustes)
        self.assertIn("borrar_archivados_dias", ajustes)

    def test_animaciones_solo_sin_reduccion_de_movimiento(self):
        css = leer_web("style.css")
        inicio = css.index("@media (prefers-reduced-motion: no-preference)")
        for selector in (".item-saliendo {", ".item-movido {", ".contador-cambio {"):
            self.assertGreater(css.index(selector), inicio, selector)


if __name__ == "__main__":
    unittest.main()
