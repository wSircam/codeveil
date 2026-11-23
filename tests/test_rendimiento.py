"""Tests de las optimizaciones de rendimiento (restore, report, carpeta).

Cada optimizacion debe dar exactamente el mismo resultado que la version
simple. Aqui se fijan los casos borde (alias prefijo de otro, NEW_,
vacios, backticks, no ASCII, mapa que cambia) y se compara contra copias
literales de los algoritmos originales sobre entradas aleatorias con
semilla fija. Dominio ficticio: una tienda de mascotas.
"""

from __future__ import annotations

import os
import random
import re
import types
import time
import unittest

from ofuscador import report as report_mod
from ofuscador.mapping import Mapping
from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.report import check_roundtrip, original_names, scan_leaks
from ofuscador.restore import (
    _alias_tables,
    _by_lower,
    _embedded_alias,
    restore_code,
    restore_prose,
)
from ofuscador.textproc import Options, Report


def embedded_original(name: str, by_lower: dict):
    """Copia literal del algoritmo anterior de _embedded_alias."""
    for lowered in sorted(by_lower, key=lambda item: (-len(item), item)):
        for match in re.finditer(re.escape(lowered), name, re.IGNORECASE):
            start, end = match.start(), match.end()
            if end < len(name) and name[end].isdigit():
                continue
            if start == 0 and end == len(name):
                continue
            alias, original = by_lower[lowered]
            return alias, original, start, end
    return None


def mapa_alias(*nombres_fn, **otros) -> Mapping:
    """Mapa con funciones fn1.. en el orden dado y extras opcionales."""
    mapping = Mapping()
    for nombre in nombres_fn:
        mapping.ensure_symbol(nombre, "fn")
    for nombre in otros.get("clases", ()):
        mapping.ensure_symbol(nombre, "Cls")
    for termino in otros.get("terminos", ()):
        mapping.ensure_term(termino)
    return mapping


def tabla_minusculas(mapping: Mapping) -> dict:
    symbols, terms, _ = _alias_tables(mapping)
    return _by_lower(symbols, terms)


class TestAliasPrefijoDeOtro(unittest.TestCase):
    """fn1 vs fn10 vs fn1x: el alias mas largo gana y no muerde digitos."""

    def setUp(self):
        nombres = ["f%d" % n + "ueraDe" for n in range(1, 12)]
        self.mapping = mapa_alias(*nombres)  # fn1 .. fn11

    def sugerencia(self, texto):
        resultado = restore_code("val %s = 1" % texto, self.mapping)
        return [(s["token"], s["suggestion"]) for s in resultado.suspicious]

    def test_alias_exacto_se_restaura(self):
        self.assertEqual(restore_code("fn1", self.mapping).text, "f1ueraDe")
        self.assertEqual(restore_code("fn10", self.mapping).text, "f10ueraDe")

    def test_no_muerde_dentro_de_un_numero_mas_largo(self):
        self.assertEqual(self.sugerencia("fn100"), [])
        self.assertEqual(self.sugerencia("xfn100"), [])

    def test_sufijo_no_digito(self):
        self.assertEqual(self.sugerencia("fn1x"), [("fn1x", "f1ueraDex")])
        self.assertEqual(self.sugerencia("fn10x"), [("fn10x", "f10ueraDex")])

    def test_prefijo_y_mayusculas(self):
        self.assertEqual(self.sugerencia("miFn10"), [("miFn10", "mif10ueraDe")])
        self.assertEqual(self.sugerencia("FN1X"), [("FN1X", "f1ueraDeX")])

    def test_gana_el_mas_largo_aunque_este_despues(self):
        sugerido = self.sugerencia("fn1_fn10x")
        self.assertEqual(sugerido, [("fn1_fn10x", "fn1_f10ueraDex")])

    def test_prosa_igual_que_codigo(self):
        resultado = restore_prose("revisa fn1x y fn100 y fn10", self.mapping)
        tokens = [(s["token"], s["suggestion"]) for s in resultado.suspicious]
        self.assertEqual(tokens, [("fn1x", "f1ueraDex")])
        self.assertEqual(resultado.text, "revisa fn1x y fn100 y f10ueraDe")


