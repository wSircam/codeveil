"""Ajustes desde la pagina: /api/ajustes, API key solo escritura y
"Probar conexion" (06, seccion 3).

Servidor de la herramienta en un hilo (ServidorBase de test_server) y
proveedor falso local (ProveedorFalso de test_api) para ok, 401 y
timeout. Se verifica que la key nunca vuelve a la pagina ni a la salida.
"""

from __future__ import annotations

import json
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from ofuscador.config import load_config
from ofuscador.server import ESTATICOS, WEB_DIR

from test_api import KEY, ProveedorFalso
from test_server import ServidorBase

PREVIO = {
    "workspace_root": "RUTA_PREVIA",
    "port": 9999,
    "view_access": ["view_binding"],
    "clave_propia": {"x": 1},
}

# Config.json antiguo (claves en espanol): se migra al guardar.
ANTIGUO = {
    "workspace_root": "RUTA_PREVIA",
    "puerto": 9999,
    "acceso_vistas": ["view_binding"],
    "ia_root": "RUTA_IA",
    "equipos": ["mmm"],
    "clave_propia": {"x": 1},
    "proveedores": [{
        "nombre": "viejo", "tipo": "openai", "baseURL": "http://127.0.0.1:1/v1",
        "modelos": [{"id": "m", "nombre": "M", "reasoning": False}],
    }],
    "modelo_por_defecto": {"proveedor": "viejo", "modelo": "m"},
    "api_timeout": 10,
    "dias": 9,
}


ANTIGUO_MIGRADAS = (
    "puerto", "acceso_vistas", "ia_root", "equipos", "proveedores",
    "modelo_por_defecto", "api_timeout", "dias",
)


def proveedor(nombre="falso", url="http://127.0.0.1:1/v1", tipo="openai", **extra):
    datos = {
        "nombre": nombre,
        "tipo": tipo,
        "baseURL": url,
        "modelos": [{"id": "modelo-uno", "nombre": "Modelo uno", "reasoning": False}],
    }
    datos.update(extra)
    return datos


def ajustes(*proveedores, **extra):
    datos = {
        "proveedores": list(proveedores),
        "modelo_por_defecto": None,
        "api_timeout": 60,
        "archivar_dias": 5,
        "borrar_archivados_dias": 40,
        "terminos": [],
        "usuario": [],
    }
    datos.update(extra)
    return datos


class BaseAjustes(ServidorBase):
    def setUp(self):
        super().setUp()
        self.texto_respuestas = ""

    def pedir(self, metodo, ruta, cuerpo=None, esperado=200):
        if metodo == "GET":
            codigo, _, datos = self.get(ruta)
        elif metodo == "DELETE":
            codigo, _, datos = self.peticion("DELETE", ruta, token=self.token)
        else:
            codigo, _, datos = self.post(ruta, cuerpo if cuerpo is not None else {})
        texto = datos.decode("utf-8")
        self.texto_respuestas += texto
        self.assertEqual(codigo, esperado, texto)
        return json.loads(texto)

    def config_disco(self):
        with open(os.path.join(self.home, "config.json"), "r", encoding="utf-8") as handle:
            return json.load(handle)

    def guardar(self, datos, esperado=200):
        return self.pedir("POST", "/api/ajustes", datos, esperado)

    def ruta_key(self, nombre="falso"):
        return os.path.join(self.home, "api_key_%s.txt" % nombre)


