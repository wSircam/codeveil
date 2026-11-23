"""Tests de transform_prose (08 C, casos que aplican solo a prosa)."""

from __future__ import annotations

import unittest

from ofuscador.allowlist import Allowlist
from ofuscador.mapping import Mapping
from ofuscador.textproc import Options, Report, transform_prose


def build_allowlist(terms=()):
    """Allowlist con las listas base del repo y terminos dados."""
    return Allowlist.load_default(terms=terms)


def build_mapping():
    """Mapa con los simbolos del fixture ficticio de libros."""
    mapping = Mapping()
    mapping.ensure_symbol("LibroRepository", "Cls")
    mapping.ensure_symbol("LibroApi", "Cls")
    mapping.ensure_symbol("buscarLibros", "fn")
    mapping.ensure_symbol("buscar", "fn")
    mapping.ensure_symbol("nombre", "prop")
    return mapping


class TestPalabrasDelPrompt(unittest.TestCase):
    """08 C.6: reglas del prompt."""

    def setUp(self):
        self.mapping = build_mapping()
        self.allowlist = Allowlist.load_default()
        self.report = Report()
        self.options = Options()

    def test_palabra_en_backticks_se_reemplaza(self):
        result = transform_prose(
            "revisa `buscarLibros`", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "revisa `fn1`")

    def test_camelcase_sin_backticks_se_reemplaza(self):
        result = transform_prose(
            "buscarLibros llama a la api", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "fn1 llama a la api")

    def test_palabra_comun_en_mapa_sin_backticks_se_deja(self):
        result = transform_prose(
            "el nombre del campo", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "el nombre del campo")
        self.assertIn("nombre", self.report.plain_words_matching)

    def test_palabra_en_mapa_seguida_de_parentesis_se_reemplaza(self):
        result = transform_prose(
            "cuando buscar( falla", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "cuando fn2( falla")

    def test_camelcase_nuevo_va_al_mapa(self):
        result = transform_prose(
            "hay que validarCupo antes", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertNotEqual(result, "hay que validarCupo antes")
        self.assertIn("validarCupo", self.report.new_in_prompt)
        self.assertIsNotNone(self.mapping.alias_of("validarCupo"))

    def test_api_no_se_trata_como_identificador(self):
        result = transform_prose(
            "la API responde", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "la API responde")
        self.assertEqual(self.report.new_in_prompt, [])
        self.assertIsNone(self.mapping.alias_of("API"))

    def test_backticks_se_conservan(self):
        result = transform_prose(
            "`LibroRepository` y `LibroApi`", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "`Cls1` y `Cls2`")

    def test_alias_existente_no_se_reprocesa(self):
        result = transform_prose(
            "Cls1 usa fn1 y STR_1", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "Cls1 usa fn1 y STR_1")

    def test_palabra_en_mapa_en_backticks_sin_forma_se_reemplaza(self):
        result = transform_prose(
            "el `nombre` del parametro", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertEqual(result, "el `prop1` del parametro")

    def test_palabra_en_backticks_nueva_larga_se_agrega(self):
        result = transform_prose(
            "agrega `idioma` al metodo", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertNotIn("idioma", result)
        self.assertIn("idioma", self.report.new_in_prompt)
        self.assertIsNotNone(self.mapping.alias_of("idioma"))

    def test_palabra_corta_en_backticks_se_deja(self):
        result = transform_prose(
            "usa `id` como campo", self.mapping, self.allowlist,
            self.options, self.report,
        )
        self.assertIn("`id`", result)
        self.assertEqual(self.report.new_in_prompt, [])


class TestTerminos(unittest.TestCase):
    """08 C.5 (parte de prosa): terminos sensibles en el prompt."""

    def setUp(self):
        self.mapping = Mapping()
        self.options = Options()

    def test_termino_en_prompt_con_distinto_caso(self):
        allowlist = Allowlist.load_default(terms=("tienda",))
        report = Report()
        result = transform_prose(
            "la Tienda y la TIENDA venden", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "la TERM_1 y la TERM_1 venden")
        self.assertEqual(self.mapping.terms.get("tienda"), "TERM_1")

    def test_termino_corto_da_error_claro(self):
        allowlist = Allowlist.load_default(terms=("ab",))
        report = Report()
        result = transform_prose(
            "texto con ab dentro", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "texto con ab dentro")
        self.assertEqual(len(report.errors), 1)
        self.assertIn("largo 2", report.errors[0])

    def test_termino_con_forma_de_alias_da_error(self):
        allowlist = Allowlist.load_default(terms=("Cls1",))
        report = Report()
        result = transform_prose(
            "menciona Cls1 en el texto", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "menciona Cls1 en el texto")
        self.assertEqual(len(report.errors), 1)

    def test_termino_mas_largo_gana(self):
        allowlist = Allowlist.load_default(terms=("tienda", "tienda mascotas"))
        report = Report()
        result = transform_prose(
            "visita Tienda Mascotas hoy", self.mapping, allowlist,
            self.options, report,
        )
        self.assertIn("TERM_2", result)
        self.assertNotIn("TERM_1", result)

    def test_termino_no_cita_el_termino_en_el_error(self):
        allowlist = Allowlist.load_default(terms=("xy",))
        report = Report()
        transform_prose("hola", self.mapping, allowlist, self.options, report)
        for message in report.errors:
            self.assertNotIn("xy", message)


class TestMayusculaEnMapa(unittest.TestCase):
    """Bug 1: palabra del mapa que empieza con mayuscula se reemplaza."""

    def setUp(self):
        self.mapping = Mapping()
        self.mapping.ensure_symbol("Payment", "Cls")
        self.mapping.ensure_symbol("amount", "prop")
        self.allowlist = Allowlist.load_default()
        self.options = Options()

    def test_pascal_simple_en_mapa_se_reemplaza(self):
        report = Report()
        result = transform_prose(
            "Revisa Payment antes", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Revisa Cls1 antes")
        self.assertEqual(report.plain_words_matching, [])

    def test_pascal_al_inicio_y_con_puntuacion(self):
        report = Report()
        result = transform_prose(
            "Payment. (Payment), Payment!", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Cls1. (Cls1), Cls1!")

    def test_minuscula_en_mapa_se_deja_y_advierte(self):
        report = Report()
        result = transform_prose(
            "el amount del Payment", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "el amount del Cls1")
        self.assertEqual(report.plain_words_matching, ["amount"])

    def test_mayuscula_fuera_del_mapa_se_deja(self):
        report = Report()
        result = transform_prose(
            "Quiero revisar Payment", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Quiero revisar Cls1")
        self.assertEqual(report.new_in_prompt, [])
        self.assertIsNone(self.mapping.alias_of("Quiero"))

    def test_allowlist_tiene_prioridad(self):
        # Aunque estuviera en el mapa, una palabra que keeps() deja se deja.
        self.mapping.ensure_symbol("String", "Cls")
        report = Report()
        result = transform_prose(
            "usa String aqui", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "usa String aqui")


class TestTerminosAntesQuePalabras(unittest.TestCase):
    """Bug 2: los terminos sensibles se aplican antes del paso de palabras."""

    def setUp(self):
        self.mapping = Mapping()
        self.options = Options()

    def test_termino_camelcase_va_a_term(self):
        allowlist = Allowlist.load_default(terms=("AcmeBank", "SPEI"))
        report = Report()
        self.mapping.ensure_term("AcmeBank")
        self.mapping.ensure_term("SPEI")
        result = transform_prose(
            "Problema en AcmeBank con SPEI", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Problema en TERM_1 con TERM_2")
        self.assertEqual(report.new_in_prompt, [])
        self.assertEqual(self.mapping.symbols, {})

    def test_termino_en_backticks(self):
        allowlist = Allowlist.load_default(terms=("AcmeBank",))
        report = Report()
        result = transform_prose(
            "revisa `AcmeBank` y acmebank", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "revisa `TERM_1` y TERM_1")
        self.assertEqual(report.new_in_prompt, [])

    def test_identificador_que_contiene_termino_se_ofusca(self):
        allowlist = Allowlist.load_default(terms=("AcmeBank",))
        self.mapping.ensure_term("AcmeBank")
        self.mapping.ensure_symbol("AcmeBankClient", "Cls")
        report = Report()
        result = transform_prose(
            "AcmeBankClient llama a AcmeBank", self.mapping, allowlist,
            self.options, report,
        )
        self.assertEqual(result, "Cls1 llama a TERM_1")

    def test_termino_que_coincide_con_simbolo_del_mapa(self):
        allowlist = Allowlist.load_default(terms=("Payment",))
        self.mapping.ensure_term("Payment")
        self.mapping.ensure_symbol("Payment", "Cls")
        report = Report()
        result = transform_prose(
            "revisa Payment", self.mapping, allowlist, self.options, report,
        )
        self.assertEqual(result, "revisa TERM_1")


class TestNewEnProsa(unittest.TestCase):
    """08 C.13 (parte de prosa): NEW_ en el prompt queda igual."""

    def setUp(self):
        self.mapping = Mapping()
        self.allowlist = Allowlist.load_default()
        self.options = Options()

    def test_new_en_prompt_queda_igual(self):
        report = Report()
        result = transform_prose(
            "agrega NEW_validarMonto al flujo", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "agrega NEW_validarMonto al flujo")
        self.assertEqual(report.new_in_prompt, [])
        self.assertIsNone(self.mapping.alias_of("NEW_validarMonto"))


class TestRobustez(unittest.TestCase):
    """Entradas raras: nunca excepcion, salida determinista."""

    def setUp(self):
        self.mapping = Mapping()
        self.allowlist = Allowlist.load_default()
        self.options = Options()

    def test_texto_vacio(self):
        report = Report()
        self.assertEqual(
            transform_prose("", self.mapping, self.allowlist, self.options, report),
            "",
        )

    def test_solo_backticks_impares(self):
        report = Report()
        result = transform_prose(
            "backtick suelto `aqui", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "backtick suelto `aqui")

    def test_normaliza_saltos_de_linea(self):
        report = Report()
        result = transform_prose(
            "linea uno\r\nlinea dos", self.mapping, self.allowlist,
            self.options, report,
        )
        self.assertEqual(result, "linea uno\nlinea dos")

    def test_determinismo(self):
        text = "buscarLibros y validarCupo sobre `LibroRepository`"
        outputs = set()
        for _ in range(3):
            mapping = build_mapping()
            report = Report()
            outputs.add(
                transform_prose(text, mapping, self.allowlist, self.options, report)
            )
        self.assertEqual(len(outputs), 1)


if __name__ == "__main__":
    unittest.main()