class TestNewEmbebido(unittest.TestCase):
    """NEW_ al inicio es nombre nuevo; NEW_ en medio no lo es."""

    def setUp(self):
        self.mapping = mapa_alias("alfa", "beta")

    def test_new_con_alias_dentro_no_es_sospechoso(self):
        resultado = restore_code("val NEW_fn1 = NEW_fn1x", self.mapping)
        self.assertEqual(resultado.new_names, {"NEW_fn1": 1, "NEW_fn1x": 1})
        self.assertEqual(resultado.suspicious, [])
        self.assertEqual(resultado.text, "val NEW_fn1 = NEW_fn1x")

    def test_new_en_medio_si_es_sospechoso(self):
        resultado = restore_code("val xNEW_fn1 = 1", self.mapping)
        self.assertEqual(resultado.new_names, {})
        self.assertEqual(
            [(s["token"], s["suggestion"]) for s in resultado.suspicious],
            [("xNEW_fn1", "xNEW_alfa")],
        )

    def test_new_en_prosa(self):
        resultado = restore_prose("NEW_fn2 y mi_NEW_fn2", self.mapping)
        self.assertEqual(resultado.new_names, {"NEW_fn2": 1})
        self.assertEqual(len(resultado.suspicious), 1)


class TestVaciosYMapaVacio(unittest.TestCase):
    """Texto vacio, mapa vacio y mapa sin alias de simbolo."""

    def test_texto_vacio(self):
        for funcion in (restore_code, restore_prose):
            resultado = funcion("", mapa_alias("alfa"))
            self.assertEqual(resultado.text, "")
            self.assertEqual(resultado.suspicious, [])

    def test_mapa_vacio_no_sugiere_nada(self):
        resultado = restore_code("val fn1x = Cls2Impl(STR_1, fn1)", Mapping())
        self.assertEqual(resultado.suspicious, [])
        self.assertEqual(resultado.unknown_aliases, ["STR_1", "fn1"])
        self.assertEqual(resultado.text, "val fn1x = Cls2Impl(STR_1, fn1)")

    def test_mapa_vacio_prosa(self):
        resultado = restore_prose("hola fn1x y Cls1", Mapping())
        self.assertEqual(resultado.suspicious, [])
        self.assertEqual(resultado.unknown_aliases, ["Cls1"])

    def test_check_roundtrip_con_mapa_vacio(self):
        self.assertIsNone(check_roundtrip("val a = 1", "val a = 1", Mapping()))
        self.assertIsNone(check_roundtrip("", "", Mapping()))


class TestBackticks(unittest.TestCase):
    """Nombres con backticks: se restauran, se citan y se buscan igual."""

    def setUp(self):
        self.mapping = mapa_alias("nombre con espacio", "otro nombre")

    def test_alias_restaurado_con_backticks(self):
        resultado = restore_code("fun fn1() = fn2", self.mapping)
        self.assertEqual(resultado.text, "fun `nombre con espacio`() = `otro nombre`")

    def test_alias_con_backticks_en_el_texto(self):
        resultado = restore_code("val `fn1` = `fn2x`", self.mapping)
        self.assertEqual(resultado.text, "val `nombre con espacio` = `fn2x`")
        self.assertEqual(
            [(s["token"], s["suggestion"]) for s in resultado.suspicious],
            [("fn2x", "otro nombrex")],
        )

    def test_backticks_vacios_y_sin_cerrar(self):
        resultado = restore_code("val `` = `fn1", self.mapping)
        self.assertEqual(resultado.suspicious, [])

    def test_roundtrip_con_nombres_con_espacio(self):
        doc = InputDoc(
            prompt="",
            blocks=[Block("Demo.kt", "fun `buscar mascota`() = `buscar mascota`")],
        )
        resultado = obfuscate(doc, Options())
        falla = check_roundtrip(
            doc.blocks[0].code, resultado.doc.blocks[0].code, resultado.mapping
        )
        self.assertIsNone(falla)


class TestMapaCambia(unittest.TestCase):
    """El indice se arma por contenido: un mapa que cambia se nota."""

    def test_alias_nuevo_se_ve_en_la_siguiente_llamada(self):
        mapping = mapa_alias("alfa")
        antes = restore_code("val fn2x = 1", mapping)
        self.assertEqual(antes.suspicious, [])
        mapping.ensure_symbol("beta", "fn")
        despues = restore_code("val fn2x = 1", mapping)
        self.assertEqual(despues.suspicious[0]["suggestion"], "betax")

    def test_dos_mapas_no_comparten_resultados(self):
        uno = mapa_alias("alfa")
        otro = mapa_alias("beta")
        self.assertEqual(restore_code("fn1x", uno).suspicious[0]["suggestion"], "alfax")
        self.assertEqual(restore_code("fn1x", otro).suspicious[0]["suggestion"], "betax")

    def test_termino_embebido(self):
        mapping = mapa_alias("alfa", terminos=["tienda"])
        resultado = restore_code("val miTERM_1 = 1", mapping)
        self.assertEqual(resultado.suspicious[0]["suggestion"], "mitienda")


