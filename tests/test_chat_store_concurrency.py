"""ChatStore under concurrent reads, saves and deletes.

Several threads hammer the same chat files for about a second: readers
must always see a whole chat or CHAT_NOT_FOUND (never a PermissionError,
a half-written file or a stray exception), listings must skip chats that
vanish mid-scan, and saves and deletes must not fail because another
thread has the file open (Windows refuses to replace or delete an open
file).
"""

from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest
from unittest import mock

from codeveil.chat import chats as chats_module
from codeveil.chat.chats import ChatError, ChatStore
from codeveil.errors import ErrorCode

DURATION = 1.0
N_CHATS = 3


class TestConcurrentStore(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = ChatStore(self._tmp.name)
        # A second store on the same home: the file locks are per process.
        self.other = ChatStore(self._tmp.name)
        self.chats = []
        for n in range(N_CHATS):
            chat = self.store.create("chat %d" % n, "goal " * 200)
            self.store.save(chat)
            self.chats.append(chat)
        self.errors = []
        self.stop = threading.Event()

    def _run(self, name, step):
        def loop():
            count = 0
            try:
                while not self.stop.is_set():
                    step(count)
                    count += 1
            except BaseException as error:  # recorded and reported by the test
                self.errors.append((name, repr(error)))
        return threading.Thread(target=loop, name=name, daemon=True)

    def test_concurrent_read_save_delete_list(self):
        ids = [chat.id for chat in self.chats]
        expected = {chat.id: chat.goal for chat in self.chats}

        def saver(index):
            def step(count):
                chat = self.chats[index].__class__.from_json(self.chats[index].to_json())
                chat.title = "chat %d v%d" % (index, count)
                self.store.save(chat)
            return step

        def reader(store):
            def step(count):
                chat_id = ids[count % len(ids)]
                try:
                    chat = store.load(chat_id)
                except ChatError as error:
                    if error.code != ErrorCode.CHAT_NOT_FOUND:
                        raise
                    return
                self.assertEqual(chat.goal, expected[chat_id])
            return step

        def lister(count):
            for item in self.other.list():
                self.assertIn(item["id"], ids)

        def deleter(count):
            # Deletes the last chat and saves it again, over and over.
            chat = self.chats[-1]
            try:
                self.other.delete(chat.id)
            except ChatError as error:
                if error.code != ErrorCode.CHAT_NOT_FOUND:
                    raise
            self.store.save(chat, touch=False)

        threads = [self._run("save-%d" % i, saver(i)) for i in range(N_CHATS)]
        threads += [self._run("read-a", reader(self.store)),
                    self._run("read-b", reader(self.other)),
                    self._run("list", lister),
                    self._run("delete", deleter)]
        for thread in threads:
            thread.start()
        time.sleep(DURATION)
        self.stop.set()
        for thread in threads:
            thread.join(5)
        self.assertEqual(self.errors, [])
        self.assertEqual(sorted(item["id"] for item in self.store.list()), sorted(ids))
        leftovers = [name for name in os.listdir(self.store.chats_dir)
                     if not name.endswith(".json")]
        self.assertEqual(leftovers, [])


class TestSharingRetry(unittest.TestCase):

    def test_transient_permission_error_is_retried_on_windows(self):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError("in use")
            return "done"

        with mock.patch.object(chats_module.os, "name", "nt"), \
                mock.patch.object(chats_module.time, "sleep"):
            self.assertEqual(chats_module.retry_sharing(flaky), "done")
        self.assertEqual(len(calls), 3)

    def test_persistent_permission_error_is_raised(self):
        def denied():
            raise PermissionError("denied")

        with mock.patch.object(chats_module.os, "name", "nt"), \
                mock.patch.object(chats_module.time, "sleep"):
            with self.assertRaises(PermissionError):
                chats_module.retry_sharing(denied)

    def test_no_retry_outside_windows(self):
        calls = []

        def denied():
            calls.append(1)
            raise PermissionError("denied")

        with mock.patch.object(chats_module.os, "name", "posix"):
            with self.assertRaises(PermissionError):
                chats_module.retry_sharing(denied)
        self.assertEqual(len(calls), 1)

    def test_delete_of_a_vanished_chat_is_not_found(self):
        with tempfile.TemporaryDirectory() as home:
            store = ChatStore(home)
            chat = store.create("t", "g")
            store.save(chat)
            path = store._chat_path(chat.id)
            real_remove = os.remove

            def vanish(target):
                real_remove(target)
                raise FileNotFoundError(target)

            with mock.patch.object(chats_module.os, "remove", vanish):
                with self.assertRaises(ChatError) as caught:
                    store.delete(chat.id)
            self.assertEqual(caught.exception.code, ErrorCode.CHAT_NOT_FOUND)
            self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
