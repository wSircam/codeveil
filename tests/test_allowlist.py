"""Tests de allowlist (08 B, items 1, 2, 3, 10, 11)."""

from __future__ import annotations

import os
import tempfile
import unittest

from codeveil.allowlist import Allowlist


def _repo_data_dir() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "codeveil",
        "data",
    )


class TestKeepsBasico(unittest.TestCase):
    """Item 1 de 08 B: nombres de cada lista y nombres de dominio."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default()

    def test_keyword(self) -> None:
        self.assertTrue(self.allow.keeps("class"))

    def test_stdlib(self) -> None:
        self.assertTrue(self.allow.keeps("String"))

    def test_android(self) -> None:
        self.assertTrue(self.allow.keeps("Activity"))

    def test_libs(self) -> None:
        self.assertTrue(self.allow.keeps("Inject"))

    def test_nombres_cortos(self) -> None:
        for name in ("it", "T", "i"):
            self.assertTrue(self.allow.keeps(name), name)

    def test_nombre_de_dominio_se_ofusca(self) -> None:
        self.assertFalse(self.allow.keeps("LibroRepository"))


NOMBRES_ANDROID_COMUNES = (
    "setContentView findViewById setOnClickListener setOnLongClickListener "
    "getStringExtra getIntExtra getBooleanExtra putExtra intent extras getString "
    "getColor getDrawable requireContext requireActivity context layoutInflater "
    "inflate root visibility isVisible isGone isEnabled isChecked text setText "
    "VISIBLE GONE INVISIBLE onCreate onCreateView onViewCreated onResume onPause "
    "onDestroy onDestroyView savedInstanceState Bundle Intent Context View "
    "ViewGroup Toast makeText LENGTH_SHORT LENGTH_LONG show startActivity finish "
    "adapter notifyDataSetChanged submitList layoutManager LinearLayoutManager "
    "viewModels activityViewModels observe viewLifecycleOwner lifecycleScope "
    "collect launch apply also let run with takeIf orEmpty isNullOrEmpty "
    "isNullOrBlank isNotBlank isNotEmpty toString toInt equals hashCode size "
    "isEmpty first last map filter forEach"
).split()


class TestNombresAndroidComunes(unittest.TestCase):
    """Nombres del framework Android y de la stdlib que no revelan dominio."""

    def test_se_dejan_en_kotlin(self) -> None:
        allow = Allowlist.load_default().con_lenguajes(["kotlin"])
        faltan = [n for n in NOMBRES_ANDROID_COMUNES if not allow.keeps(n)]
        self.assertEqual(faltan, [])

    def test_categoria(self) -> None:
        allow = Allowlist.load_default().con_lenguajes(["kotlin"])
        self.assertEqual(allow.category_of("setContentView"), "android")
        self.assertEqual(allow.category_of("GONE"), "android")
        self.assertEqual(allow.category_of("map"), "kotlin")
        self.assertEqual(allow.category_of("orEmpty"), "kotlin")

    def test_nombres_de_dominio_siguen_ofuscados(self) -> None:
        allow = Allowlist.load_default().con_lenguajes(["kotlin"])
        for name in ("tvNombre", "mostrarAviso", "CarritoActivity", "calcularTotal"):
            self.assertFalse(allow.keeps(name), name)

    def test_sensitive_term_wins(self) -> None:
        allow = Allowlist.load_default(terms=("text",)).con_lenguajes(["kotlin"])
        self.assertFalse(allow.keeps("setText"))


class TestPrioridadKeeps(unittest.TestCase):
    """Item 2 de 08 B: termino y force_obfuscate ganan a las listas."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(
            extra_keep=("LibroRepository",),
            force_obfuscate=("String",),
            terms=("tienda",),
        )

    def test_force_obfuscate_wins_a_lista(self) -> None:
        self.assertFalse(self.allow.keeps("String"))

    def test_termino_gana_a_extra_keep(self) -> None:
        self.assertFalse(self.allow.keeps("TiendaApi"))

    def test_termino_gana_sin_distinguir_mayusculas(self) -> None:
        self.assertFalse(self.allow.keeps("TIENDAApi"))

    def test_extra_keep_se_mantiene(self) -> None:
        self.assertTrue(self.allow.keeps("LibroRepository"))


class TestKeepsPackage(unittest.TestCase):
    """Item 3 de 08 B: prefijos de paquete con limite de segmento."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default()

    def test_prefijo_javax(self) -> None:
        self.assertTrue(self.allow.keeps_package("javax.inject.Inject"))

    def test_prefijo_com_google(self) -> None:
        self.assertTrue(self.allow.keeps_package("com.google.gson.Gson"))

    def test_segmento_parcial_no_cuenta(self) -> None:
        self.assertFalse(self.allow.keeps_package("com.googlex.y"))

    def test_paquete_propio_se_ofusca(self) -> None:
        self.assertFalse(self.allow.keeps_package("com.tienda.libros"))


class TestNombresNuevos(unittest.TestCase):
    """Item 10 de 08 B: NEW_ se mantiene salvo que contenga un termino."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(terms=("tienda",))

    def test_new_se_mantiene(self) -> None:
        self.assertTrue(self.allow.keeps("NEW_idioma"))

    def test_new_categoria(self) -> None:
        self.assertEqual(self.allow.category_of("NEW_idioma"), "nuevo")

    def test_termino_gana_a_new(self) -> None:
        self.assertFalse(self.allow.keeps("NEW_tiendaHelper"))


