"""Library packs turned on per chat by the imports of its sends.

Privacy rule: a library that the chat never imported stays off, so a user
class that happens to share a library name (Call, Database) is obfuscated.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_api import BaseApi  # noqa: E402

from codeveil import libraries, migrations  # noqa: E402
from codeveil.chat.api import preview_turn_api  # noqa: E402
from codeveil.chat.chats import Chat  # noqa: E402
from codeveil.chat.turns import Fragment, detect_packs  # noqa: E402
from codeveil.core.allowlist import Allowlist  # noqa: E402

USER_CALL = (
    "package com.shop.phone\n\n"
    "class Call(val number: String) {\n"
    "    fun dial(): Boolean = number.isNotEmpty()\n"
    "}\n"
)
RETROFIT_API = (
    "package com.shop.books\n\n"
    "import retrofit2.Call\n"
    "import retrofit2.http.GET\n\n"
    "interface BookApi {\n"
    '    @GET("books")\n'
    "    fun books(): Call<List<String>>\n"
    "}\n"
)
LATER_SNIPPET = (
    "class BookLoader(private val api: BookApi) {\n"
    "    fun load(): Call<List<String>> = api.books()\n"
    "}\n"
)


def sent_text(preview) -> str:
    return "\n".join(message["content"] for message in preview.messages)


class TestDetect(unittest.TestCase):
    def test_imports_turn_packs_on(self):
        found = detect_packs([Fragment("BookApi.kt", RETROFIT_API)])
        self.assertEqual(found, {"retrofit"})

    def test_star_import_and_java(self):
        code = "import io.reactivex.*;\nimport dagger.hilt.android.AndroidEntryPoint;\nclass A {}\n"
        self.assertEqual(detect_packs([Fragment("A.java", code)]), {"rxjava2", "dagger", "hilt"})

    def test_no_imports_no_packs(self):
        self.assertEqual(detect_packs([Fragment("Call.kt", USER_CALL)]), set())

    def test_imports_in_comments_and_strings_are_ignored(self):
        code = '// import retrofit2.Call\nval s = "import retrofit2.Call"\n'
        self.assertEqual(detect_packs([Fragment("A.kt", code)]), set())

    def test_unknown_extension_is_skipped(self):
        self.assertEqual(detect_packs([Fragment("notes.txt", "import retrofit2.Call")]), set())

    def test_allowlist_without_packs(self):
        allow = Allowlist.load_default(active_units=("kotlin",), active_packs=frozenset())
        self.assertIsNone(allow.category_of("Call"))
        self.assertFalse(allow.keeps_package("retrofit2.http"))
        on = Allowlist.load_default(active_units=("kotlin",), active_packs=frozenset({"retrofit"}))
        self.assertEqual(on.category_of("Call"), "libs")
        self.assertTrue(on.keeps_package("retrofit2.http"))
        self.assertIsNone(on.category_of("Dao"))


class TestChatPacks(BaseApi):
    def test_user_class_named_like_a_library_is_obfuscated(self):
        preview = preview_turn_api(self.chat, "check", [Fragment("Call.kt", USER_CALL)])
        self.assertTrue(preview.ok, preview.error)
        self.assertNotIn("class Call", sent_text(preview))
        self.assertEqual(self.chat.library_packs, [])

    def test_import_keeps_library_names(self):
        preview = preview_turn_api(self.chat, "check", [Fragment("BookApi.kt", RETROFIT_API)])
        self.assertTrue(preview.ok, preview.error)
        text = sent_text(preview)
        self.assertIn("import retrofit2.Call", text)
        self.assertIn("Call<", text)
        # A preview never changes the chat.
        self.assertEqual(self.chat.library_packs, [])

    def test_send_stores_packs_for_later_snippets(self):
        fake = self.provider()
        result = self.send(fake, fragments=[Fragment("BookApi.kt", RETROFIT_API)])
        self.assertTrue(result.ok, result.error)
        self.assertEqual(self.chat.library_packs, ["retrofit"])
        self.assertEqual(json.loads(self.chat_json())["library_packs"], ["retrofit"])
        reloaded = self.store.load(self.chat.id)
        preview = preview_turn_api(reloaded, "and this", [Fragment("BookLoader.kt", LATER_SNIPPET)])
        self.assertTrue(preview.ok, preview.error)
        self.assertIn("Call<", sent_text(preview))



ANDROID_APP = (
    "package com.shop.books\n\n"
    "import android.content.Context\n"
    "import android.widget.ImageView\n"
    "import androidx.lifecycle.ViewModel\n"
    "import androidx.lifecycle.viewModelScope\n"
    "import androidx.work.OneTimeWorkRequestBuilder\n"
    "import androidx.work.WorkManager\n"
    "import coil.load\n"
    "import com.google.gson.Gson\n"
    "import com.squareup.picasso.Picasso\n"
    "import okhttp3.OkHttpClient\n"
    "import retrofit2.Retrofit\n"
    "import retrofit2.converter.gson.GsonConverterFactory\n\n"
    "class ShelfViewModel(private val context: Context) : ViewModel() {\n"
    "    private val shelfClient = OkHttpClient.Builder().addInterceptor { it.proceed(it.request()) }.build()\n"
    "    private val shelfApi = Retrofit.Builder()\n"
    '        .baseUrl("https://books.example.com/")\n'
    "        .client(shelfClient)\n"
    "        .addConverterFactory(GsonConverterFactory.create())\n"
    "        .build()\n"
    "        .create(ShelfService::class.java)\n\n"
    "    fun refreshShelf(cover: ImageView, thumb: ImageView, shelf: Shelf) {\n"
    "        val shelfJson = Gson().toJson(shelf)\n"
    "        WorkManager.getInstance(context).enqueue(OneTimeWorkRequestBuilder<ShelfSyncWorker>().build())\n"
    "        Picasso.get().load(shelf.coverUrl).into(cover)\n"
    "        thumb.load(shelf.coverUrl) { crossfade(true) }\n"
    "    }\n"
    "}\n"
)


class TestAndroidPacks(BaseApi):
    """Members of the common Android libraries stay once their imports are seen."""

    def test_library_members_stay_and_project_names_do_not(self):
        preview = preview_turn_api(self.chat, "check", [Fragment("ShelfViewModel.kt", ANDROID_APP)])
        self.assertTrue(preview.ok, preview.error)
        text = sent_text(preview)
        for kept in ("Retrofit.Builder()", ".baseUrl(", ".client(", ".addConverterFactory(",
                     "GsonConverterFactory.create()", "::class.java", "Gson().toJson(",
                     "OkHttpClient.Builder().addInterceptor", "WorkManager.getInstance(",
                     ".enqueue(OneTimeWorkRequestBuilder<", "Picasso.get().load(", ".into(",
                     "crossfade(true)"):
            self.assertIn(kept, text)
        for hidden in ("ShelfViewModel", "ShelfService", "refreshShelf", "shelfClient",
                       "ShelfSyncWorker", "com.shop"):
            self.assertNotIn(hidden, text)

    def test_detects_the_new_packs(self):
        found = detect_packs([Fragment("ShelfViewModel.kt", ANDROID_APP)])
        self.assertTrue({"lifecycle", "workmanager", "coil", "gson", "picasso", "okhttp",
                         "retrofit"} <= found, found)

class TestOldChats(unittest.TestCase):
    def test_version_1_chat_gets_every_builtin_pack(self):
        from test_chats import build_chat

        data = json.loads(build_chat().to_json())
        data["version"] = 1
        data.pop("library_packs", None)
        chat = Chat.from_json(json.dumps(data))
        self.assertEqual(chat.library_packs,
                         sorted(pack.id for pack in libraries.builtin_packs()))
        self.assertEqual(json.loads(chat.to_json())["version"], migrations.CHAT.current)

    def test_new_chat_has_no_packs(self):
        from test_chats import build_chat

        self.assertNotIn("library_packs", json.loads(build_chat().to_json()))


if __name__ == "__main__":
    unittest.main()
