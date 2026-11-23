"""Tests de los plugins de acceso a vistas (etapa 11, 04_I).

View Binding y findViewById, el registro de plugins y la clave
`view_access` (antes `acceso_vistas`) de config.json. Dominio ficticio: tienda de mascotas.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from unittest import mock

from ofuscador import lenguajes
from ofuscador.android import acceso_vistas
from ofuscador.android.acceso_vistas import view_binding as vb
from ofuscador.mapping import Mapping
from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.report import check_roundtrip
from ofuscador.restore import restore_code, restore_prose
from ofuscador.textproc import Options

ANDROID_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "android")
KOTLIN = lenguajes.por_id("kotlin")


def _leer(nombre):
    with open(os.path.join(ANDROID_DIR, nombre), encoding="utf-8") as archivo:
        return archivo.read()


def _ofuscar(bloques, prompt="", mapping=None):
    return obfuscate(InputDoc(prompt=prompt, blocks=bloques), Options(), mapping=mapping)


class _ConHome(unittest.TestCase):
    """OFUSCADOR_HOME temporal con un config.json opcional."""

    config = None

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        if self.config is not None:
            with open(os.path.join(self.home.name, "config.json"), "w", encoding="utf-8") as archivo:
                json.dump(self.config, archivo)
        self.patch = mock.patch.dict(os.environ, {"OFUSCADOR_HOME": self.home.name})
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.home.cleanup()


class Conversiones(unittest.TestCase):
    def test_campo_y_clase(self):
        self.assertEqual(vb.campo("tv_nombre_mascota"), "tvNombreMascota")
        self.assertEqual(vb.campo("tvNombre"), "tvNombre")
        self.assertEqual(vb.campo("btn2_pagar"), "btn2Pagar")
        self.assertEqual(vb.campo("NEW_tv_aviso"), "NEWTvAviso")
        self.assertEqual(vb.campo("res_id_3"), "resId3")
        self.assertEqual(vb.clase("activity_carrito"), "ActivityCarritoBinding")
        self.assertEqual(vb.clase("res_layout_2"), "ResLayout2Binding")

    def test_inversas(self):
        self.assertEqual(vb.id_de_campo("tvNombreMascota"), "tv_nombre_mascota")
        self.assertEqual(vb.id_de_campo("tvURL"), "tv_u_r_l")
        self.assertIsNone(vb.id_de_campo("TvNombre"))
        self.assertEqual(vb.layout_de_clase("ActivityCarritoBinding"), "activity_carrito")
        self.assertIsNone(vb.layout_de_clase("Binding"))


class Registro(_ConHome):
    def test_descubre_los_plugins(self):
        nombres = [plugin.nombre for plugin in acceso_vistas.registrados()]
        self.assertEqual(nombres, ["find_view_by_id", "view_binding"])
        self.assertEqual([p.nombre for p in acceso_vistas.activos()], nombres)
        self.assertEqual([p.nombre for p in acceso_vistas.activos(["view_binding", "otro"])],
                         ["view_binding"])


class ViewBinding(_ConHome):
    def test_activity_con_xml(self):
        res = _ofuscar([Block("CarritoActivity.kt", _leer("CarritoActivity.kt")),
                        Block("activity_carrito.xml", _leer("activity_carrito.xml"))])
        kotlin = res.doc.blocks[0].code
        self.assertIn("import com.pkg1.pkg3.ResLayout1Binding", kotlin)
        self.assertIn("ResLayout1Binding.inflate(layoutInflater)", kotlin)
        self.assertIn("setContentView(binding.root)", kotlin)
        self.assertIn("private lateinit var binding: ResLayout1Binding", kotlin)
        self.assertIn("binding.resId1.text = ", kotlin)
        self.assertEqual(res.doc.blocks[1].filename, "res_layout_1.xml")
        self.assertEqual(res.report.errors, [])
        restaurado = restore_code(kotlin, res.mapping, KOTLIN).text
        self.assertIn("binding.tvNombreMascota.text", restaurado)
        self.assertIn("ActivityCarritoBinding.inflate(layoutInflater)", restaurado)
        self.assertIsNone(check_roundtrip(_leer("CarritoActivity.kt"), kotlin, res.mapping, KOTLIN))

    def test_api_del_framework_se_deja(self):
        codigo = (
            "class PantallaX : AppCompatActivity() {\n"
            "    fun mostrarAviso(boton: Button) {\n"
            '        binding.tvAviso.text = intent.getStringExtra("nombre")\n'
            "        boton.setOnClickListener { binding.tvAviso.visibility = View.GONE }\n"
            "        Toast.makeText(this, R.string.aviso, Toast.LENGTH_SHORT).show()\n"
            "    }\n}"
        )
        res = _ofuscar([Block("PantallaX.kt", codigo)])
        salida = res.doc.blocks[0].code
        self.assertIn("intent.getStringExtra(", salida)
        self.assertRegex(salida, r"prop\d+\.setOnClickListener \{")
        self.assertIn("View.GONE", salida)
        self.assertIn("Toast.makeText(this,", salida)
        self.assertIn("Toast.LENGTH_SHORT).show()", salida)
        for propio in ("PantallaX", "mostrarAviso", "tvAviso", "boton"):
            self.assertNotIn(propio, salida)
        self.assertEqual(res.report.declared_but_kept, [])

    def test_formas_de_receptor(self):
        codigo = (
            "fun f() {\n    _binding!!.tvPrecio.text = a\n    itemBinding?.imgFoto = b\n"
            "    binding.tvPrecio.text = c\n    binding.root\n}"
        )
        res = _ofuscar([Block("A.kt", codigo)])
        salida = res.doc.blocks[0].code
        self.assertEqual(len(re.findall(r"\.resId1\.", salida)), 2)
        self.assertIn("?.resId2 = ", salida)
        self.assertIn(".root", salida)
        self.assertNotIn("resId3", salida)

    def test_with_binding_usa_ids_conocidos(self):
        xml = '<TextView android:id="@+id/tv_aviso_stock"/>'
        codigo = "fun f() { with(binding) { tvAvisoStock.visibility = 0 } }"
        res = _ofuscar([Block("A.kt", codigo), Block("item_aviso.xml", xml)])
        self.assertIn("{ resId1.visibility", res.doc.blocks[0].code)

    def test_nuevo_queda_igual(self):
        res = _ofuscar([Block("A.kt", "fun f() { binding.NEWTvAviso.text = R.string.NEW_aviso }")])
        self.assertIn(".NEWTvAviso.", res.doc.blocks[0].code)
        self.assertIn("R.string.NEW_aviso", res.doc.blocks[0].code)

    def test_prosa(self):
        mapa = Mapping()
        _ofuscar([Block("activity_carrito.xml", _leer("activity_carrito.xml"))], mapping=mapa)
        res = _ofuscar([], prompt="muestra tvAvisoStock en ActivityCarritoBinding", mapping=mapa)
        self.assertEqual(res.doc.prompt, "muestra resId2 en ResLayout1Binding")
        self.assertEqual(restore_prose(res.doc.prompt, mapa).text,
                         "muestra tvAvisoStock en ActivityCarritoBinding")


class FindViewById(_ConHome):
    def test_fragment(self):
        original = _leer("DetalleFragment.kt")
        res = _ofuscar([Block("DetalleFragment.kt", original)])
        codigo = res.doc.blocks[0].code
        self.assertRegex(codigo, r"prop\d+\.findViewById<TextView>\(R\.id\.res_id_1\)")
        self.assertRegex(codigo, r"prop\d+\.findViewById\(R\.id\.res_id_2\)")
        self.assertIn("inflate(R.layout.res_layout_1,", codigo)
        self.assertIn("android.R.id.content", codigo)
        self.assertEqual(res.report.errors, [])
        self.assertIsNone(check_roundtrip(original, codigo, res.mapping, KOTLIN))


class PluginDesactivado(_ConHome):
    config = {"acceso_vistas": ["find_view_by_id"]}

    def test_view_binding_no_se_aplica(self):
        original = _leer("CarritoActivity.kt")
        res = _ofuscar([Block("CarritoActivity.kt", original)])
        codigo = res.doc.blocks[0].code
        self.assertNotIn("resId", codigo)
        self.assertNotIn("ResLayout", codigo)
        self.assertRegex(codigo, r"import com\.pkg1\.pkg3\.Cls\d+")
        self.assertRegex(codigo, r"Cls\d+\.inflate\(layoutInflater\)")
        self.assertIn("R.string.res_string_1", codigo)
        self.assertIsNone(check_roundtrip(original, codigo, res.mapping, KOTLIN))

    def test_find_view_by_id_sigue_activo(self):
        res = _ofuscar([Block("DetalleFragment.kt", _leer("DetalleFragment.kt"))])
        self.assertIn(".findViewById<TextView>(", res.doc.blocks[0].code)


class SinPlugins(_ConHome):
    config = {"view_access": []}

    def test_ningun_plugin(self):
        res = _ofuscar([Block("DetalleFragment.kt", _leer("DetalleFragment.kt"))])
        # findViewById es de la allowlist base; los ids siguen siendo recursos.
        self.assertIn("findViewById<TextView>(R.id.res_id_1)", res.doc.blocks[0].code)
        self.assertNotIn("tv_nombre_mascota", res.doc.blocks[0].code)


if __name__ == "__main__":
    unittest.main()