class TestSeguridadAjustes(BaseAjustes):
    def test_token_y_host(self):
        for metodo, ruta in (("GET", "/api/ajustes"), ("POST", "/api/ajustes"),
                             ("POST", "/api/ajustes/key"), ("POST", "/api/ajustes/probar"),
                             ("DELETE", "/api/ajustes/key/falso")):
            codigo, _, _ = self.peticion(metodo, ruta, token=None)
            self.assertEqual(codigo, 403, ruta)
            codigo, _, _ = self.peticion(metodo, ruta, token=self.token, host="evil.com")
            self.assertEqual(codigo, 403, ruta)

    def test_limite_de_cuerpo(self):
        bruto = b"{" + b" " * (6 * 1024 * 1024) + b"}"
        codigo, _, _ = self.post("/api/ajustes", bruto=bruto)
        self.assertEqual(codigo, 413)

    def test_estaticos_y_pagina(self):
        for nombre in ("ajustes.js", "ajustes_prov.js"):
            self.assertIn(nombre, ESTATICOS)
            codigo, _, _ = self.get("/static/" + nombre)
            self.assertEqual(codigo, 200)
        with open(os.path.join(str(WEB_DIR), "index.html"), encoding="utf-8") as handle:
            html = handle.read()
        self.assertIn('id="btn-ajustes"', html)
        self.assertIn('<dialog id="dialog-ajustes"', html)
        self.assertLess(html.index("ajustes.js"), html.index("app.js"))
        with open(os.path.join(str(WEB_DIR), "ajustes_prov.js"), encoding="utf-8") as handle:
            js = handle.read()
        # Campo de key: enmascarado con CSS (type text) para que el gestor de
        # contrasenas no lo detecte, con respaldo "password" si el navegador
        # no soporta -webkit-text-security; sin autocompletar ("new-password"
        # hacia que Chrome sugiriera contrasenas) y limpiado al guardar.
        self.assertIn('"-webkit-text-security", "disc"', js)
        self.assertIn('? "text" : "password"', js)
        self.assertIn('campo.autocomplete = "off"', js)
        self.assertNotIn('"new-password"', js)
        self.assertIn('"data-1p-ignore"', js)
        self.assertIn('campo.value = ""', js)
        with open(os.path.join(str(WEB_DIR), "style.css"), encoding="utf-8") as handle:
            self.assertIn(".aj-key-campo { -webkit-text-security: disc; }", handle.read())


