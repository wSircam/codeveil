"""Tests for the allowlist."""

from __future__ import annotations

import os
import tempfile
import unittest

from codeveil.core.allowlist import Allowlist

# The tests check the Kotlin lists: there is no default language.
KOTLIN_UNITS = ("kotlin",)


def _repo_data_dir() -> str:
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "codeveil",
        "data",
    )


class TestKeepsBasic(unittest.TestCase):
    """Names from each list and domain names."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(active_units=KOTLIN_UNITS)

    def test_keyword(self) -> None:
        self.assertTrue(self.allow.keeps("class"))

    def test_stdlib(self) -> None:
        self.assertTrue(self.allow.keeps("String"))

    def test_android(self) -> None:
        self.assertTrue(self.allow.keeps("Activity"))

    def test_libs(self) -> None:
        self.assertTrue(self.allow.keeps("Inject"))

    def test_short_names(self) -> None:
        for name in ("it", "T", "i"):
            self.assertTrue(self.allow.keeps(name), name)

    def test_domain_name_is_obfuscated(self) -> None:
        self.assertFalse(self.allow.keeps("BookRepository"))


COMMON_ANDROID_NAMES = (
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


class TestCommonAndroidNames(unittest.TestCase):
    """Android framework and stdlib names that do not reveal the domain."""

    def test_kept_in_kotlin(self) -> None:
        allow = Allowlist.load_default().with_units(["kotlin"])
        missing = [n for n in COMMON_ANDROID_NAMES if not allow.keeps(n)]
        self.assertEqual(missing, [])

    def test_category(self) -> None:
        allow = Allowlist.load_default().with_units(["kotlin"])
        self.assertEqual(allow.category_of("setContentView"), "android")
        self.assertEqual(allow.category_of("GONE"), "android")
        self.assertEqual(allow.category_of("map"), "kotlin")
        self.assertEqual(allow.category_of("orEmpty"), "kotlin")

    def test_domain_names_stay_obfuscated(self) -> None:
        allow = Allowlist.load_default().with_units(["kotlin"])
        for name in ("tvPetName", "showStockNotice", "CartActivity", "calculateTotal"):
            self.assertFalse(allow.keeps(name), name)

    def test_sensitive_term_wins(self) -> None:
        allow = Allowlist.load_default(terms=("text",)).with_units(["kotlin"])
        self.assertFalse(allow.keeps("setText"))


class TestKeepsPriority(unittest.TestCase):
    """A term and force_obfuscate win over the lists."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(
            active_units=KOTLIN_UNITS,
            extra_keep=("BookRepository",),
            force_obfuscate=("String",),
            terms=("shop",),
        )

    def test_force_obfuscate_wins_over_list(self) -> None:
        self.assertFalse(self.allow.keeps("String"))

    def test_term_wins_over_extra_keep(self) -> None:
        self.assertFalse(self.allow.keeps("ShopApi"))

    def test_term_wins_case_insensitively(self) -> None:
        self.assertFalse(self.allow.keeps("SHOPApi"))

    def test_extra_keep_is_kept(self) -> None:
        self.assertTrue(self.allow.keeps("BookRepository"))


class TestKeepsPackage(unittest.TestCase):
    """Package prefixes with a segment boundary."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(active_units=KOTLIN_UNITS)

    def test_javax_prefix(self) -> None:
        self.assertTrue(self.allow.keeps_package("javax.inject.Inject"))

    def test_com_google_prefix(self) -> None:
        self.assertTrue(self.allow.keeps_package("com.google.gson.Gson"))

    def test_partial_segment_does_not_count(self) -> None:
        self.assertFalse(self.allow.keeps_package("com.googlex.y"))

    def test_own_package_is_obfuscated(self) -> None:
        self.assertFalse(self.allow.keeps_package("com.shop.books"))


class TestNewNames(unittest.TestCase):
    """NEW_ is kept unless it contains a term."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("shop",))

    def test_new_is_kept(self) -> None:
        self.assertTrue(self.allow.keeps("NEW_language"))

    def test_new_category(self) -> None:
        self.assertEqual(self.allow.category_of("NEW_language"), "new")

    def test_term_wins_over_new(self) -> None:
        self.assertFalse(self.allow.keeps("NEW_shopHelper"))


