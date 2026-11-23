"""Claves de config.json en ingles y compatibilidad con las antiguas
en espanol (config.normalize_config, un solo punto de normalizacion)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ofuscador import server
from ofuscador.chats import ChatStore
from ofuscador.config import LEGACY_KEYS, load_config, maintenance_days, normalize_config
from ofuscador.proveedor import resolver

NUEVO = {
    "providers": [{
        "name": "local", "type": "anthropic", "baseURL": "http://127.0.0.1:1",
        "models": [{"id": "m1", "name": "Uno", "reasoning_display": "final",
                    "reasoning_effort": "default"}],
        "timeout": 7, "max_tokens": 99,
    }],
    "default_model": {"provider": "local", "model": "m1"},
    "timeout": 33,
    "chat_archive_after_days": 4,
    "chat_delete_after_archived_days": 40,
    "view_access": ["view_binding"],
    "port": 9001,
    "ai_root": "ia",
    "teams": ["mmm"],
}

ANTIGUO = {
    "proveedores": [{
        "nombre": "local", "tipo": "anthropic", "baseURL": "http://127.0.0.1:1",
        "modelos": [{"id": "m1", "nombre": "Uno", "reasoning": True}],
        "timeout": 7, "max_tokens": 99,
    }],
    "modelo_por_defecto": {"proveedor": "local", "modelo": "m1"},
    "api_timeout": 33,
    "dias": 4,
    "chat_delete_after_archived_days": 40,
    "acceso_vistas": ["view_binding"],
    "puerto": 9001,
    "ia_root": "ia",
    "equipos": ["mmm"],
}


class _Home(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = self._tmp.name

    def escribir(self, datos):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(datos, handle)

    def cargar(self, datos):
        self.escribir(datos)
        return load_config(Path(self.home))


class TestNormalizar(unittest.TestCase):
    def test_antiguo_y_nuevo_dan_lo_mismo(self):
        self.assertEqual(normalize_config(ANTIGUO), NUEVO)
        self.assertEqual(normalize_config(NUEVO), NUEVO)

    def test_idempotente_y_no_muta_la_entrada(self):
        copia = json.loads(json.dumps(ANTIGUO))
        once = normalize_config(ANTIGUO)
        self.assertEqual(ANTIGUO, copia)
        self.assertEqual(normalize_config(once), once)

    def test_mezcla_gana_la_inglesa(self):
        raw = {
            "puerto": 1, "port": 2,
            "dias": 7, "chat_expiration_days": 8,
            "providers": [{"nombre": "viejo", "name": "nuevo", "tipo": "openai",
                           "models": [{"id": "a", "nombre": "A", "name": "B"}]}],
            "default_model": {"proveedor": "x", "provider": "y", "modelo": "z"},
        }
        out = normalize_config(raw)
        self.assertEqual(out["port"], 2)
        self.assertEqual(out["chat_archive_after_days"], 8)
        self.assertEqual(out["providers"][0]["name"], "nuevo")
        self.assertEqual(out["providers"][0]["type"], "openai")
        self.assertEqual(out["providers"][0]["models"][0]["name"], "B")
        self.assertEqual(out["default_model"], {"provider": "y", "model": "z"})
        for vieja in list(LEGACY_KEYS) + ["nombre", "tipo", "modelos"]:
            self.assertNotIn(vieja, out)

    def test_chat_expiration_days_es_dias_para_archivar(self):
        self.assertEqual(
            normalize_config({"chat_expiration_days": 5}),
            {"chat_archive_after_days": 5},
        )
        # Entre las dos antiguas gana chat_expiration_days; la nueva gana a ambas.
        self.assertEqual(
            normalize_config({"dias": 2, "chat_expiration_days": 5}),
            {"chat_archive_after_days": 5},
        )
        self.assertEqual(
            normalize_config({"dias": 2, "chat_expiration_days": 5,
                              "chat_archive_after_days": 9}),
            {"chat_archive_after_days": 9},
        )

    def test_maintenance_days(self):
        self.assertEqual(maintenance_days({}), (7, 30))
        self.assertEqual(
            maintenance_days({"chat_archive_after_days": 2,
                              "chat_delete_after_archived_days": "15"}),
            (2, 15),
        )
        for malo in (0, 3651, "x", None, True, -1):
            self.assertEqual(
                maintenance_days({"chat_archive_after_days": malo,
                                  "chat_delete_after_archived_days": malo}),
                (7, 30),
            )

    def test_conserva_claves_desconocidas_y_tolera_basura(self):
        out = normalize_config({"otra": 1, "proveedores": "no lista", "modelo_por_defecto": 3})
        self.assertEqual(out["otra"], 1)
        self.assertEqual(out["providers"], "no lista")
        self.assertEqual(normalize_config(None), {})
        self.assertEqual(normalize_config([1]), {})


class TestLoadConfig(_Home):
    def test_claves_inglesas(self):
        config = self.cargar(NUEVO)
        for clave, valor in NUEVO.items():
            self.assertEqual(config[clave], valor, clave)

    def test_claves_antiguas_siguen_funcionando(self):
        config = self.cargar(ANTIGUO)
        for clave, valor in NUEVO.items():
            self.assertEqual(config[clave], valor, clave)
        for vieja in LEGACY_KEYS:
            self.assertNotIn(vieja, config)

    def test_mezcla_gana_la_inglesa(self):
        config = self.cargar({"puerto": 1, "port": 2, "dias": 9})
        self.assertEqual(config["port"], 2)
        self.assertEqual(config["chat_archive_after_days"], 9)

    def test_defaults(self):
        config = self.cargar({})
        self.assertEqual(config["port"], 8765)
        self.assertEqual(config["chat_archive_after_days"], 7)
        self.assertEqual(config["chat_delete_after_archived_days"], 30)
        self.assertEqual(config["timeout"], 120)
        self.assertEqual(config["providers"], [])
        self.assertIsNone(config["view_access"])

    def test_resolver_con_claves_antiguas(self):
        destino = resolver(self.cargar(ANTIGUO))
        self.assertEqual((destino.nombre, destino.tipo, destino.modelo), ("local", "anthropic", "m1"))
        self.assertEqual((destino.timeout, destino.max_tokens), (7.0, 99))

    def test_resolver_timeout_global_ingles_y_antiguo(self):
        base = {"name": "p", "baseURL": "https://modelos.ejemplo.test/v1", "models": ["m"]}
        self.assertEqual(resolver(self.cargar({"providers": [base], "timeout": 44})).timeout, 44.0)
        viejo = {"nombre": "p", "baseURL": "https://modelos.ejemplo.test/v1", "modelos": ["m"]}
        self.assertEqual(resolver(self.cargar({"proveedores": [viejo], "api_timeout": 55})).timeout, 55.0)


class TestViewAccess(_Home):
    def nombres(self, datos):
        from ofuscador.android import acceso_vistas

        self.escribir(datos)
        with mock.patch.dict(os.environ, {"OFUSCADOR_HOME": self.home}):
            acceso_vistas._CONFIG["clave"] = None
            return [p.nombre for p in acceso_vistas.activos()]

    def test_view_access_y_acceso_vistas(self):
        self.assertEqual(self.nombres({"view_access": ["find_view_by_id"]}), ["find_view_by_id"])
        self.assertEqual(self.nombres({"acceso_vistas": ["find_view_by_id"]}), ["find_view_by_id"])
        self.assertEqual(self.nombres({"view_access": []}), [])
        # Mezcla: gana la inglesa.
        self.assertEqual(
            self.nombres({"acceso_vistas": [], "view_access": ["find_view_by_id"]}),
            ["find_view_by_id"],
        )


class TestArranque(_Home):
    """lanzar_servidor lee port y los dias de mantenimiento (o sus claves
    antiguas) y corre el mantenimiento al arrancar."""

    def lanzar(self, datos):
        trabajo = tempfile.TemporaryDirectory()
        self.addCleanup(trabajo.cleanup)
        self.escribir(dict(datos, workspace_root=os.path.join(trabajo.name, "trabajo")))
        casos = {}

        def crear(home, config, puerto):
            casos["puerto"] = puerto
            raise OSError("ocupado")

        def mantener(_store, archivar, borrar):
            casos["dias"] = (archivar, borrar)
            return {"archived": [], "deleted": []}

        with mock.patch.dict(os.environ, {"OFUSCADOR_HOME": self.home}), \
                mock.patch.object(server, "crear_servidor", crear), \
                mock.patch.object(ChatStore, "maintain", mantener), \
                contextlib.redirect_stdout(io.StringIO()) as salida:
            codigo = server.lanzar_servidor()
        self.assertEqual(codigo, 1, salida.getvalue())
        return casos

    def test_claves_inglesas(self):
        casos = self.lanzar({"port": 9123, "chat_archive_after_days": 11,
                             "chat_delete_after_archived_days": 22})
        self.assertEqual(casos, {"puerto": 9123, "dias": (11, 22)})

    def test_claves_antiguas(self):
        casos = self.lanzar({"puerto": 9124, "dias": 12})
        self.assertEqual(casos, {"puerto": 9124, "dias": (12, 30)})
        casos = self.lanzar({"port": 9125, "chat_expiration_days": 13})
        self.assertEqual(casos, {"puerto": 9125, "dias": (13, 30)})

    def test_defaults(self):
        self.assertEqual(self.lanzar({}), {"puerto": 8765, "dias": (7, 30)})


class TestRazonamientoConfig(unittest.TestCase):
    def test_migra_reasoning_y_valores_de_la_pagina(self):
        from ofuscador.config import model_for_page, model_reasoning

        viejo = normalize_config({"providers": [{"name": "p", "models": [
            {"id": "a", "reasoning": True}, {"id": "b", "reasoning": False},
            {"id": "c", "razonamiento_mostrar": "vivo", "razonamiento_pedir": "bajo"},
            {"id": "d", "reasoning_display": "hidden", "reasoning_effort": "high", "reasoning": True},
        ]}]})
        modelos = viejo["providers"][0]["models"]
        self.assertEqual(modelos[0], {"id": "a", "reasoning_display": "final",
                                      "reasoning_effort": "default"})
        self.assertEqual(modelos[1]["reasoning_display"], "final")
        self.assertEqual(modelos[2], {"id": "c", "reasoning_display": "live",
                                      "reasoning_effort": "low"})
        self.assertEqual(modelos[3], {"id": "d", "reasoning_display": "hidden",
                                      "reasoning_effort": "high"})
        self.assertEqual(normalize_config(viejo), viejo)
        self.assertEqual(model_reasoning({"id": "x"}), ("final", "default"))
        self.assertEqual(model_reasoning({"reasoning_display": "raro", "reasoning_effort": 3}),
                         ("final", "default"))
        self.assertEqual(model_for_page("solo-id"), {
            "id": "solo-id", "nombre": "solo-id",
            "razonamiento_mostrar": "final", "razonamiento_pedir": "defecto"})


if __name__ == "__main__":
    unittest.main()