class TestGuardarAjustes(BaseAjustes):
    def test_guardar_recarga_sin_reiniciar_y_conserva_lo_demas(self):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(PREVIO, handle)
        inicial = self.pedir("GET", "/api/config")
        self.assertEqual(inicial["proveedores"], [])
        datos = ajustes(
            proveedor(max_tokens=2000, timeout=30),
            modelo_por_defecto={"proveedor": "falso", "modelo": "modelo-uno"},
            terminos=["Acme", " Acme ", "Proyecto X"],
            usuario=["MiNombre"],
            workspace_root="C:/otra", puerto=1, ia_root="C:/", acceso_vistas=[],
        )
        respuesta = self.guardar(datos)
        self.assertTrue(respuesta["ok"])
        disco = self.config_disco()
        for clave, valor in PREVIO.items():
            self.assertEqual(disco[clave], valor, clave)
        self.assertNotIn("ai_root", disco)
        self.assertNotIn("ia_root", disco)
        self.assertEqual(disco["providers"][0]["max_tokens"], 2000)
        self.assertEqual(disco["providers"][0]["name"], "falso")
        self.assertEqual(disco["providers"][0]["models"][0]["name"], "Modelo uno")
        self.assertEqual(disco["default_model"], {"provider": "falso", "model": "modelo-uno"})
        self.assertEqual(disco["timeout"], 60)
        self.assertEqual(disco["chat_archive_after_days"], 5)
        self.assertEqual(disco["chat_delete_after_archived_days"], 40)
        self.assertEqual(self.servidor.app.config["chat_archive_after_days"], 5)
        self.assertEqual(self.servidor.app.config["chat_delete_after_archived_days"], 40)
        for vieja in ("proveedores", "modelo_por_defecto", "api_timeout", "dias",
                      "chat_expiration_days", "archivar_dias", "borrar_archivados_dias"):
            self.assertNotIn(vieja, disco)
        # Recarga en memoria: /api/config ya ofrece el modelo.
        config = self.pedir("GET", "/api/config")
        self.assertEqual(config["proveedores"][0]["nombre"], "falso")
        self.assertEqual(config["modelo_por_defecto"]["modelo"], "modelo-uno")
        self.assertEqual(config["terminos_txt"], ["Acme", "Proyecto X"])
        self.assertEqual(config["usuario_txt"], ["MiNombre"])
        # La pagina no mueve carpetas ni cambia el puerto.
        self.assertEqual(self.servidor.app.config["workspace_root"], self.workspace)
        self.assertEqual(self.servidor.app.config["port"], 8765)
        # Escritura atomica: sin temporales sueltos.
        self.assertEqual(
            sorted(os.listdir(self.home)),
            ["config.json", "terminos.txt", "usuario.txt"],
        )

    def test_guardar_migra_claves_antiguas_y_conserva_desconocidas(self):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(ANTIGUO, handle)
        self.guardar(ajustes(proveedor(), modelo_por_defecto={"proveedor": "falso", "modelo": "modelo-uno"}))
        disco = self.config_disco()
        for vieja in ANTIGUO_MIGRADAS:
            self.assertNotIn(vieja, disco)
        self.assertEqual(disco["port"], 9999)
        self.assertEqual(disco["view_access"], ["view_binding"])
        self.assertEqual(disco["ai_root"], "RUTA_IA")
        self.assertEqual(disco["teams"], ["mmm"])
        self.assertEqual(disco["clave_propia"], {"x": 1})
        self.assertEqual(disco["workspace_root"], "RUTA_PREVIA")
        self.assertEqual([p["name"] for p in disco["providers"]], ["falso"])
        self.assertEqual(disco["chat_archive_after_days"], 5)
        self.assertEqual(disco["timeout"], 60)

    def test_guardar_con_ambas_claves_gana_la_inglesa(self):
        mixto = {"puerto": 1, "port": 2, "dias": 7, "chat_expiration_days": 8}
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump(mixto, handle)
        self.guardar(ajustes(archivar_dias=4))
        disco = self.config_disco()
        self.assertEqual(disco["port"], 2)
        self.assertNotIn("puerto", disco)
        self.assertEqual(disco["chat_archive_after_days"], 4)
        self.assertNotIn("dias", disco)
        self.assertNotIn("chat_expiration_days", disco)

    def test_vista_y_compatibilidad_de_dias(self):
        # Un config.json viejo con chat_expiration_days se ve como dias
        # para archivar; borrar archivados usa su valor por defecto.
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as handle:
            json.dump({"chat_expiration_days": 12}, handle)
        self.servidor.app.config = load_config(Path(self.home))
        vista = self.pedir("GET", "/api/ajustes")
        self.assertEqual(vista["archivar_dias"], 12)
        self.assertEqual(vista["borrar_archivados_dias"], 30)
        self.assertNotIn("dias", vista)
        # La pagina vieja que manda "dias" sigue guardando (como archivar).
        datos = ajustes()
        del datos["archivar_dias"]
        datos["dias"] = 3
        self.guardar(datos)
        disco = self.config_disco()
        self.assertEqual(disco["chat_archive_after_days"], 3)
        self.assertEqual(disco["chat_delete_after_archived_days"], 40)

    def test_rangos_de_dias(self):
        self.guardar(ajustes(archivar_dias=3650, borrar_archivados_dias=1))
        disco = self.config_disco()
        self.assertEqual(disco["chat_archive_after_days"], 3650)
        self.assertEqual(disco["chat_delete_after_archived_days"], 1)
        for malo in (0, 3651, "tres", 2.5, True, -4):
            for campo in ("archivar_dias", "borrar_archivados_dias"):
                respuesta = self.guardar(ajustes(**{campo: malo}), esperado=400)
                self.assertIn("dias", respuesta["error"])
        # Vacio: valores por defecto.
        self.guardar(ajustes(archivar_dias="", borrar_archivados_dias=None))
        disco = self.config_disco()
        self.assertEqual(disco["chat_archive_after_days"], 7)
        self.assertEqual(disco["chat_delete_after_archived_days"], 30)

    def test_la_pagina_acepta_nombres_en_ingles(self):
        datos = {
            "providers": [{
                "name": "ing", "type": "openai", "baseURL": "http://127.0.0.1:1/v1",
                "models": [{"id": "m", "name": "M"}],
            }],
            "default_model": {"provider": "ing", "model": "m"},
            "timeout": 20, "chat_archive_after_days": 6,
            "chat_delete_after_archived_days": 60,
        }
        self.guardar(datos)
        disco = self.config_disco()
        self.assertEqual(disco["providers"][0]["models"][0], {"id": "m", "name": "M", "reasoning_display": "final", "reasoning_effort": "default"})
        self.assertEqual(disco["chat_archive_after_days"], 6)
        self.assertEqual(disco["chat_delete_after_archived_days"], 60)

    def test_lista_sin_cambios_conserva_comentarios(self):
        ruta = os.path.join(self.home, "terminos.txt")
        with open(ruta, "w", encoding="utf-8") as handle:
            handle.write("# mis terminos\nAcme\n")
        self.guardar(ajustes(terminos=["Acme"]))
        with open(ruta, encoding="utf-8") as handle:
            self.assertIn("# mis terminos", handle.read())

    def test_validacion(self):
        invalidos = [
            ajustes(proveedor(nombre="con espacio")),
            ajustes(proveedor(nombre="../x")),
            ajustes(proveedor(tipo="otro")),
            ajustes(proveedor(url="http://ejemplo.com/v1")),
            ajustes(proveedor(url="ftp://127.0.0.1/v1")),
            ajustes(proveedor(url="https://user:pw@ejemplo.com/v1")),
            ajustes(proveedor(tipo="anthropic", url="https://api.ejemplo.com/v1")),
            ajustes(proveedor(), proveedor(nombre="FALSO")),
            ajustes(proveedor(modelos=[])),
            ajustes(proveedor(modelos=[{"id": "a"}, {"id": "a"}])),
            ajustes(proveedor(max_tokens="abc")),
            ajustes(proveedor(timeout=0)),
            ajustes(proveedor(), modelo_por_defecto={"proveedor": "falso", "modelo": "otro"}),
            ajustes(archivar_dias=0),
            ajustes(archivar_dias="tres"),
            ajustes(borrar_archivados_dias=3651),
            ajustes(api_timeout=True),
            ajustes(terminos=["linea\tcon control"]),
            {"proveedores": "no es lista"},
        ]
        for datos in invalidos:
            respuesta = self.guardar(datos, esperado=400)
            self.assertIn("error", respuesta)
        self.assertFalse(os.path.exists(os.path.join(self.home, "config.json")))
        self.assertEqual(self.servidor.app.config["providers"], [])

    def test_config_mal_formado_no_se_pisa(self):
        ruta = os.path.join(self.home, "config.json")
        with open(ruta, "w", encoding="utf-8") as handle:
            handle.write("{roto")
        self.guardar(ajustes(), esperado=409)
        with open(ruta, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{roto")


class TestApiKey(BaseAjustes):
    def setUp(self):
        super().setUp()
        self.guardar(ajustes(proveedor()))

    def test_key_solo_escritura(self):
        self.pedir("POST", "/api/ajustes/key", {"proveedor": "otro", "key": KEY}, 400)
        respuesta = self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": "  " + KEY + "\n"})
        self.assertEqual(respuesta["key"]["estado"], "archivo")
        with open(self.ruta_key(), encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), KEY)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(self.ruta_key()).st_mode), 0o600)
        vista = self.pedir("GET", "/api/ajustes")
        self.assertEqual(vista["proveedores"][0]["key"]["estado"], "archivo")
        self.pedir("GET", "/api/config")
        codigo, _, html = self.get("/")
        self.assertEqual(codigo, 200)
        self.texto_respuestas += html.decode("utf-8")
        for fragmento in (KEY, KEY[-4:], KEY[:8]):
            self.assertNotIn(fragmento, self.texto_respuestas)
            self.assertNotIn(fragmento, self.salida)
        self.assertNotIn(KEY, json.dumps(self.config_disco()))

    def test_key_invalida_no_se_cita(self):
        for key in ("con espacio-secreta", "", "x" * 5000, "tilde-\u00f1"):
            respuesta = self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": key}, 400)
            self.assertNotIn("secreta", respuesta["error"])
        self.assertFalse(os.path.exists(self.ruta_key()))

    def test_key_se_limpia_al_copiar(self):
        # Saltos de linea internos, invisibles, BOM, NBSP y prefijo Bearer.
        for pegada in (
            KEY[:10] + "\r\n" + KEY[10:],
            "\ufeff" + KEY + "\u200b",
            "\u00a0" + KEY + "\u00a0",
            "Bearer " + KEY,
            "bearer\t" + KEY + "\n",
        ):
            self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": pegada})
            with open(self.ruta_key(), encoding="utf-8") as handle:
                self.assertEqual(handle.read().strip(), KEY)

    def test_key_invalida_dice_donde_sin_citarla(self):
        respuesta = self.pedir(
            "POST", "/api/ajustes/key", {"proveedor": "falso", "key": "abc secreta"}, 400
        )
        self.assertIn("posicion 4 de 11", respuesta["error"])
        self.assertNotIn("secreta", respuesta["error"])
        respuesta = self.pedir(
            "POST", "/api/ajustes/key", {"proveedor": "falso", "key": "abc\u00f1secreta"}, 400
        )
        self.assertIn("posicion 4 de 11", respuesta["error"])
        self.assertNotIn("secreta", respuesta["error"])
        self.assertFalse(os.path.exists(self.ruta_key()))

    def test_borrar_key(self):
        self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": KEY})
        respuesta = self.pedir("DELETE", "/api/ajustes/key/falso")
        self.assertEqual(respuesta["key"]["estado"], "sin_configurar")
        self.assertFalse(os.path.exists(self.ruta_key()))
        self.pedir("DELETE", "/api/ajustes/key/falso", esperado=404)
        self.pedir("DELETE", "/api/ajustes/key/..%2Fconfig", esperado=400)

    def test_variable_de_entorno(self):
        with mock.patch.dict(os.environ, {"OFUSCADOR_API_KEY_FALSO": KEY}):
            vista = self.pedir("GET", "/api/ajustes")
            info = vista["proveedores"][0]["key"]
            self.assertEqual(info, {"estado": "entorno", "variable": "OFUSCADOR_API_KEY_FALSO"})
            respuesta = self.pedir("DELETE", "/api/ajustes/key/falso", esperado=409)
            self.assertIn("variable de entorno", respuesta["error"])
        self.assertNotIn(KEY, self.texto_respuestas)

    def test_quitar_proveedor_no_borra_su_key(self):
        self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": KEY})
        respuesta = self.guardar(ajustes())
        self.assertEqual(respuesta["ajustes"]["keys_huerfanas"], ["falso"])
        self.assertTrue(os.path.exists(self.ruta_key()))
        self.pedir("DELETE", "/api/ajustes/key/falso")
        self.assertEqual(self.pedir("GET", "/api/ajustes")["keys_huerfanas"], [])