class TestEquiposYUsuario(unittest.TestCase):
    """Item 11 de 08 B: listas de equipo y personal."""

    def test_lista_de_equipo(self) -> None:
        allow = Allowlist.load_default(equipos=("ejemplo",))
        self.assertTrue(allow.keeps("BaseViewModel"))
        self.assertEqual(allow.category_of("BaseViewModel"), "equipo")

    def test_usuario_txt_en_home_temporal(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, "usuario.txt"), "w", encoding="utf-8") as handle:
                handle.write("# lista personal\nMiHelper\n")
            allow = Allowlist.load_default(home=home)
            self.assertTrue(allow.keeps("MiHelper"))
            self.assertEqual(allow.category_of("MiHelper"), "usuario")

    def test_usuario_txt_ausente_no_lanza(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            allow = Allowlist.load_default(home=home)
            self.assertFalse(allow.keeps("MiHelper"))

    def test_equipo_inexistente_se_ignora(self) -> None:
        allow = Allowlist.load_default(equipos=("noexiste",))
        self.assertFalse(allow.keeps("AlgoDeEseEquipo"))


class TestCategoryOf(unittest.TestCase):
    """Categorias del reporte (04 B y 04 F)."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(equipos=("ejemplo",))

    def test_keywords(self) -> None:
        self.assertEqual(self.allow.category_of("class"), "keywords")

    def test_kotlin(self) -> None:
        self.assertEqual(self.allow.category_of("String"), "kotlin")

    def test_android(self) -> None:
        self.assertEqual(self.allow.category_of("Activity"), "android")

    def test_libs(self) -> None:
        self.assertEqual(self.allow.category_of("Inject"), "libs")

    def test_equipo(self) -> None:
        self.assertEqual(self.allow.category_of("UiState"), "equipo")

    def test_corto(self) -> None:
        self.assertEqual(self.allow.category_of("T"), "corto")

    def test_nuevo(self) -> None:
        self.assertEqual(self.allow.category_of("NEW_idioma"), "nuevo")

    def test_desconocido(self) -> None:
        self.assertIsNone(self.allow.category_of("LibroRepository"))


class TestCasosBorde(unittest.TestCase):
    """Casos borde del plan del paso."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default()

    def test_nombre_vacio(self) -> None:
        self.assertFalse(self.allow.keeps(""))

    def test_termino_vacio_no_rompe(self) -> None:
        allow = Allowlist.load_default(terms=("",))
        self.assertTrue(allow.keeps("class"))

    def test_termino_en_force_obfuscate_igual_gana_termino(self) -> None:
        allow = Allowlist.load_default(
            force_obfuscate=("X",), terms=("tienda",)
        )
        self.assertFalse(allow.keeps("TiendaX"))

    def test_keep_short_names_desactivado(self) -> None:
        allow = Allowlist.load_default(keep_short_names=False)
        self.assertFalse(allow.keeps("T"))
        self.assertTrue(allow.keeps("it"))

    def test_max_short_len_personalizado(self) -> None:
        allow = Allowlist.load_default(max_short_len=3)
        self.assertTrue(allow.keeps("abc"))
        self.assertFalse(allow.keeps("abcd"))


if __name__ == "__main__":
    unittest.main()


class TestCommonNames(unittest.TestCase):
    """Generic low-value names are kept; domain names are obfuscated."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default()

    def test_generic_names_are_kept(self) -> None:
        for name in ("add", "get", "set", "size", "remove", "count"):
            self.assertTrue(self.allow.keeps(name), name)
        self.assertEqual(self.allow.category_of("callback"), "common")

    def test_domain_names_are_obfuscated(self) -> None:
        for name in ("LibroRepository", "calcularDescuento", "getPrecio"):
            self.assertFalse(self.allow.keeps(name), name)

    def test_applies_to_swift(self) -> None:
        swift = Allowlist.load_default(lenguajes_activos=("swift",))
        self.assertTrue(swift.keeps("size"))

    def test_sensitive_term_wins(self) -> None:
        allow = Allowlist.load_default(terms=("size",))
        self.assertFalse(allow.keeps("size"))

    def test_force_obfuscate_wins(self) -> None:
        allow = Allowlist.load_default(force_obfuscate=("get",))
        self.assertFalse(allow.keeps("get"))
