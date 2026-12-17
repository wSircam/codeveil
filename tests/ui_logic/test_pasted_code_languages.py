"""Pasted code per language, over the fixture files in
tests/fixtures/pasted_code (synthetic code only).

Every code fixture is pasted bare and wrapped in prose (English, Spanish
with accents, Windows newlines). Detection must trigger, the snippet must
be the whole fixture (never split at a blank line, a comment, an
annotation or a sentence inside a string), the language guess must be the
fixture's folder and the name guess must be the expected stem. Files in
quiet/ and the QUIET_SPANISH messages must not trigger at all.

A new case is a new file in the language folder plus a line in CASES.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from codeveil.ui_logic import pasted_code as pc
from repo_paths import TESTS_DIR

FIXTURES = Path(TESTS_DIR) / "fixtures" / "pasted_code"

# fixture path (under FIXTURES) -> expected name stem; the folder is the language.
CASES = {
    "kotlin/top_level_functions.kt": "formatPrice",
    "kotlin/sealed_result.kt": "PaymentResult",
    "kotlin/compose_screen.kt": "GreetingScreen",
    "kotlin/raw_string_and_object.kt": "HelpTexts",
    "kotlin/interface_and_enum.kt": "Shape",
    "java/OrderService.java": "OrderService",
    "java/Shipping.java": "Parcel",
    "java/TextBlocks.java": "TextBlocks",
    "java/Validator.java": "Validator",
    "groovy/app.gradle": "build",
    "groovy/settings.gradle": "settings",
    "groovy/tasks.gradle": "build",
    "groovy/Greeter.groovy": "Greeter",
    "swift/CartViewModel.swift": "CartViewModel",
    "swift/RegexParsing.swift": "parseOrder",
    "swift/PaymentStatus.swift": "Describable",
    "swift/script.swift": "main",
    "swift/ProfileView.swift": "ProfileView",
    "xml/activity_main.xml": "layout",
    "xml/strings.xml": "strings",
    "xml/AndroidManifest.xml": "AndroidManifest",
    "xml/ic_cart.xml": "drawable",
}

# Prose around the paste; "{}" is the code.
WRAPPERS = {
    "bare": "{}",
    "english": "This crashes on the second call, can you check it?\n\n{}\n\nThanks a lot, it is urgent.",
    "spanish": ("\u00bfPor qu\u00e9 esto falla cuando la lista est\u00e1 vac\u00eda? Te paso el c\u00f3digo:\n\n"  # allow-spanish
                "{}\n\n"
                "Gracias, av\u00edsame si necesitas m\u00e1s contexto."),  # allow-spanish
    "glued": "Here it is:\n{}\nWhat should I change?",
    "trailing blanks": "{}\n\n\n",
}

QUIET_SPANISH = {
    "question": ("Hola, \u00bfme ayudas a revisar por qu\u00e9 la app se cierra al abrir el carrito?\n"  # allow-spanish
                 "Pasa solo en Android 14, en iOS funciona bien.\n"  # allow-spanish
                 "Gracias de antemano."),
    "steps": ("Pasos para reproducirlo:\n"  # allow-spanish
              "1. Abre la app e inicia sesi\u00f3n\n"  # allow-spanish
              "2. Ve a Carrito -> Pagar\n"
              "3. Toca \"Pagar ahora\" sin productos\n"  # allow-spanish
              "Resultado: la app se cierra (deber\u00eda mostrar un aviso)."),  # allow-spanish
    "inline code": ("El m\u00e9todo calcularTotal() devuelve null cuando el carrito est\u00e1 vac\u00edo.\n"  # allow-spanish
                    "Creo que el problema est\u00e1 en CartViewModel o en `CartService`.\n"  # allow-spanish
                    "\u00bfLo puedes revisar ma\u00f1ana?"),  # allow-spanish
}


def _read(relative: str) -> str:
    return (FIXTURES / relative).read_text(encoding="utf-8").rstrip("\n")


def _ids(params):
    return [str(param) for param in params]


def test_every_fixture_has_a_case():
    on_disk = {path.relative_to(FIXTURES).as_posix() for path in FIXTURES.rglob("*")
               if path.is_file() and path.parent.name != "quiet"}
    assert on_disk == set(CASES)


@pytest.mark.parametrize("wrapper", sorted(WRAPPERS))
@pytest.mark.parametrize("relative", sorted(CASES))
def test_the_whole_block_is_found(relative, wrapper):
    code = _read(relative)
    text = WRAPPERS[wrapper].format(code)
    found = pc.find_code(text)
    assert found is not None, "not detected"
    assert found.code == code
    assert text[found.start:found.end] == code


@pytest.mark.parametrize("relative", sorted(CASES))
def test_windows_newlines(relative):
    code = _read(relative)
    found = pc.find_code(code.replace("\n", "\r\n"))
    assert found is not None and found.code == code


@pytest.mark.parametrize("relative", sorted(CASES))
def test_language_guess(relative):
    expected = relative.split("/")[0]
    assert pc.guess_language(_read(relative)) == expected, pc.language_scores(_read(relative))


@pytest.mark.parametrize("relative", sorted(CASES))
def test_name_guess(relative):
    language_id = relative.split("/")[0]
    assert pc.suggest_name(_read(relative), language_id=language_id) == CASES[relative]


@pytest.mark.parametrize("relative", sorted(CASES))
def test_a_fence_tag_still_wins(relative):
    language_id = relative.split("/")[0]
    text = "Look:\n```%s\n%s\n```\nthanks" % (language_id, _read(relative))
    found = pc.find_code(text)
    assert found.code == _read(relative)
    assert pc.guess_language(found.code, found.fence_tag) == language_id


QUIET_FILES = sorted(path.name for path in (FIXTURES / "quiet").iterdir())


@pytest.mark.parametrize("name", QUIET_FILES)
def test_quiet_files_do_not_trigger(name):
    text = (FIXTURES / "quiet" / name).read_text(encoding="utf-8")
    assert pc.find_code(text) is None


@pytest.mark.parametrize("name", sorted(QUIET_SPANISH))
def test_quiet_spanish_does_not_trigger(name):
    assert pc.find_code(QUIET_SPANISH[name]) is None
