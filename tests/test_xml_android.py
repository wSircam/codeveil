"""Tests de XML de Android y R.<tipo>.<nombre> (etapa 11, 04_I).

Fixtures ficticios de una tienda de mascotas (tests/fixtures/android).
OFUSCADOR_HOME apunta a una carpeta temporal vacia: todos los plugins
de acceso a vistas activos.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from unittest import mock

from ofuscador import lenguajes
from ofuscador.api import preview_turn_api
from ofuscador.carpeta import Fragment
from ofuscador.chats import ChatStore, Turn
from ofuscador.mapping import Mapping
from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.report import check_roundtrip, network_findings
from ofuscador.respuesta import nuevos_en_respuestas, restaurar
from ofuscador.restore import restore_code, restore_filename
from ofuscador.textproc import Options

ANDROID_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "android")
XML = lenguajes.por_id("xml")
KOTLIN = lenguajes.por_id("kotlin")
# Nombres reales de los fixtures que nunca deben salir.
REALES = (
    "tv_nombre_mascota", "tv_aviso_stock", "tarjeta_mascota", "btn_pagar",
    "titulo_carrito", "morado_tienda", "fondo_boton", "colorBorde",
    "TarjetaMascota", "petland", "carrito", "CarritoActivity", "alPulsarPagar",
    "activity_carrito", "fragment_detalle", "tvNombreMascota", "tvAvisoStock",
    "ActivityCarritoBinding", "DetalleFragment", "Petland", "Quedan", "Foto",
    "Pagar", "mascotas", "margen_tarjeta",
)
_ENV = {}


def setUpModule():
    _ENV["dir"] = tempfile.TemporaryDirectory()
    _ENV["patch"] = mock.patch.dict(os.environ, {"OFUSCADOR_HOME": _ENV["dir"].name})
    _ENV["patch"].start()


def tearDownModule():
    _ENV["patch"].stop()
    _ENV["dir"].cleanup()


def _leer(nombre):
    with open(os.path.join(ANDROID_DIR, nombre), encoding="utf-8") as archivo:
        return archivo.read()


def _ofuscar(nombres, prompt="", mapping=None):
    bloques = [Block(nombre, _leer(nombre)) for nombre in nombres]
    return obfuscate(InputDoc(prompt=prompt, blocks=bloques), Options(), mapping=mapping)


def _todo(resultado):
    return "\n".join([resultado.doc.prompt] + [b.filename + "\n" + b.code for b in resultado.doc.blocks])


def _alias_id(codigo):
    return re.search(r'android:id="@\+id/(res_id_\d+)"', codigo).group(1)


class Layout(unittest.TestCase):
    def setUp(self):
        self.res = _ofuscar(["activity_carrito.xml"])
        self.xml = self.res.doc.blocks[0].code

    def test_sin_errores_ni_fugas(self):
        self.assertEqual(self.res.report.errors, [])
        salida = _todo(self.res)
        for real in REALES:
            self.assertIsNone(re.search(r"\b%s\b" % re.escape(real), salida), real)

    def test_se_deja_lo_tecnico(self):
        for texto in (
            "<androidx.constraintlayout.widget.ConstraintLayout", "<TextView", "<Button",
            'android:layout_width="match_parent"', 'android:padding="16dp"',
            'android:textSize="18sp"', 'android:visibility="gone"',
            'app:layout_constraintTop_toTopOf="parent"',
            'style="@style/Widget.MaterialComponents.Button.OutlinedButton"',
            'xmlns:android="http://schemas.android.com/apk/res/android"',
            'xmlns:tools="http://schemas.android.com/tools"',
            '<?xml version="1.0" encoding="utf-8"?>',
        ):
            self.assertIn(texto, self.xml)

    def test_se_ofusca_lo_del_proyecto(self):
        self.assertRegex(self.xml, r'android:id="@\+id/res_id_\d+"')
        self.assertRegex(self.xml, r'android:text="@string/res_string_\d+"')
        self.assertRegex(self.xml, r'android:text="STR_\d+"')
        self.assertRegex(self.xml, r'tools:context="\.pkg\d+\.Cls\d+"')
        self.assertRegex(self.xml, r"<com\.pkg\d+\.pkg\d+\.Cls\d+")
        self.assertRegex(self.xml, r'app:res_attr_\d+="@color/res_color_\d+"')
        self.assertRegex(self.xml, r'android:onClick="fn\d+"')
        self.assertNotIn("Pantalla del carrito", self.xml)
        self.assertRegex(self.xml, r"<!--@ia la Cls\d+ muestra")

    def test_nombre_de_archivo_y_restauracion(self):
        nombre = self.res.doc.blocks[0].filename
        self.assertRegex(nombre, r"^res_layout_\d+\.xml$")
        self.assertEqual(restore_filename(nombre, self.res.mapping), "activity_carrito.xml")

    def test_ida_y_vuelta(self):
        original = _leer("activity_carrito.xml")
        self.assertIsNone(check_roundtrip(original, self.xml, self.res.mapping, XML))
        self.assertIsNone(check_roundtrip(original, self.xml, self.res.mapping, "xml"))
        restaurado = restore_code(self.xml, self.res.mapping, XML)
        self.assertIn('android:id="@+id/tv_nombre_mascota"', restaurado.text)
        self.assertIn('android:text="Quedan pocas unidades"', restaurado.text)
        self.assertEqual(restaurado.unknown_aliases, [])


class Valores(unittest.TestCase):
    def test_strings_y_estilos(self):
        res = _ofuscar(["strings.xml", "CarritoActivity.kt"])
        xml, kotlin = res.doc.blocks[0].code, res.doc.blocks[1].code
        self.assertEqual(res.doc.blocks[0].filename, "strings.xml")
        self.assertRegex(xml, r'<style name="res_style_\d+" parent="Theme.MaterialComponents.DayNight.NoActionBar">')
        self.assertIn('<item name="colorPrimary">@color/', xml)
        self.assertIn('<item name="android:windowBackground">@drawable/', xml)
        alias = re.search(r'<string name="(res_string_\d+)">STR_\d+</string>', xml).group(1)
        self.assertIn("R.string.%s" % alias, kotlin)
        self.assertEqual(res.report.errors, [])
        original = _leer("strings.xml")
        self.assertIsNone(check_roundtrip(original, xml, res.mapping, XML))
        self.assertEqual(restore_code(xml, res.mapping, XML).text.strip(), original.strip())

    def test_estilo_con_puntos_y_r_style(self):
        mapping = Mapping()
        xml = '<resources><style name="Theme.Petland.Oscuro"/></resources>'
        kotlin = "fun f() { setTheme(R.style.Theme_Petland_Oscuro) }"
        res = obfuscate(InputDoc("", [Block("temas.xml", xml), Block("A.kt", kotlin)]), Options(), mapping)
        alias = re.search(r'name="(res_style_\d+)"', res.doc.blocks[0].code).group(1)
        self.assertIn("R.style.%s)" % alias, res.doc.blocks[1].code)
        self.assertIn("Theme.Petland.Oscuro", restore_code(res.doc.blocks[0].code, mapping, XML).text)
        self.assertIn("R.style.Theme_Petland_Oscuro", restore_code(res.doc.blocks[1].code, mapping).text)


class Coherencia(unittest.TestCase):
    def test_envio_mixto(self):
        res = _ofuscar(
            ["CarritoActivity.kt", "DetalleFragment.kt", "activity_carrito.xml", "strings.xml"],
            prompt="haz que tv_nombre_mascota y tvAvisoStock se muestren en ActivityCarritoBinding",
        )
        actividad, fragmento, xml = (b.code for b in res.doc.blocks[:3])
        self.assertEqual(res.report.errors, [])
        id_nombre = _alias_id(xml)
        numero = id_nombre.rsplit("_", 1)[1]
        self.assertIn("binding.resId%s.text" % numero, actividad)
        self.assertIn("R.id.%s)" % id_nombre, fragmento)
        layout = res.doc.blocks[2].filename[:-4]
        self.assertIn("ResLayout%sBinding" % layout.rsplit("_", 1)[1], actividad)
        self.assertIn("R.layout.res_layout_", fragmento)
        clase = re.search(r'tools:context="\.pkg\d+\.(Cls\d+)"', xml).group(1)
        self.assertIn("class %s :" % clase, actividad)
        metodo = re.search(r'android:onClick="(fn\d+)"', xml).group(1)
        self.assertIn("fun %s(" % metodo, actividad)
        self.assertIn(id_nombre, res.doc.prompt)
        self.assertIn("ResLayout%sBinding" % layout.rsplit("_", 1)[1], res.doc.prompt)
        for real in REALES:
            self.assertIsNone(re.search(r"\b%s\b" % re.escape(real), _todo(res)), real)
        nombres = ["CarritoActivity.kt", "DetalleFragment.kt", "activity_carrito.xml", "strings.xml"]
        for nombre, bloque in zip(nombres, res.doc.blocks):
            lenguaje = lenguajes.para_archivo(nombre)
            self.assertIsNone(check_roundtrip(_leer(nombre), bloque.code, res.mapping, lenguaje), nombre)

    def test_vista_previa_del_chat(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("carrito", "mostrar avisos", "api", [])
            fragmentos = [Fragment(n, _leer(n)) for n in ("activity_carrito.xml", "CarritoActivity.kt")]
            previa = preview_turn_api(chat, "haz que tv_aviso_stock se muestre", fragmentos)
        self.assertTrue(previa.ok, previa.error)
        self.assertIn("res_layout_1.xml", previa.texto)
        self.assertNotIn("tv_aviso_stock", previa.texto)
        self.assertIn("http://schemas.android.com/apk/res/android", previa.texto)

    def test_dos_envios_del_mismo_chat(self):
        primero = _ofuscar(["activity_carrito.xml"])
        mapa = Mapping.from_json(primero.mapping.to_json())
        segundo = _ofuscar(["DetalleFragment.kt", "CarritoActivity.kt"], mapping=mapa)
        id_nombre = _alias_id(primero.doc.blocks[0].code)
        self.assertIn("R.id.%s)" % id_nombre, segundo.doc.blocks[0].code)
        self.assertIn(".resId%s." % id_nombre.rsplit("_", 1)[1], segundo.doc.blocks[1].code)

    def test_kotlin_primero_y_xml_despues(self):
        mapa = Mapping()
        kotlin = obfuscate(InputDoc("", [Block("A.kt", "fun f() { binding.tvNombreMascota.text = x }")]),
                           Options(), mapa)
        self.assertIn("binding.resId1.", kotlin.doc.blocks[0].code)
        xml = obfuscate(InputDoc("", [Block("a.xml", '<TextView android:id="@+id/tv_nombre_mascota"/>')]),
                        Options(), mapa)
        self.assertIn("@+id/res_id_1", xml.doc.blocks[0].code)

    def test_r_del_framework_y_de_biblioteca(self):
        kotlin = (
            "fun f() {\n    a(android.R.id.home)\n"
            "    b(com.google.android.material.R.style.Widget_Material3_Button)\n"
            "    c(R.style.Theme_MaterialComponents_DayNight)\n    d(R.id.NEW_tv_aviso)\n}"
        )
        res = obfuscate(InputDoc("", [Block("A.kt", kotlin)]), Options())
        codigo = res.doc.blocks[0].code
        for texto in ("android.R.id.home", ".R.style.Widget_Material3_Button",
                      "R.style.Theme_MaterialComponents_DayNight", "R.id.NEW_tv_aviso"):
            self.assertIn(texto, codigo)
        self.assertEqual(res.report.errors, [])


class Respuesta(unittest.TestCase):
    def test_bloque_xml_y_nuevos(self):
        res = _ofuscar(["activity_carrito.xml", "CarritoActivity.kt"])
        id_nombre = _alias_id(res.doc.blocks[0].code)
        texto = (
            "Cambio en el layout:\n```xml\n<TextView android:id=\"@+id/NEW_tv_aviso\""
            " app:layout_constraintTop_toBottomOf=\"@id/%s\" android:text=\"STR_1\"/>\n```\n"
            "```kotlin\nbinding.NEWTvAviso.visibility = View.GONE\nval x = R.id.NEW_tv_aviso\n```"
        ) % id_nombre
        restaurado = restaurar(texto, res.mapping)
        xml, kotlin = (s["code"] for s in restaurado["segmentos"] if s["tipo"] == "codigo")
        self.assertIn('@+id/NEW_tv_aviso" app:layout_constraintTop_toBottomOf="@id/tv_nombre_mascota"', xml)
        self.assertIn('android:text="Quedan pocas unidades"', xml)
        self.assertIn("binding.NEWTvAviso.visibility", kotlin)
        self.assertIn("R.id.NEW_tv_aviso", kotlin)
        self.assertIn("NEW_tv_aviso", restaurado["new_names"])
        self.assertIn("NEWTvAviso", restaurado["new_names"])
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("carrito", "avisos", "api", [])
            chat.mapping = res.mapping
            chat.turns.append(Turn(n=1, role="respuesta", text=texto, at="2026-11-20T12:00:00"))
            self.assertIn("NEW_tv_aviso", nuevos_en_respuestas(chat))

    def test_alias_desconocidos(self):
        res = _ofuscar(["activity_carrito.xml"])
        kotlin = restore_code("x(R.id.res_id_99, binding.resId98)", res.mapping, KOTLIN)
        self.assertEqual(kotlin.unknown_aliases, ["res_id_99", "resId98"])
        xml = restore_code('<a b="@id/res_id_97"/>', res.mapping, XML)
        self.assertEqual(xml.unknown_aliases, ["res_id_97"])
        incompleto = restore_code("<a>\n    <!-- resto igual -->\n</a>", res.mapping, XML)
        self.assertEqual(incompleto.warnings,
                         ["codigo incompleto (linea 2): comentario de codigo omitido"])


class Fugas(unittest.TestCase):
    def test_urls_de_namespace_eximidas(self):
        self.assertEqual(network_findings('a="http://schemas.android.com/apk/res/android"'), [])
        self.assertEqual(network_findings('"http://schemas.android.com/apk/res-auto" y '
                                          '"http://schemas.android.com/tools"'), [])
        self.assertNotEqual(network_findings('"http://schemas.android.com/toolsx"'), [])
        self.assertNotEqual(network_findings('"http://schemas.android.com/apk/res/com.tienda"'), [])
        self.assertNotEqual(network_findings('"https://tienda.example.org/x"'), [])

    def test_url_propia_en_xml(self):
        xml = ('<a xmlns:p="http://schemas.android.com/apk/res/com.petland">\n'
               '<!--@ia ver https://petland.example.com -->\n</a>')
        res = obfuscate(InputDoc("", [Block("a.xml", xml)]), Options())
        self.assertNotIn("petland", res.doc.blocks[0].code.split("<!--")[0])
        self.assertIn("fuga: URL en la salida", res.report.errors)


class Mapa(unittest.TestCase):
    def test_json_sin_recursos_no_cambia(self):
        res = obfuscate(InputDoc("", [Block("A.kt", "class Libro { val titulo = 1 }")]), Options())
        self.assertNotIn("resources", json.loads(res.mapping.to_json()))

    def test_json_con_recursos(self):
        res = _ofuscar(["strings.xml"])
        datos = json.loads(res.mapping.to_json())
        self.assertIn("res_style_1", datos["res_forms"])
        copia = Mapping.from_json(res.mapping.to_json())
        self.assertEqual(copia.resource_alias("style", "Theme.Petland"), "res_style_1")
        self.assertEqual(copia.ensure_resource("string", "nuevo_texto"), "res_string_3")
        self.assertIn("res_string", res.report.counts)
        self.assertTrue(copia.is_alias("res_id_4"))
        self.assertFalse(copia.is_alias("res_foo_4"))


if __name__ == "__main__":
    unittest.main()
