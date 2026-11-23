"""Ajustes sin "Guardar" global: tarjetas colapsadas con resumen y
Guardar/Cancelar en linea, autoguardado de campos sueltos y cola de
guardado (06, seccion 4).

Estructura (index.html, ajustes_*.js y style.css, estaticos) y funciones
puras de ajustes.js y ajustes_prov.js ejecutadas con node (se saltan sin
node). Los cuerpos que arma la pagina se pasan por ajustes.validar del
servidor para comprobar que los acepta.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from ofuscador import ajustes
from ofuscador.server import WEB_DIR

NODE = shutil.which("node")
ARCHIVOS_AJUSTES = ("ajustes.js", "ajustes_prov.js", "ajustes_nav.js")
AUTOGUARDADO = {
    "aj-defecto": "red", "aj-timeout": "red", "aj-archivar": "chats",
    "aj-borrar": "chats", "aj-terminos": "privacidad", "aj-usuario": "privacidad",
}


def leer_web(nombre: str) -> str:
    with open(os.path.join(str(WEB_DIR), nombre), "r", encoding="utf-8") as handle:
        return handle.read()


def cuerpo_funcion(js: str, nombre: str) -> str:
    """Texto de una funcion de nivel superior (hasta la llave de cierre)."""
    inicio = re.search(r"^(async )?function %s\(" % nombre, js, re.M).start()
    fin = re.search(r"^\}", js[inicio:], re.M).end()
    return js[inicio:inicio + fin]


class Elementos(HTMLParser):
    """(tag, atributos, seccion) de cada etiqueta dentro de dialog-ajustes."""

    def __init__(self):
        super().__init__()
        self.dentro = False
        self.seccion = None
        self.items = []

    def handle_starttag(self, tag, attrs):
        datos = dict(attrs)
        if tag == "dialog":
            self.dentro = datos.get("id") == "dialog-ajustes"
        if not self.dentro:
            return
        if datos.get("role") == "tabpanel":
            self.seccion = datos["id"][len("aj-panel-"):]
        self.items.append((tag, datos, self.seccion))

    def handle_endtag(self, tag):
        if tag == "dialog":
            self.dentro = False


class TestEstructura(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        analizador = Elementos()
        analizador.feed(leer_web("index.html"))
        cls.por_id = {d["id"]: (t, d, s) for t, d, s in analizador.items if "id" in d}
        cls.html = leer_web("index.html")

    def test_sin_guardar_global_ni_indicador_de_cambios(self):
        for id_ in ("btn-aj-guardar", "aj-sin-guardar", "btn-aj-cancelar"):
            self.assertNotIn(id_, self.por_id)
        self.assertNotIn("Guardar ajustes", self.html)
        for nombre in ARCHIVOS_AJUSTES:
            js = leer_web(nombre)
            self.assertNotIn("btn-aj-guardar", js, nombre)
            self.assertNotIn("aj-sin-guardar", js, nombre)
        # El pie queda con un solo "Cerrar".
        tag, datos, _ = self.por_id["btn-aj-cerrar-pie"]
        self.assertEqual((tag, datos.get("type")), ("button", "button"))
        self.assertIn(">Cerrar</button>", self.html)

    def test_cada_campo_suelto_tiene_su_indicador(self):
        for id_, seccion in AUTOGUARDADO.items():
            _, campo, en = self.por_id[id_]
            self.assertEqual(en, seccion, id_)
            _, indicador, en_ind = self.por_id[id_ + "-estado"]
            self.assertEqual(en_ind, seccion, id_)
            self.assertEqual(indicador.get("role"), "status")
            self.assertIn("aj-indicador", indicador.get("class", ""))
            self.assertIn(id_ + "-estado", campo.get("aria-describedby", "").split())
        js = leer_web("ajustes.js")
        for id_ in AUTOGUARDADO:
            self.assertIn('id: "%s"' % id_, js)

    def test_tarjetas_con_resumen_y_guardar_cancelar_en_linea(self):
        js = leer_web("ajustes_prov.js")
        resumen = cuerpo_funcion(js, "tarjetaProveedor")
        for texto in ("resumenProveedor", '"Editar"', '"Quitar"'):
            self.assertIn(texto, resumen)
        botones = cuerpo_funcion(js, "botonesEdicion")
        self.assertIn('"Guardar"', botones)
        self.assertIn('"Cancelar"', botones)
        # Agregar o editar un modelo abre la fila SOLO con Guardar/Cancelar:
        # nada de "Quitar" en la fila nueva.
        fila = cuerpo_funcion(js, "abrirFilaModelo")
        self.assertIn("botonesEdicion", fila)
        self.assertNotIn("Quitar", fila)
        self.assertNotIn("Quitar", cuerpo_funcion(js, "camposModelo"))
        # Quitar pide confirmacion en linea (sin window.confirm).
        self.assertIn("pedirConfirmacion", cuerpo_funcion(js, "confirmarQuitarProveedor"))
        self.assertIn("pedirConfirmacion", cuerpo_funcion(js, "confirmarQuitarModelo"))

    def test_guardados_pasan_por_la_cola(self):
        js = leer_web("ajustes.js") + leer_web("ajustes_prov.js")
        # Un solo POST /api/ajustes, dentro de la cola.
        self.assertEqual(js.count('"/api/ajustes",'), 1)
        self.assertIn('api("POST", "/api/ajustes", plan.cuerpo)',
                      cuerpo_funcion(leer_web("ajustes.js"), "ejecutarGuardado"))
        self.assertIn("refrescarArranque", cuerpo_funcion(leer_web("ajustes.js"), "ejecutarGuardado"))

    def test_sin_inner_html_ni_confirm(self):
        for nombre in ARCHIVOS_AJUSTES:
            js = leer_web(nombre)
            for prohibido in ("innerHTML", "window.confirm", "confirm("):
                self.assertNotIn(prohibido, js, nombre)

    def test_animaciones_solo_con_movimiento(self):
        css = leer_web("style.css")
        corte = css.index("@media (prefers-reduced-motion: no-preference)")
        for selector in (".aj-proveedor.aj-entra", ".aj-modelo.aj-entra", ".aj-confirmar.aj-entra"):
            self.assertNotIn(selector, css[:corte])
            self.assertIn(selector, css[corte:])
        self.assertNotIn("transition", self.bloque(css[:corte], ".aj-indicador {"))
        self.assertIn("transition", self.bloque(css[corte:], ".aj-indicador {"))

    @staticmethod
    def bloque(css, selector):
        inicio = css.index(selector)
        return css[inicio:css.index("}", inicio)]

    def test_funciones_de_menos_de_60_lineas(self):
        for nombre in ARCHIVOS_AJUSTES:
            lineas = leer_web(nombre).splitlines()
            inicio = None
            for i, linea in enumerate(lineas):
                if re.match(r"^(async )?function \w+", linea):
                    inicio = i
                elif linea == "}" and inicio is not None:
                    self.assertLess(i - inicio + 1, 60, "%s:%d" % (nombre, inicio + 1))
                    inicio = None


CONFIRMADO = {
    "proveedores": [
        {"nombre": "acme", "tipo": "openai", "baseURL": "https://api.acme.example/v1",
         "modelos": [
             {"id": "acme_dgx/GLM-5.3-Flash", "nombre": "GLM-5.3-Flash",
              "razonamiento_mostrar": "vivo", "razonamiento_pedir": "alto"},
             {"id": "gpt-x", "nombre": "gpt-x", "razonamiento_mostrar": "final",
              "razonamiento_pedir": "defecto"},
         ],
         "max_tokens": None, "timeout": 60, "key": {"estado": "archivo", "variable": "X"}},
        {"nombre": "local", "tipo": "anthropic", "baseURL": "http://127.0.0.1:9000",
         "modelos": [{"id": "uno", "nombre": "uno"}],
         "max_tokens": 2000, "timeout": None, "key": {"estado": "sin_configurar", "variable": "Y"}},
    ],
    "modelo_por_defecto": {"proveedor": "acme", "modelo": "gpt-x"},
    "api_timeout": 120, "archivar_dias": 7, "borrar_archivados_dias": 30,
    "terminos": ["Acme"], "usuario": [], "keys_huerfanas": [],
}

SCRIPT_NODE = r"""
const fs = require("fs");
const vm = require("vm");
const ctx = {};
vm.createContext(ctx);
for (const ruta of process.argv.slice(2)) {
  vm.runInContext(fs.readFileSync(ruta, "utf8"), ctx);
}
ctx.C = JSON.parse(process.argv[1]);
const r = vm.runInContext(`(function () {
  var copia = JSON.stringify(C);
  var nuevo = {nombre: "otro", tipo: "openai", baseURL: "https://x.test/v1", max_tokens: "",
    timeout: "", modelos: [{id: "m1", nombre: "", razonamiento_mostrar: "no", razonamiento_pedir: "bajo"}]};
  var datosacme = {nombre: "acme2", tipo: "openai", baseURL: "https://api.acme.example/v1",
    max_tokens: "100", timeout: "60"};
  var cambios = {
    base: cuerpoDesdeConfirmado(C),
    nuevo: aplicarCambioAjustes(C, {tipo: "proveedor", original: null, datos: nuevo}),
    renombrar: aplicarCambioAjustes(C, {tipo: "proveedor", original: "acme", datos: datosacme}),
    quitarProv: aplicarCambioAjustes(C, {tipo: "quitar-proveedor", nombre: "acme"}),
    quitarOtro: aplicarCambioAjustes(C, {tipo: "quitar-proveedor", nombre: "local"}),
    quitarModelo: aplicarCambioAjustes(C, {tipo: "quitar-modelo", proveedor: "acme", id: "gpt-x"}),
    quitarUnico: aplicarCambioAjustes(C, {tipo: "quitar-modelo", proveedor: "local", id: "uno"}),
    editarModelo: aplicarCambioAjustes(C, {tipo: "modelo", proveedor: "acme", original: "gpt-x",
      modelo: {id: "gpt-y", nombre: "", razonamiento_mostrar: "vivo", razonamiento_pedir: "medio"}}),
    agregarModelo: aplicarCambioAjustes(C, {tipo: "modelo", proveedor: "local", original: null,
      modelo: {id: "dos", nombre: "Dos"}}),
    campo: aplicarCambioAjustes(C, {tipo: "campo", campo: "api_timeout", valor: 30}),
    fantasma: aplicarCambioAjustes(C, {tipo: "quitar-proveedor", nombre: "nadie"}),
    desconocido: aplicarCambioAjustes(C, {tipo: "otro"})
  };
  var num = {tipo: "numero", min: 1, max: 3650, entero: true};
  var real = {tipo: "numero", min: 1, max: 3600, entero: false};
  return JSON.stringify({
    intacto: JSON.stringify(C) === copia,
    cambios: cambios,
    resumenes: C.proveedores.map(resumenProveedor)
      .concat([resumenProveedor({nombre: "n", tipo: "openai", baseURL: "", modelos: [{}]})]),
    modelos: C.proveedores[0].modelos.map(resumenModelo),
    hosts: ["https://API.x.com:8443/v1", "http://127.0.0.1:9000", "http://[::1]:80/v1", "sin esquema", ""]
      .map(hostDeUrl),
    valores: [
      leerValorCampo(num, "15"), leerValorCampo(num, ""), leerValorCampo(num, "0"),
      leerValorCampo(num, "4000"), leerValorCampo(num, "2.5"), leerValorCampo(num, "abc"),
      leerValorCampo(real, "2.5"), leerValorCampo({tipo: "lineas"}, " a \\n\\n b \\n"),
      leerValorCampo({tipo: "defecto"}, ""), leerValorCampo({tipo: "defecto"}, "p\\u0000m/1")
    ],
    confirmados: [
      valorConfirmadoCampo(C, {clave: "api_timeout", tipo: "numero"}),
      valorConfirmadoCampo(C, {clave: "terminos", tipo: "lineas"}),
      valorConfirmadoCampo(C, {clave: "modelo_por_defecto", tipo: "defecto"}),
      valorConfirmadoCampo({}, {clave: "archivar_dias", tipo: "numero"})
    ],
    validaProv: [
      validarProveedorLocal(nuevo, ["acme"], true),
      validarProveedorLocal(Object.assign({}, nuevo, {nombre: "mal nombre"}), [], true),
      validarProveedorLocal(Object.assign({}, nuevo, {nombre: "acme"}), ["acme"], true),
      validarProveedorLocal(Object.assign({}, nuevo, {baseURL: ""}), [], true),
      validarProveedorLocal(Object.assign({}, nuevo, {modelos: [{id: ""}]}), [], true),
      validarProveedorLocal(Object.assign({}, nuevo, {modelos: []}), [], false)
    ],
    validaModelo: [
      validarModeloLocal({id: "a"}, ["b"]), validarModeloLocal({id: ""}, []),
      validarModeloLocal({id: "b"}, ["b"])
    ],
    campos: [
      "proveedor x: nombre invalido (letras, digitos, - o _)",
      "proveedor prototipo: nombre invalido (letras, digitos, - o _)",
      "proveedor x: tipo invalido (openai o anthropic)",
      "proveedor x, baseURL: no puede quedar vacio",
      "proveedor x: baseURL del proveedor debe usar https (http solo para 127.0.0.1)",
      "proveedor x: id de modelo repetido",
      "proveedor x, id del modelo: no puede quedar vacio",
      "proveedor x, nombre visible: texto invalido o demasiado largo",
      "proveedor x, max_tokens: fuera de rango (1 a 1e+06)",
      "proveedor x, timeout: debe ser un numero",
      "proveedores: nombre repetido",
      "algo raro"
    ].map(campoDeErrorProveedor),
    placeholders: ["archivo", "entorno", "sin_configurar", undefined].map(placeholderKey)
  });
})()`, ctx);
process.stdout.write(r);
"""


@unittest.skipUnless(NODE, "node no esta instalado")
class TestFuncionesPuras(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rutas = [os.path.join(str(WEB_DIR), n) for n in ("core.js",) + ARCHIVOS_AJUSTES]
        salida = subprocess.run(
            [NODE, "-e", SCRIPT_NODE, json.dumps(CONFIRMADO)] + rutas,
            capture_output=True, text=True, timeout=30, check=True,
        )
        cls.r = json.loads(salida.stdout)
        cls.c = cls.r["cambios"]

    def test_no_modifica_el_estado_confirmado(self):
        self.assertTrue(self.r["intacto"])

    def test_resumen_de_proveedor(self):
        self.assertEqual(self.r["resumenes"], [
            ["acme", "openai", "api.acme.example", "2 modelos", "key configurada"],
            ["local", "anthropic", "127.0.0.1", "1 modelo", "sin key"],
            ["n", "openai", "", "1 modelo", "sin key"],
        ])

    def test_resumen_de_modelo(self):
        self.assertEqual(self.r["modelos"], [
            ["GLM-5.3-Flash", "acme_dgx/GLM-5.3-Flash", "razonamiento en vivo",
             "pide razonamiento alto"],
            ["gpt-x"],
        ])

    def test_key_guardada_se_indica_con_asteriscos_fijos(self):
        archivo, entorno, sin_key, nada = self.r["placeholders"]
        self.assertTrue(archivo.startswith("********"))
        self.assertTrue(entorno.startswith("********"))
        self.assertEqual(sin_key, "")
        self.assertEqual(nada, "")

    def test_host_de_url(self):
        self.assertEqual(self.r["hosts"],
                         ["api.x.com", "127.0.0.1", "[::1]", "sin esquema", ""])

    def test_cuerpo_base_sin_keys_y_aceptado_por_el_servidor(self):
        base = self.c["base"]
        self.assertNotIn("key", json.dumps(base["proveedores"]))
        self.assertNotIn("keys_huerfanas", base)
        self.assertEqual(base["proveedores"][0]["max_tokens"], "")
        limpio = ajustes.validar(base)
        self.assertEqual(limpio["default_model"], {"provider": "acme", "model": "gpt-x"})
        self.assertEqual(limpio["timeout"], 120)
        self.assertEqual(limpio["terminos"], ["Acme"])

    def test_cada_cambio_parte_del_confirmado_y_lo_acepta_el_servidor(self):
        for nombre in ("nuevo", "renombrar", "quitarProv", "quitarOtro", "quitarModelo",
                       "editarModelo", "agregarModelo", "campo"):
            self.assertIn("cuerpo", self.c[nombre], nombre)
            ajustes.validar(self.c[nombre]["cuerpo"])
        nuevo = self.c["nuevo"]["cuerpo"]["proveedores"]
        self.assertEqual([p["nombre"] for p in nuevo], ["acme", "local", "otro"])
        self.assertEqual(self.c["campo"]["cuerpo"]["api_timeout"], 30)
        self.assertEqual(self.c["campo"]["cuerpo"]["proveedores"], self.c["base"]["proveedores"])
        agregado = self.c["agregarModelo"]["cuerpo"]["proveedores"][1]["modelos"]
        self.assertEqual([m["id"] for m in agregado], ["uno", "dos"])

    def test_renombrar_conserva_modelos_y_sigue_al_defecto(self):
        cuerpo = self.c["renombrar"]["cuerpo"]
        self.assertEqual(cuerpo["proveedores"][0]["nombre"], "acme2")
        self.assertEqual(len(cuerpo["proveedores"][0]["modelos"]), 2)
        self.assertEqual(cuerpo["proveedores"][0]["max_tokens"], "100")
        self.assertEqual(cuerpo["modelo_por_defecto"], {"proveedor": "acme2", "modelo": "gpt-x"})
        self.assertEqual(self.c["renombrar"]["aviso"], "")
        editado = self.c["editarModelo"]["cuerpo"]
        self.assertEqual(editado["modelo_por_defecto"], {"proveedor": "acme", "modelo": "gpt-y"})
        self.assertEqual(editado["proveedores"][0]["modelos"][1],
                         {"id": "gpt-y", "nombre": "gpt-y", "razonamiento_mostrar": "vivo",
                          "razonamiento_pedir": "medio"})
        # Un modelo sin los campos viaja con los valores por defecto.
        agregado = self.c["agregarModelo"]["cuerpo"]["proveedores"][1]["modelos"][1]
        self.assertEqual(agregado, {"id": "dos", "nombre": "Dos", "razonamiento_mostrar": "final",
                                    "razonamiento_pedir": "defecto"})
        limpio = ajustes.validar(editado)
        self.assertEqual(limpio["providers"][0]["models"][1],
                         {"id": "gpt-y", "name": "gpt-y", "reasoning_display": "live",
                          "reasoning_effort": "medium"})

    def test_quitar_lo_que_era_el_defecto_lo_deja_vacio_con_aviso(self):
        for nombre in ("quitarProv", "quitarModelo"):
            self.assertIsNone(self.c[nombre]["cuerpo"]["modelo_por_defecto"], nombre)
            self.assertIn("modelo por defecto (acme / gpt-x)", self.c[nombre]["aviso"])
        self.assertEqual(self.c["quitarOtro"]["aviso"], "")
        self.assertIsNotNone(self.c["quitarOtro"]["cuerpo"]["modelo_por_defecto"])

    def test_quitar_el_unico_modelo_da_un_mensaje_claro(self):
        self.assertNotIn("cuerpo", self.c["quitarUnico"])
        self.assertIn("al menos uno", self.c["quitarUnico"]["error"])
        self.assertIn("error", self.c["fantasma"])
        self.assertIn("error", self.c["desconocido"])

    def test_valores_de_campos_sueltos(self):
        v = self.r["valores"]
        self.assertEqual(v[0], {"valor": 15})
        for i in (1, 2, 3, 4, 5):
            self.assertIn("error", v[i], i)
        self.assertIn("entero", v[4]["error"])
        self.assertIn("1 a 3650", v[3]["error"])
        self.assertEqual(v[6], {"valor": 2.5})
        self.assertEqual(v[7], {"valor": ["a", "b"]})
        self.assertEqual(v[8], {"valor": None})
        self.assertEqual(v[9], {"valor": {"proveedor": "p", "modelo": "m/1"}})
        self.assertEqual(self.r["confirmados"], [
            120, ["Acme"], {"proveedor": "acme", "modelo": "gpt-x"}, None])

    def test_validacion_local(self):
        p = self.r["validaProv"]
        self.assertIsNone(p[0])
        self.assertEqual([x["campo"] for x in p[1:5]],
                         ["aj-nombre", "aj-nombre", "aj-url", "aj-modelo-id"])
        self.assertIsNone(p[5])  # uno guardado no exige primer modelo
        m = self.r["validaModelo"]
        self.assertIsNone(m[0])
        self.assertEqual(m[1]["campo"], "aj-modelo-id")
        self.assertIn("ya esta", m[2]["mensaje"])

    def test_error_del_servidor_enfoca_su_campo(self):
        self.assertEqual(self.r["campos"], [
            "aj-nombre", "aj-nombre", "aj-tipo", "aj-url", "aj-url", "aj-modelo-id",
            "aj-modelo-id", "aj-modelo-nombre", "aj-max-tokens", "aj-timeout-prov",
            "aj-nombre", None,
        ])


if __name__ == "__main__":
    unittest.main()
