"""Tests of the direct API mode.

A local fake provider (http.server in a thread, port 0) imitates the two
API types (openai and anthropic), records headers and body of each
request and returns a response with text and a code block in aliases.
Fictional domain: a pet shop.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from raw_network import raw_network_values  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from codeveil.providers import client as prov
from keyring_stub import put_key
from codeveil.chat.api import preview_turn_api, send_turn_api
from codeveil.errors import ErrorCode
from codeveil.chat.turns import Fragment
from codeveil import languages
from codeveil.chat.chats import ChatError, ChatStore
from codeveil.chat.response import restore_response, split_segments
from codeveil.chat.template import SYSTEM_API_FALLBACK, load_api_system
from codeveil.chat.views import chat_view

KEY = "sk-fake-0123456789abcdef"
CODE = (
    "package com.shop.pets\n\n"
    "class PetRepository(private val api: PetService) {\n"
    "    fun findPets(species: String): List<Pet> {\n"
    '        return api.listAll("dogs/" + species)\n'
    "    }\n"
    "}"
)
CODE_BREED = "class Breed(val pedigree: String)"
MESSAGE = "in `findPets` add an age filter; later we will use `Breed`"
REAL_NAMES = (
    "PetRepository", "PetService", "findPets", "Pet",
    "shop", "pets", "dogs/",
)
# Breed is only known as a code name from the second turn.
REAL_NAMES_TURN_2 = REAL_NAMES + ("Breed", "pedigree")
# A turn as the UI sends it to the service (fake provider of this module).
INPUT_DOC = {
    "message": MESSAGE,
    "fragments": [{"filename": "PetRepository.kt", "label": "", "code": CODE, "mode": "auto"}],
    "provider": "fake",
    "model": "model-one",
}
AI_RESPONSE = (
    "Added the filter in `fn1` of Cls1 using NEW_age.\n\n"
    "File: Cls1.kt\n"
    "```kotlin\n"
    "class Cls1(private val prop1: Cls2) {\n"
    "    fun fn1(prop2: String, NEW_age: Int): List<Cls3> {\n"
    '        return prop1.fn2("STR_1" + prop2)\n'
    "    }\n"
    "}\n"
    "```\n"
    "Still need to review fn2."
)


class FakeProvider:
    """Local HTTP server that imitates a model provider."""

    def __init__(self, kind="openai", mode="ok", delay=0.0):
        self.kind, self.mode, self.delay = kind, mode, delay
        self.received = []
        fake = self

        class RequestHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                fake.received.append({
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "raw": raw.decode("utf-8"),
                    "body": json.loads(raw.decode("utf-8")),
                })
                if fake.delay:
                    time.sleep(fake.delay)
                pieces = fake.stream(fake.received[-1]["body"])
                if pieces is not None:
                    # SSE response (test_live.py): HTTP/1.0 without length,
                    # ends when the connection closes.
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for piece in pieces:
                        self.wfile.write(piece)
                        self.wfile.flush()
                    return
                status, data = fake.response()
                body = (data if isinstance(data, str) else json.dumps(data)).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                return

        self.server = Server(("127.0.0.1", 0), RequestHandler)
        # Short poll_interval: shutdown() waits one polling cycle (0.5 s by default).
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        self.port = self.server.server_address[1]

    def response(self):
        if self.mode == "500":
            return 500, {"error": "internal detail " + KEY + " PetRepository"}
        if self.mode == "401":
            return 401, {"error": {"message": "invalid key " + KEY}}
        if self.kind == "anthropic":
            return 200, {"content": [{"type": "text", "text": AI_RESPONSE}]}
        return 200, {"choices": [{"message": {"role": "assistant", "content": AI_RESPONSE}}]}

    def stream(self, body):
        """SSE pieces to send, or None to answer JSON (default)."""
        return None

    def base_url(self) -> str:
        if self.kind == "anthropic":
            return "http://127.0.0.1:%d" % self.port
        return "http://127.0.0.1:%d/v1" % self.port

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def config_for(fake, timeout=5):
    return {
        "providers": [{
            "name": "fake",
            "type": fake.kind,
            "baseURL": fake.base_url(),
            "models": [{"id": "model-one", "name": "Model one"}],
        }],
        "default_model": {"provider": "fake", "model": "model-one"},
        "timeout": timeout,
    }


class BaseApi(unittest.TestCase):
    """Temporary home with the API key in a file and an api chat."""

    kind = "openai"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        os.makedirs(self.home)
        put_key(self.home, "fake", KEY)
        self.store = ChatStore(self.home)
        self.chat = self.store.create("test", "improve findPets", [])
        self.store.save(self.chat)

    def provider(self, **kwargs):
        fake = FakeProvider(kind=kwargs.pop("kind", self.kind), **kwargs)
        self.addCleanup(fake.close)
        # The key is bound to the provider's type and baseURL (port included).
        put_key(self.home, "fake", KEY, config_for(fake)["providers"][0])
        return fake

    def send(self, fake, message=MESSAGE, fragments=None, timeout=5):
        if fragments is None:
            fragments = [Fragment("PetRepository.kt", CODE)]
        return send_turn_api(
            self.chat, message, fragments, None, config_for(fake, timeout),
            self.home, store=self.store,
        )

    def chat_json(self) -> str:
        with open(os.path.join(self.home, "chats", self.chat.id + ".json"), encoding="utf-8") as h:
            return h.read()

    def assert_no_real(self, text, names=REAL_NAMES):
        for name in names:
            self.assertNotIn(name, text)


class TestOpenAI(BaseApi):
    """Complete walk-through with an openai type provider."""

    def test_send_history_and_restoration(self):
        fake = self.provider()
        preview = preview_turn_api(self.chat, MESSAGE, [Fragment("PetRepository.kt", CODE)])
        result = self.send(fake)
        self.assertTrue(result.ok, result.error)
        request = fake.received[0]
        self.assertEqual(request["path"], "/v1/chat/completions")
        self.assertEqual(request["headers"]["authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY, request["raw"])
        self.assertEqual(request["body"]["model"], "model-one")
        messages = request["body"]["messages"]
        self.assertEqual([m["role"] for m in messages], ["system", "user"])
        self.assertEqual(messages[0]["content"], preview.system)
        self.assertEqual(messages[1:], preview.messages)
        self.assert_no_real(request["raw"])
        user = messages[1]["content"]
        for alias in ("File: Cls1.kt", "class Cls1(", "fun fn1(", '"STR_1"', "`fn1`"):
            self.assertIn(alias, user)
        self.assertIn("Goal: improve fn1", user)

        # What is served is restored; on disk it stays obfuscated.
        view = chat_view(self.chat)
        response = view["turns"][1]
        code = [s for s in response["segments"] if s["type"] == "code"][0]
        self.assertEqual(code["name"], "PetRepository.kt")
        self.assertIn("fun findPets(species: String, NEW_age: Int)", code["code"])
        self.assertIn('"dogs/"', code["code"])
        self.assertIn("`findPets` of PetRepository", response["text"])
        self.assertIn("NEW_age", view["new_pending"])
        self.assertEqual(json.loads(self.chat_json())["turns"][1]["text"], AI_RESPONSE)
        self.assertNotIn(KEY, self.chat_json())
        self.assertNotIn(KEY, json.dumps(view))

        # Second turn: user/assistant history and re-obfuscation with the current map.
        result = self.send(fake, "now use the new class", [Fragment("Breed.kt", CODE_BREED)])
        self.assertTrue(result.ok, result.error)
        messages = fake.received[1]["body"]["messages"]
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "user"])
        self.assertEqual(messages[2]["content"], AI_RESPONSE)
        self.assertIn("class Cls1(", messages[1]["content"])
        self.assert_no_real(fake.received[1]["raw"], REAL_NAMES_TURN_2)
        self.assertIn("File: Cls4.kt", messages[3]["content"])
        self.assertTrue(messages[1]["content"].rstrip().endswith("```"))
        self.assertIn("we will use `Cls4`", messages[1]["content"])


class TestAnthropic(BaseApi):
    """Same walk-through with an anthropic type provider."""

    kind = "anthropic"

    def test_headers_and_body(self):
        fake = self.provider()
        result = self.send(fake)
        self.assertTrue(result.ok, result.error)
        request = fake.received[0]
        self.assertEqual(request["path"], "/v1/messages")
        self.assertEqual(request["headers"]["x-api-key"], KEY)
        self.assertEqual(request["headers"]["anthropic-version"], "2023-06-01")
        self.assertNotIn("authorization", request["headers"])
        self.assertNotIn(KEY, request["raw"])
        body = request["body"]
        self.assertEqual(body["model"], "model-one")
        self.assertGreater(body["max_tokens"], 0)
        self.assertIn("NEW_", body["system"])
        self.assertEqual([m["role"] for m in body["messages"]], ["user"])
        self.assert_no_real(request["raw"])
        segments = result.response["segments"]
        self.assertIn("findPets", segments[1]["code"])


class TestErrors(BaseApi):
    """HTTP errors, timeout, network and leaks: no key and no changes in the chat."""

    def assert_failure(self, result, code, status=None):
        self.assertFalse(result.ok)
        self.assertEqual(result.error["code"], code)
        if status is not None:
            self.assertEqual(result.error["status"], status)
        self.assertNotIn(KEY, self.chat_json())
        self.assertEqual(self.store.load(self.chat.id).turns, [])

    def test_provider_http_errors_are_passed_through_verbatim(self):
        # The provider body is returned unmodified (the UI shows it as is).
        for mode, status in (("500", 500), ("401", 401)):
            fake = self.provider(mode=mode)
            result = self.send(fake)
            self.assert_failure(result, ErrorCode.PROVIDER_ERROR, status)
            expected = fake.response()[1]
            self.assertEqual(result.error["message"], json.dumps(expected))
            self.assertEqual(set(result.error), {"code", "status", "message"})

    def test_timeout(self):
        fake = self.provider(delay=1.5)
        result = self.send(fake, timeout=0.3)
        self.assert_failure(result, ErrorCode.PROVIDER_TIMEOUT)
        self.assertIn("timed out", result.error["message"])

    def test_network_down(self):
        fake = self.provider()
        fake.close()
        result = self.send(fake)
        self.assert_failure(result, ErrorCode.PROVIDER_NETWORK_ERROR)
        self.assertNotIn("127.0.0.1", result.error["message"])

    def test_exception_without_chain(self):
        fake = self.provider(mode="500")
        target = prov.resolve(config_for(fake))
        with self.assertRaises(prov.ProviderError) as caught:
            prov.call(target, KEY, "system", [{"role": "user", "content": "hello"}])
        self.assertIsNone(caught.exception.__context__)
        self.assertIsNone(caught.exception.__cause__)
        self.assertEqual(caught.exception.provider_status, 500)

    @raw_network_values

    def test_leak_does_not_send_but_force_does(self):
        fake = self.provider()
        result = self.send(fake, "look at https://example.com/x")
        self.assertFalse(result.ok)
        self.assertEqual(result.error["code"], ErrorCode.LEAKS_DETECTED)
        self.assertEqual(fake.received, [])
        result = send_turn_api(
            self.chat, "look at https://example.com/x", [], None, config_for(fake),
            self.home, force=True, store=self.store,
        )
        self.assertTrue(result.ok, result.error)

    def test_round_trip_cannot_be_forced(self):
        fake = self.provider()
        with mock.patch("codeveil.chat.api.check_roundtrip", return_value="round trip failed"):
            with self.assertRaises(ChatError) as caught:
                send_turn_api(self.chat, MESSAGE, [Fragment("PetRepository.kt", CODE)],
                              None, config_for(fake), self.home, force=True)
            preview = preview_turn_api(self.chat, MESSAGE, [Fragment("PetRepository.kt", CODE)])
        self.assertEqual(caught.exception.code, ErrorCode.ROUNDTRIP_FAILED)
        self.assertTrue(preview.blocking)
        self.assertEqual(preview.error["code"], ErrorCode.ROUNDTRIP_FAILED)
        self.assertEqual(fake.received, [])


class TestConfiguration(unittest.TestCase):
    """Provider resolution and API key reading."""

    def test_without_providers(self):
        with self.assertRaises(prov.ProviderError) as caught:
            prov.resolve({"providers": []})
        self.assertEqual(caught.exception.code, ErrorCode.NO_PROVIDERS)
        self.assertIn("no providers", str(caught.exception))

    def test_resolve_and_validations(self):
        base = {"name": "p", "baseURL": "https://models.example.test/v1", "models": ["m1", "m2"]}
        target = prov.resolve({"providers": [base]})
        self.assertEqual((target.type, target.model, target.timeout), ("openai", "m1", 120.0))
        cases = (
            ({"providers": [dict(base, baseURL="http://models.example.test")]},
             ErrorCode.BASE_URL_REQUIRES_HTTPS),
            ({"providers": [dict(base, type="other")]}, ErrorCode.INVALID_PROVIDER_TYPE),
        )
        for config, code in cases:
            with self.assertRaises(prov.ProviderError) as caught:
                prov.resolve(config)
            self.assertEqual(caught.exception.code, code)
        with self.assertRaises(prov.ProviderError) as caught:
            prov.resolve({"providers": [base]}, "p", "m9")
        self.assertEqual(caught.exception.code, ErrorCode.MODEL_NOT_CONFIGURED)

    def test_api_key_from_the_key_store(self):
        with tempfile.TemporaryDirectory() as home:
            put_key(home, "my-prov", "another-key")
            self.assertEqual(prov.read_api_key(home, "my-prov"), "another-key")
            # The removed CODEVEIL_API_KEY_<NAME> variable is not a key source.
            with mock.patch.dict(os.environ, {"CODEVEIL_API_KEY_NOBODY": KEY}):
                with self.assertRaises(prov.ProviderError) as caught:
                    prov.read_api_key(home, "nobody")
            self.assertEqual(caught.exception.code, ErrorCode.API_KEY_MISSING)
            self.assertIn("API key is missing", str(caught.exception))
            with self.assertRaises(prov.ProviderError):
                prov.read_api_key(home, "../outside")


class TestApiSystem(unittest.TestCase):
    """The system message explains the rules only for the chat units."""

    # Any part of the Android resources line (it names only the types in the mapping).
    ANDROID_LINE = ("res_id_N", "res_string_N", "res_layout_N", "resIdN", "ResLayoutNBinding",
                    "Android resources")

    def check_clean(self, text):
        self.assertNotIn("{{", text)
        self.assertNotIn("}}", text)
        self.assertFalse(text.endswith(chr(10)))
        text.encode("ascii")

    @staticmethod
    def resource_mapping(*types):
        """A chat mapping where the obfuscation produced resource aliases
        (one per type; a layout and an id by default)."""
        from codeveil.core.mapping import Mapping

        mapping = Mapping()
        for res_type in types or ("layout", "id"):
            mapping.ensure_resource(res_type, "shop_" + res_type)
        return mapping

    def test_kotlin_only(self):
        text = load_api_system(["kotlin"])
        for expected in ("The code in this chat is Kotlin.", "(kotlin)", "File: Cls1.kt.",
                         "NEW_Name or NEW_Cls.kt", "STR_1",
                         "always tag every block with its language id"):
            self.assertIn(expected, text)
        for absent in ("Swift", "swift", "XML", "@+id/") + self.ANDROID_LINE:
            self.assertNotIn(absent, text)
        self.check_clean(text)

    def test_kotlin_without_resources_has_no_android_line(self):
        from codeveil.core.mapping import Mapping

        text = load_api_system(["kotlin"], mapping=Mapping())
        for absent in self.ANDROID_LINE:
            self.assertNotIn(absent, text)

    def test_kotlin_with_resources_has_the_android_line(self):
        text = load_api_system(["kotlin"], mapping=self.resource_mapping())
        self.assertIn("- Android resources appear as res_id_N and res_layout_N (in View Binding"
                      " they look like resIdN and ResLayoutNBinding).", text)
        self.assertEqual(text.count("res_id_N"), 1)
        self.assertNotIn("res_string_N", text)
        self.check_clean(text)

    def test_android_line_names_only_the_aliased_types(self):
        text = load_api_system(["kotlin"], mapping=self.resource_mapping("string", "drawable"))
        self.assertIn("- Android resources appear as res_string_N and res_drawable_N."
                      " Use them exactly as they are.", text)
        for absent in ("res_id_N", "res_layout_N", "View Binding"):
            self.assertNotIn(absent, text)

    def test_java_only_has_no_android_line(self):
        from codeveil.core.mapping import Mapping

        for mapping in (None, Mapping()):
            text = load_api_system(["java"], mapping=mapping)
            self.assertIn("The code in this chat is Java.", text)
            for absent in self.ANDROID_LINE:
                self.assertNotIn(absent, text)
        self.assertIn("res_id_N", load_api_system(["java"], mapping=self.resource_mapping("id")))

    def test_empty_chat_has_no_android_line(self):
        for mapping in (None, self.resource_mapping()):
            self.assertNotIn("res_id_N", load_api_system([], mapping=mapping))

    def test_swift_only(self):
        text = load_api_system(["swift"])
        for expected in ("The code in this chat is Swift.", "(swift)", "File: Cls1.swift.",
                         "NEW_Cls.swift", "STR_1"):
            self.assertIn(expected, text)
        for absent in ("Kotlin", "kotlin", "XML", "res_id_N", "@+id/", ".kt", "Android"):
            self.assertNotIn(absent, text)
        self.check_clean(text)

    def test_kotlin_and_android_xml(self):
        text = load_api_system(["kotlin", "xml/android"], mapping=self.resource_mapping())
        for expected in ("The code in this chat is Kotlin and XML (Android).", "(kotlin or xml)",
                         "File: Cls1.kt or File1.xml.",
                         "NEW_Name, NEW_Cls.kt or @+id/NEW_tv_notice", "res_id_N",
                         "res_layout_N", "resIdN", "ResLayoutNBinding"):
            self.assertIn(expected, text)
        # Kotlin (with resources) and the variant both declare it: sent once.
        self.assertEqual(text.count("Android resources"), 1)
        self.check_clean(text)

    def test_android_xml_without_resource_aliases_has_no_line(self):
        from codeveil.core.mapping import Mapping

        for mapping in (None, Mapping()):
            text = load_api_system(["kotlin", "xml/android"], mapping=mapping)
            self.assertIn("XML (Android)", text)
            for absent in self.ANDROID_LINE:
                self.assertNotIn(absent, text)

    def test_single_manifest_names_its_types_without_view_binding(self):
        # A manifest alone: @string and @mipmap references, no code.
        text = load_api_system(["xml/android"], mapping=self.resource_mapping("string", "mipmap"))
        self.assertIn("- Android resources appear as res_string_N and res_mipmap_N.", text)
        for absent in ("res_layout_N", "res_id_N", "View Binding", "ResLayoutNBinding"):
            self.assertNotIn(absent, text)

    def test_generic_xml_has_no_android_line(self):
        text = load_api_system(["xml"])
        self.assertIn("The code in this chat is XML.", text)
        self.assertIn("(xml)", text)
        for absent in ("Android", "res_id_N", "Kotlin"):
            self.assertNotIn(absent, text)
        self.check_clean(text)
        self.assertNotIn("res_id_N", load_api_system(["xml"], mapping=self.resource_mapping()))

    def test_units_are_sorted(self):
        text = load_api_system(["swift", "kotlin"])
        self.assertEqual(text, load_api_system(["kotlin", "swift"]))
        self.assertIn("The code in this chat is Kotlin and Swift.", text)
        self.assertIn("(kotlin or swift)", text)
        self.assertIn("File: Cls1.kt or Cls1.swift.", text)
        three = load_api_system(["xml", "swift", "kotlin", "kotlin"])
        self.assertIn("The code in this chat is Kotlin, Swift and XML.", three)

    def test_no_units_names_no_language(self):
        text = load_api_system([])
        self.assertEqual(text, load_api_system())
        self.assertIn("This chat has no code yet.", text)
        self.assertIn("always tag every block with its language id, even", text)
        self.assertIn("File: File1.", text)
        self.assertIn("for example NEW_Name.", text)
        for language in languages.all_languages():
            self.assertNotIn(language.id, text.lower().replace("language id", ""))
        for absent in ("Kotlin", "Swift", "XML", "Java", "Groovy", "res_id_N", "()"):
            self.assertNotIn(absent, text)
        self.check_clean(text)

    def test_unknown_units_are_skipped(self):
        self.assertEqual(load_api_system(["cobol", "kotlin/nope"]), load_api_system(["kotlin"]))

    def test_spanish_default_is_spanish(self):
        from codeveil.i18n import load_language

        spanish = load_language("es")
        text = load_api_system(["kotlin", "xml/android"], "es",
                               mapping=self.resource_mapping("string"))
        names = spanish.t("prompt.listAnd", {"items": "Kotlin", "last": "XML (Android)"})
        tags = spanish.t("prompt.listOr", {"items": "kotlin", "last": "xml"})
        for expected in (spanish.t("prompt.languagesSome", {"list": names}), " (%s)" % tags,
                         spanish.t("prompt.extra.androidResources", {"list": "res_string_N"}),
                         spanish.raw("prompt.systemApi").split("{{")[0]):
            self.assertIn(expected, text)
        for absent in ("The code in this chat", "Android resources", " and ", " or ", "{{"):
            self.assertNotIn(absent, text)
        self.assertIn(spanish.t("prompt.languagesNone"), load_api_system([], "es"))

    def test_fallback_has_the_gaps(self):
        for gap in ("{{LANGUAGES}}", "{{TAGS}}", "{{EXAMPLE}}", "{{EXTRA}}",
                    "{{FILE_EXAMPLE}}"):
            self.assertIn(gap, SYSTEM_API_FALLBACK)
        SYSTEM_API_FALLBACK.encode("ascii")

    def test_fallback_filled_per_units(self):
        with mock.patch("codeveil.i18n.catalog.Catalog.raw", return_value=None):
            mixed = load_api_system(["kotlin", "xml/android"])
            swift = load_api_system(["swift"])
            empty = load_api_system([])
        self.assertIn("The code in this chat is kotlin and xml (android).", mixed)
        self.assertIn("(kotlin or xml)", mixed)
        self.assertIn("(swift)", swift)
        self.assertNotIn("xml", swift)
        self.assertIn("This chat has no code yet.", empty)
        self.assertNotIn("{{", mixed + swift + empty)

    def test_preview_uses_the_chat_units(self):
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("t", "goal", [])
            preview = preview_turn_api(chat, "review", [Fragment("A.swift", "struct A {}")])
        self.assertTrue(preview.ok, preview.error)
        self.assertIn("The code in this chat is Swift.", preview.text)
        self.assertNotIn("Kotlin", preview.text)

    def test_preview_names_every_unit_of_the_chat(self):
        layout = ('<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android">'
                  '<TextView android:id="@+id/title_view"/></LinearLayout>')
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("t", "goal", [])
            preview = preview_turn_api(chat, "review", [
                Fragment("Shop.kt", "class Shop"), Fragment("activity_shop.xml", layout)])
        self.assertTrue(preview.ok, preview.error)
        self.assertIn("The code in this chat is Kotlin and XML (Android).", preview.system)
        self.assertIn("res_id_N", preview.system)

    def test_preview_android_line_follows_resource_aliases(self):
        plain = "class Shop {\n    fun total(): Int = 1\n}"
        uses_r = ("class ShopActivity : Activity() {\n"
                  "    fun onCreate() {\n"
                  "        setContentView(R.layout.activity_shop)\n"
                  "        val title = findViewById<TextView>(R.id.title_view)\n"
                  "    }\n}")
        java = "public class Shop {\n    int total() { return 1; }\n}"
        cases = (([Fragment("Shop.kt", plain)], False),
                 ([Fragment("ShopActivity.kt", uses_r)], True),
                 ([Fragment("Shop.java", java)], False))
        for fragments, expected in cases:
            with tempfile.TemporaryDirectory() as home:
                chat = ChatStore(home).create("t", "goal", [])
                preview = preview_turn_api(chat, "review", fragments)
            self.assertTrue(preview.ok, preview.error)
            self.assertEqual("res_id_N" in preview.system, expected, fragments[0].filename)


    def test_preview_of_a_manifest_names_only_its_resource_types(self):
        manifest = ('<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
                    '  <application android:label="@string/app_name"'
                    ' android:icon="@mipmap/ic_launcher">\n'
                    '    <activity android:name=".ShopActivity"/>\n'
                    '  </application>\n</manifest>\n')
        with tempfile.TemporaryDirectory() as home:
            chat = ChatStore(home).create("t", "goal", [])
            preview = preview_turn_api(chat, "review", [Fragment("AndroidManifest.xml", manifest)])
        self.assertTrue(preview.ok, preview.error)
        line = [x for x in preview.system.splitlines() if "Android resources" in x]
        self.assertEqual(len(line), 1, preview.system)
        self.assertIn("res_string_N", line[0])
        for absent in ("res_layout_N", "res_id_N", "View Binding"):
            self.assertNotIn(absent, line[0])


class TestResponse(unittest.TestCase):
    """Splitting the free response into text and blocks."""

    def test_split_segments(self):
        text = "hello\n```kotlin Cls1.kt\nval x = 1\n```\nend\n~~~\nunclosed"
        segments = split_segments(text)
        self.assertEqual([s["type"] for s in segments], ["text", "code", "text", "code"])
        self.assertEqual(segments[1]["name"], "Cls1.kt")
        self.assertEqual(segments[1]["lang"], "kotlin")
        self.assertEqual(segments[3]["code"], "unclosed")

    def test_file_line(self):
        text = "File of tests below\n\n**File:** `Cls2.kt`\n```kotlin\nval y = 2\n```"
        segments = split_segments(text)
        self.assertEqual(segments[0], {"type": "text", "text": "File of tests below"})
        self.assertEqual(segments[1]["name"], "Cls2.kt")
        nameless = split_segments("File of tests\n```\nx\n```")
        self.assertEqual(nameless[1]["name"], "")

    def test_golden_example(self):
        """The restored text field matches exactly."""
        from test_obfuscate import build_doc

        from codeveil.core.obfuscate import obfuscate
        from codeveil.core.textproc import Options

        mapping = obfuscate(build_doc(), Options()).mapping
        response = (
            "To propagate the language parameter we need to touch `fn1` in Cls1 and `fn2` in Cls2.\n"
            "\n"
            "In Cls1.kt:\n"
            "\n"
            "```kotlin\n"
            "fun fn1(prop2: String, NEW_language: String): List<Cls3> {\n"
            '    println("STR_1")\n'
            "    return prop1.fn2(prop2, NEW_language)\n"
            "}\n"
            "```\n"
            "\n"
            "In Cls2.kt:\n"
            "\n"
            "```kotlin\n"
            'fun fn2(@Query("STR_3") prop2: String, @Query("language") NEW_language: String): List<Cls3>\n'
            "```\n"
            "\n"
            "If you want, send me the fields of Cls3.\n"
        )
        expected = (
            "To propagate the language parameter we need to touch `searchBooks` in BookRepository "
            "and `search` in BookApi.\n"
            "\n"
            "In BookRepository.kt:\n"
            "\n"
            "```kotlin\n"
            "fun searchBooks(title: String, NEW_language: String): List<Book> {\n"
            '    println("hello searching $title")\n'
            "    return api.search(title, NEW_language)\n"
            "}\n"
            "```\n"
            "\n"
            "In BookApi.kt:\n"
            "\n"
            "```kotlin\n"
            'fun search(@Query("title") title: String, @Query("language") NEW_language: String): List<Book>\n'
            "```\n"
            "\n"
            "If you want, send me the fields of Book."
        )
        restored = restore_response(response, mapping)
        self.assertEqual(restored["text"], expected)
        self.assertEqual(restored["new_names"], {"NEW_language": 3})
        self.assertEqual(restored["warnings"], [])
        self.assertEqual([s["type"] for s in restored["segments"]],
                         ["text", "code", "text", "code", "text"])
        self.assertEqual({s["lang"] for s in restored["segments"] if s["type"] == "code"},
                         {"kotlin"})

    def test_restore_without_map(self):
        from codeveil.core.mapping import Mapping

        restored = restore_response("use NEW_x\n```\nval NEW_y = 2\n```", Mapping())
        self.assertEqual(restored["new_names"], {"NEW_x": 1, "NEW_y": 1})


if __name__ == "__main__":
    unittest.main()


class TestHistoryRoles(unittest.TestCase):
    def test_a_turn_of_unknown_role_is_never_sent(self):
        from types import SimpleNamespace

        from codeveil.chat import api
        from codeveil.chat.chats import Turn

        work = SimpleNamespace(turns=[Turn(1, "mensaje", "real words", "")])  # allow-spanish
        with self.assertRaises(ChatError):
            api._history(work, None, lambda text: text)
