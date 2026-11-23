"""Tests del lexer de XML de Android (etapa 11, 04_I).

Fixtures ficticios: tienda de mascotas (tests/fixtures/android).
"""

from __future__ import annotations

import os
import random
import unittest

from ofuscador import lenguajes
from ofuscador.lenguajes.xml_lexer import TOKEN_CDATA, TOKEN_DECL, TOKEN_TEXT, tokenize

ANDROID_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "android")
PIEZAS = (
    "<", ">", "/", "/>", "</", "=", '"', "'", "<!--", "-->", "<![CDATA[", "]]>",
    "<?xml", "?>", "<!DOCTYPE", "[", "]", ":", ".", "-", "_", " ", "\n", "\t",
    "TextView", "android:text", "app:x", "@+id/tv_a", "?attr/y", "&amp;", "Hola",
    "16dp", "#FF0000", "\u00f1", "\x00", "\r\n", "STR_1", "res_id_1", "NEW_x",
)


def _tipos(texto):
    return [(token.type, token.text) for token in tokenize(texto)]


class SinPerdida(unittest.TestCase):
    def test_fixtures(self):
        for nombre in sorted(os.listdir(ANDROID_DIR)):
            if not nombre.endswith(".xml"):
                continue
            with open(os.path.join(ANDROID_DIR, nombre), encoding="utf-8") as archivo:
                texto = archivo.read()
            self.assertEqual("".join(t.text for t in tokenize(texto)), texto, nombre)

    def test_200_entradas_aleatorias(self):
        rng = random.Random(20261120)
        for _ in range(200):
            texto = "".join(rng.choice(PIEZAS) for _ in range(rng.randint(0, 60)))
            tokens = tokenize(texto)
            self.assertEqual("".join(t.text for t in tokens), texto)
            self.assertTrue(all(t.text for t in tokens))

    def test_sin_cierre_llega_al_final(self):
        for texto in ('<a b="sin cierre', "<!-- sin cierre", "<![CDATA[ x", "<?xml v", "<!DOCTYPE [ x"):
            tokens = tokenize(texto)
            self.assertEqual("".join(t.text for t in tokens), texto)
        self.assertEqual(tokenize("<!-- x")[0].type, "COMMENT")
        self.assertEqual(tokenize("<![CDATA[ x")[0].type, TOKEN_CDATA)


class Tipos(unittest.TestCase):
    def test_etiqueta_con_atributos(self):
        self.assertEqual(
            _tipos('<TextView android:text="Hola" app:x=\'1\'/>'),
            [
                ("PUNCT", "<"), ("IDENT", "TextView"), ("WS", " "),
                ("IDENT", "android:text"), ("PUNCT", "="), ("STRING", '"Hola"'),
                ("WS", " "), ("IDENT", "app:x"), ("PUNCT", "="), ("STRING", "'1'"),
                ("PUNCT", "/"), ("PUNCT", ">"),
            ],
        )

    def test_clase_con_paquete_es_un_ident(self):
        tokens = tokenize("<com.petland.ui.TarjetaMascota/>")
        self.assertEqual(tokens[1].text, "com.petland.ui.TarjetaMascota")
        self.assertEqual(tokens[1].type, "IDENT")

    def test_texto_comentario_cdata_y_declaracion(self):
        tipos = _tipos('<?xml version="1.0"?>\n<!-- nota -->\n<a>  Tom &amp; Jerry <![CDATA[x<y]]></a>')
        self.assertIn((TOKEN_DECL, '<?xml version="1.0"?>'), tipos)
        self.assertIn(("COMMENT", "<!-- nota -->"), tipos)
        self.assertIn((TOKEN_TEXT, "Tom &amp; Jerry"), tipos)
        self.assertIn((TOKEN_CDATA, "<![CDATA[x<y]]>"), tipos)
        self.assertIn(("WS", "  "), tipos)

    def test_doctype_con_subconjunto(self):
        primero = tokenize('<!DOCTYPE a [ <!ENTITY x "y>z"> ]><a/>')[0]
        self.assertEqual(primero.type, TOKEN_DECL)
        self.assertEqual(primero.text, '<!DOCTYPE a [ <!ENTITY x "y>z"> ]>')

    def test_menor_suelto_es_puntuacion(self):
        self.assertEqual(
            _tipos("a < b"),
            [(TOKEN_TEXT, "a"), ("WS", " "), ("PUNCT", "<"), ("WS", " "), (TOKEN_TEXT, "b")],
        )


class Registro(unittest.TestCase):
    def test_extension_y_etiqueta(self):
        self.assertEqual(lenguajes.por_nombre_archivo("activity_carrito.xml").id, "xml")
        self.assertEqual(lenguajes.por_nombre_archivo("AndroidManifest.XML").id, "xml")
        self.assertEqual(lenguajes.por_etiqueta("xml").id, "xml")
        self.assertIn({"id": "xml", "extensiones": [".xml"]}, lenguajes.para_config())


if __name__ == "__main__":
    unittest.main()
