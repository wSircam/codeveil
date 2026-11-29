"""Guard: the whole repository must stay in English.

The only Spanish allowed is the Spanish UI dictionary (i18n/es.json) and the
Spanish system instructions template (templates/system_api.es.md).
A line may opt out with the marker "allow-spanish" (used by tests that
deliberately feed old Spanish values to prove they are rejected).
"""

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SKIP_DIRS = {".git", ".claude", "__pycache__", ".pytest_cache", ".venv", "screenshots"}
SKIP_FILES = {
    "LICENSE",
    os.path.join("codeveil", "i18n", "es.json"),
    # Spanish default of the system instructions (UI-language content).
    os.path.join("codeveil", "templates", "system_api.es.md"),
    os.path.join("tests", "test_english_only.py"),
    os.path.join("tests", "test_i18n.py"),
}
TEXT_EXTENSIONS = {
    ".py", ".js", ".html", ".css", ".md", ".txt", ".json", ".gradle", ".kt",
    ".java", ".swift", ".xml", ".toml", ".cfg", ".yml", ".yaml", ".qml",
}

# Distinctive Spanish words that are not valid English.
SPANISH_WORDS = re.compile(
    r"\b(que|para|los|las|una|esta|este|sin|desde|hasta|cuando|nuevo|nueva|"
    r"guardar|borrar|quitar|enviar|revisar|ajustes|mensaje|archivo|carpeta|"
    r"proveedor|modelo|fragmento|turno|estado|pulsa|escribe|devuelve|texto|"
    r"nombre|respuesta|lista|equipo|perfil|funcion|clase|fuga|cambios|solo)\b",
    re.I,
)


class TestEnglishOnly(unittest.TestCase):

    def test_no_spanish_anywhere_in_the_repo(self):
        offenders = []
        for root, dirs, files in os.walk(ROOT):
            dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
            for name in files:
                if os.path.splitext(name)[1].lower() not in TEXT_EXTENSIONS:
                    continue
                path = os.path.join(root, name)
                relative = os.path.relpath(path, ROOT)
                if relative in SKIP_FILES:
                    continue
                with open(path, encoding="utf-8", errors="replace") as handle:
                    for number, line in enumerate(handle, 1):
                        if "allow-spanish" in line:
                            continue
                        match = SPANISH_WORDS.search(line)
                        if match:
                            offenders.append(
                                "%s:%d %r" % (relative.replace("\\", "/"), number, match.group(0))
                            )
        self.assertEqual(offenders, [], "Spanish found:\n" + "\n".join(offenders[:40]))


if __name__ == "__main__":
    unittest.main()