class TestTeamsAndUser(unittest.TestCase):
    """Team and personal lists."""

    def test_team_list(self) -> None:
        allow = Allowlist.load_default(active_units=KOTLIN_UNITS, teams=("example",))
        self.assertTrue(allow.keeps("BaseViewModel"))
        self.assertEqual(allow.category_of("BaseViewModel"), "team")

    def test_user_file_in_temporary_home(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, "user.txt"), "w", encoding="utf-8") as handle:
                handle.write("# personal list\nMyHelper\n")
            allow = Allowlist.load_default(active_units=KOTLIN_UNITS, home=home)
            self.assertTrue(allow.keeps("MyHelper"))
            self.assertEqual(allow.category_of("MyHelper"), "user")

    def test_missing_user_file_does_not_raise(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            allow = Allowlist.load_default(active_units=KOTLIN_UNITS, home=home)
            self.assertFalse(allow.keeps("MyHelper"))

    def test_unknown_team_is_ignored(self) -> None:
        allow = Allowlist.load_default(active_units=KOTLIN_UNITS, teams=("missing",))
        self.assertFalse(allow.keeps("SomethingFromThatTeam"))


class TestCategoryOf(unittest.TestCase):
    """Report categories."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(active_units=KOTLIN_UNITS, teams=("example",))

    def test_keywords(self) -> None:
        self.assertEqual(self.allow.category_of("class"), "keywords")

    def test_kotlin(self) -> None:
        self.assertEqual(self.allow.category_of("String"), "kotlin")

    def test_android(self) -> None:
        self.assertEqual(self.allow.category_of("Activity"), "android")

    def test_libs(self) -> None:
        self.assertEqual(self.allow.category_of("Inject"), "libs")

    def test_team(self) -> None:
        self.assertEqual(self.allow.category_of("UiState"), "team")

    def test_short(self) -> None:
        self.assertEqual(self.allow.category_of("T"), "short")

    def test_new(self) -> None:
        self.assertEqual(self.allow.category_of("NEW_language"), "new")

    def test_unknown(self) -> None:
        self.assertIsNone(self.allow.category_of("BookRepository"))


class TestEdgeCases(unittest.TestCase):
    """Edge cases."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(active_units=KOTLIN_UNITS)

    def test_empty_name(self) -> None:
        self.assertFalse(self.allow.keeps(""))

    def test_empty_term_does_not_break(self) -> None:
        allow = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("",))
        self.assertTrue(allow.keeps("class"))

    def test_term_in_force_obfuscate_still_wins(self) -> None:
        allow = Allowlist.load_default(
            force_obfuscate=("X",), terms=("shop",)
        )
        self.assertFalse(allow.keeps("ShopX"))

    def test_keep_short_names_disabled(self) -> None:
        allow = Allowlist.load_default(active_units=KOTLIN_UNITS, keep_short_names=False)
        self.assertFalse(allow.keeps("T"))
        self.assertTrue(allow.keeps("it"))

    def test_custom_max_short_len(self) -> None:
        allow = Allowlist.load_default(active_units=KOTLIN_UNITS, max_short_len=3)
        self.assertTrue(allow.keeps("abc"))
        self.assertFalse(allow.keeps("abcd"))


if __name__ == "__main__":
    unittest.main()


class TestCommonNames(unittest.TestCase):
    """Generic low-value names are kept; domain names are obfuscated."""

    def setUp(self) -> None:
        self.allow = Allowlist.load_default(active_units=KOTLIN_UNITS)

    def test_generic_names_are_kept(self) -> None:
        for name in ("add", "get", "set", "size", "remove", "count"):
            self.assertTrue(self.allow.keeps(name), name)
        self.assertEqual(self.allow.category_of("callback"), "common")

    def test_domain_names_are_obfuscated(self) -> None:
        for name in ("BookRepository", "calculateDiscount", "getPrice"):
            self.assertFalse(self.allow.keeps(name), name)

    def test_applies_to_swift(self) -> None:
        swift = Allowlist.load_default(active_units=("swift",))
        self.assertTrue(swift.keeps("size"))

    def test_sensitive_term_wins(self) -> None:
        allow = Allowlist.load_default(active_units=KOTLIN_UNITS, terms=("size",))
        self.assertFalse(allow.keeps("size"))

    def test_force_obfuscate_wins(self) -> None:
        allow = Allowlist.load_default(active_units=KOTLIN_UNITS, force_obfuscate=("get",))
        self.assertFalse(allow.keeps("get"))