class TestProbarConexion(BaseAjustes):
    def preparar(self, modo="ok", espera=0.0, tipo="openai", timeout=None):
        falso = ProveedorFalso(tipo=tipo, modo=modo, espera=espera)
        self.addCleanup(falso.cerrar)
        extra = {"timeout": timeout} if timeout else {}
        self.guardar(ajustes(proveedor(url=falso.base_url(), tipo=tipo, **extra)))
        self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": KEY})
        return falso

    def probar(self):
        return self.pedir("POST", "/api/ajustes/probar", {"proveedor": "falso", "modelo": "modelo-uno"})

    def test_ok_peticion_minima(self):
        for tipo in ("openai", "anthropic"):
            falso = self.preparar(tipo=tipo)
            respuesta = self.probar()
            self.assertTrue(respuesta["ok"], respuesta)
            cuerpo = falso.recibidas[-1]["body"]
            self.assertEqual(cuerpo["max_tokens"], 16)
            self.assertEqual(cuerpo["messages"][-1], {"role": "user", "content": "ping"})
        self.assertNotIn(KEY, self.texto_respuestas)
        self.assertNotIn(KEY, self.salida)

    def test_401_generico(self):
        self.preparar(modo="401")
        respuesta = self.probar()
        self.assertFalse(respuesta["ok"])
        self.assertIn("HTTP 401", respuesta["error"])
        self.assertNotIn(KEY, self.texto_respuestas)
        # "Probar conexion" (solo manda un ping) si muestra el motivo corto
        # del proveedor para poder diagnosticar (modelo inexistente, key
        # invalida...), con la key borrada si el proveedor la repitiera.
        self.assertIn("el proveedor dice: clave invalida", respuesta["error"])

    def test_timeout(self):
        self.preparar(espera=1.5, timeout=1)
        respuesta = self.probar()
        self.assertFalse(respuesta["ok"])
        self.assertIn("tiempo de espera", respuesta["error"])

    def test_sin_key_y_sin_proveedor(self):
        falso = ProveedorFalso()
        self.addCleanup(falso.cerrar)
        self.guardar(ajustes(proveedor(url=falso.base_url())))
        respuesta = self.probar()
        self.assertFalse(respuesta["ok"])
        self.assertIn("falta la API key", respuesta["error"])
        self.assertEqual(falso.recibidas, [])
        respuesta = self.pedir("POST", "/api/ajustes/probar", {"proveedor": "nada"})
        self.assertFalse(respuesta["ok"])