class TestNoAscii(unittest.TestCase):
    """Nombres no ASCII usan el camino lento y dan lo mismo que antes."""

    def test_identificador_unicode(self):
        mapping = mapa_alias("alfa")
        for nombre in ("fn1\u00f1", "\u00f1fn1", "fn1\u212a", "FN1\u00df"):
            esperado = embedded_original(nombre, tabla_minusculas(mapping))
            self.assertEqual(_embedded_alias(nombre, tabla_minusculas(mapping)), esperado)

    def test_alias_no_ascii_en_el_mapa(self):
        mapping = Mapping()
        mapping.symbols = {"alfa": {"alias": "fn\u00f11", "kind": "fn"}}
        tabla = tabla_minusculas(mapping)
        for nombre in ("xfn\u00f11y", "FN\u00d11z", "fn1", "fn\u00f11"):
            self.assertEqual(_embedded_alias(nombre, tabla), embedded_original(nombre, tabla))


class TestEquivalenciaAleatoria(unittest.TestCase):
    """_embedded_alias coincide con el algoritmo original."""

    ALFABETO = "fnCls_prop19xX\u00f1TERMCONST"

    def nombres(self, rng, cantidad):
        piezas = ["fn", "Cls", "prop", "CONST_", "pkg", "TERM_", "File", "x", "_", "7", "0"]
        for _ in range(cantidad):
            if rng.random() < 0.7:
                yield "".join(rng.choice(piezas) + str(rng.randint(0, 25))
                              if rng.random() < 0.5 else rng.choice(piezas)
                              for _ in range(rng.randint(1, 4)))
            else:
                yield "".join(rng.choice(self.ALFABETO) for _ in range(rng.randint(1, 9)))

    def test_contra_el_original(self):
        rng = random.Random(4242)
        mapping = mapa_alias(*["nombre%d" % n for n in range(14)],
                             clases=["Clase%d" % n for n in range(12)],
                             terminos=["alfa corp", "beta corp"])
        mapping.ensure_symbol("const uno", "CONST")
        mapping.ensure_symbol("paquete uno", "pkg")
        tabla = tabla_minusculas(mapping)
        for nombre in self.nombres(rng, 2500):
            self.assertEqual(
                _embedded_alias(nombre, tabla), embedded_original(nombre, tabla), nombre
            )

    def test_contra_el_original_mapa_grande(self):
        rng = random.Random(99)
        mapping = mapa_alias(*["n%d" % n for n in range(200)])
        tabla = tabla_minusculas(mapping)
        for nombre in self.nombres(rng, 400):
            self.assertEqual(
                _embedded_alias(nombre, tabla), embedded_original(nombre, tabla), nombre
            )


class TestReporteSinRegex(unittest.TestCase):
    """_has_word coincide con la regex de palabra completa."""

    def test_contra_regex(self):
        rng = random.Random(7)
        piezas = ["Foo", "bar", "_", "1", " ", ".", "-", "\u00f1", "`", "(", "x y"]
        for _ in range(3000):
            texto = "".join(rng.choice(piezas) for _ in range(rng.randint(0, 12)))
            nombre = "".join(rng.choice(piezas) for _ in range(rng.randint(1, 5)))
            palabras = set(re.findall(r"\w+", texto))
            esperado = re.search(r"\b" + re.escape(nombre) + r"\b", texto) is not None
            self.assertEqual(
                report_mod._has_word(nombre, palabras, texto), esperado, (nombre, texto)
            )

    def test_casos_fijos(self):
        palabras = lambda t: set(re.findall(r"\w+", t))  # noqa: E731
        for nombre, texto, esperado in (
            ("name", "x_name name2 name.foo", True),
            ("name", "x_name name2 xname", False),
            ("ab", "abc", False),
            ("mi nombre", "usa mi nombre aqui", True),
            ("mi nombre", "usa mi nombres", False),
            ("\u00f1and\u00fa", "el \u00f1and\u00fa corre", True),
        ):
            self.assertEqual(
                report_mod._has_word(nombre, palabras(texto), texto), esperado, nombre
            )