class TestRazonamientoPorModelo(BaseAjustes):
    """Ajustes > Proveedores y modelos: "Razonamiento: mostrar" (no, final,
    vivo) y "Razonamiento: pedir" (defecto, bajo, medio, alto)."""

    def con_razonamiento(self, mostrar, pedir, **extra):
        datos = proveedor(**extra)
        datos["modelos"][0].update(razonamiento_mostrar=mostrar, razonamiento_pedir=pedir)
        return datos

    def test_guarda_en_ingles_y_la_pagina_lo_ve_en_espanol(self):
        respuesta = self.guardar(ajustes(self.con_razonamiento("vivo", "alto")))
        self.assertEqual(self.config_disco()["providers"][0]["models"][0], {
            "id": "modelo-uno", "name": "Modelo uno",
            "reasoning_display": "live", "reasoning_effort": "high"})
        for modelo in (respuesta["ajustes"]["proveedores"][0]["modelos"][0],
                       self.pedir("GET", "/api/config")["proveedores"][0]["modelos"][0]):
            self.assertEqual(modelo["razonamiento_mostrar"], "vivo")
            self.assertEqual(modelo["razonamiento_pedir"], "alto")
            self.assertNotIn("reasoning", modelo)

    def test_valor_invalido(self):
        for mostrar, pedir in (("siempre", "defecto"), ("final", "maximo")):
            respuesta = self.guardar(ajustes(self.con_razonamiento(mostrar, pedir)), esperado=400)
            self.assertIn("razonamiento", respuesta["error"])

    def test_reasoning_viejo_sigue_cargando(self):
        self.guardar(ajustes(proveedor()))
        modelo = self.config_disco()["providers"][0]["models"][0]
        self.assertEqual((modelo["reasoning_display"], modelo["reasoning_effort"]),
                         ("final", "default"))
        self.assertNotIn("reasoning", modelo)

    def test_probar_con_pedido_manda_el_campo_sin_max_tokens(self):
        falso = ProveedorFalso()
        self.addCleanup(falso.cerrar)
        self.guardar(ajustes(self.con_razonamiento("final", "medio", url=falso.base_url())))
        self.pedir("POST", "/api/ajustes/key", {"proveedor": "falso", "key": KEY})
        respuesta = self.pedir("POST", "/api/ajustes/probar",
                               {"proveedor": "falso", "modelo": "modelo-uno"})
        self.assertTrue(respuesta["ok"], respuesta)
        cuerpo = falso.recibidas[-1]["body"]
        self.assertEqual(cuerpo["reasoning_effort"], "medium")
        self.assertNotIn("max_tokens", cuerpo)


if __name__ == "__main__":
    unittest.main()