class TestFugasDeRed(unittest.TestCase):
    """network_findings coincide con correr las cuatro regex sin atajos."""

    def simple(self, texto):
        encontrados = []
        if "://" in texto:
            encontrados.append(report_mod.MSG_URL)
        if report_mod.EMAIL_RE.search(texto):
            encontrados.append(report_mod.MSG_EMAIL)
        if report_mod.IPV4_RE.search(texto):
            encontrados.append(report_mod.MSG_IP)
        if report_mod.HOST_RE.search(texto):
            encontrados.append(report_mod.MSG_HOST)
        return encontrados

    def test_casos_fijos(self):
        for texto, esperado in (
            ("", []),
            ("sin nada", []),
            ("ver http://x.test", [report_mod.MSG_URL]),
            ("a@b.test", [report_mod.MSG_EMAIL]),
            ("a@b", []),
            ("ip 10.0.0.1 ok", [report_mod.MSG_IP]),
            ("tienda.com y www.tienda.mx", [report_mod.MSG_HOST]),
            ("tienda.COM", []),
        ):
            self.assertEqual(report_mod.network_findings(texto), esperado, texto)
            self.assertEqual(self.simple(texto), esperado, texto)

    def test_contra_regex_simples(self):
        rng = random.Random(31)
        piezas = ["a", "Zz", "9", "0", ".", "@", "-", "_", "com", "mx", "net", "org",
                  "://", " ", "1.2.3.4", "x.y", "\n", "%", "+"]
        for _ in range(4000):
            texto = "".join(rng.choice(piezas) for _ in range(rng.randint(0, 14)))
            self.assertEqual(report_mod.network_findings(texto), self.simple(texto), texto)

    def test_tira_larga_no_es_cuadratica(self):
        # Antes: ~50 ms por regex sobre 30000 letras seguidas.
        inicio = time.perf_counter()
        for _ in range(25):
            self.assertEqual(report_mod.network_findings("a" * 30000), [])
        self.assertLess(time.perf_counter() - inicio, 1.0)


class TestScanLeaksConTokens(unittest.TestCase):
    """Pasar los tokens ya calculados no cambia el resultado."""

    def test_con_y_sin_tokens(self):
        from ofuscador import lenguajes
        from ofuscador.allowlist import Allowlist

        doc = InputDoc(
            prompt="revisa buscarMascota",
            blocks=[
                Block("MascotaRepo.kt", "class MascotaRepo { fun buscarMascota() = 1 }"),
                Block("Raza.swift", "struct Raza { var etiqueta: Int }"),
            ],
            terms=["tienda"],
        )
        resultado = obfuscate(doc, Options())
        allowlist = Allowlist.load_default(
            terms=("tienda",), lenguajes_activos=("kotlin", "swift")
        )
        tokens = [
            lenguajes.por_nombre_archivo(b.filename).tokenize(b.code) for b in doc.blocks
        ]
        # Un texto con fuga a proposito: el original viaja en el prompt.
        fuga = InputDoc(prompt="aqui MascotaRepo y etiqueta", blocks=resultado.doc.blocks)
        reportes = []
        for extra in ((), (tokens,)):
            reporte = Report()
            scan_leaks(doc, fuga, resultado.mapping, allowlist, reporte, *extra)
            reportes.append((reporte.errors, reporte.warnings))
        self.assertEqual(reportes[0], reportes[1])
        self.assertIn("fuga: nombre original en la salida", reportes[0][0][0])
        self.assertEqual(
            original_names(doc, allowlist), original_names(doc, allowlist, tokens)
        )


class TestEscaneoDeCarpeta(unittest.TestCase):
    """_scan_written_text: nombre original como palabra completa = fuga."""

    def escanear(self, texto, nombres=("buscarMascota", "Raza")):
        from ofuscador.carpeta import _scan_written_text

        mapping = mapa_alias()
        for nombre in nombres:
            mapping.ensure_symbol(nombre, "fn")
        work = types.SimpleNamespace(
            terms=[], mapping=mapping, goal="mira buscarMascota y Raza", turns=[]
        )
        reporte = Report()
        _scan_written_text(texto, work, "", reporte, Report())
        return reporte.errors

    def test_palabra_completa_es_fuga(self):
        self.assertEqual(len(self.escanear("llama a buscarMascota(1)")), 1)
        self.assertEqual(len(self.escanear("Raza.kt")), 1)

    def test_dentro_de_otra_palabra_no_es_fuga(self):
        self.assertEqual(self.escanear("xbuscarMascota buscarMascota2 Raza_x _Raza"), [])

    def test_sin_el_nombre(self):
        self.assertEqual(self.escanear("fn1 y Cls2"), [])


@unittest.skipUnless(os.environ.get("OFUSCADOR_BENCH"), "benchmark: OFUSCADOR_BENCH=1")
class TestBenchmark(unittest.TestCase):
    """Corpus de ~30 archivos / ~350 KB: debe tardar segundos, no minutos."""

    def test_corpus_grande(self):
        from bench.bench_rendimiento import medir

        datos = medir(30, 350000, 900)
        print("benchmark:", datos)
        self.assertLess(datos["preview_turn_api"], 3.0)
        self.assertLess(datos["check_roundtrip"], 3.0)


if __name__ == "__main__":
    unittest.main()
