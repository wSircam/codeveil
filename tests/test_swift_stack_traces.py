"""Swift stack traces pasted in the message: crash report frames, lldb
`bt`, the Swift runtime backtracer, Fatal error lines and the crash report
header. Apple frames stay as written; the app's module, types, methods,
labels, files and folders get aliases; addresses and line numbers stay.
Synthetic names only."""

from __future__ import annotations

import unittest

from codeveil.core.allowlist import Allowlist
from codeveil.core.mapping import Mapping
from codeveil.core.restore import restore_prose
from codeveil.core.textproc import Options, Report, transform_prose

TRACE = (
    'The app crashes when I open a shelf:\n'
    'Process:               Bookshelf [812]\n'
    'Path:                  /private/var/containers/Bundle/Application/1A2B/Bookshelf.app/Bookshelf\n'
    'Identifier:            com.quillmark.bookshelf\n'
    '\n'
    'Thread 0 Crashed:\n'
    '0   libswiftCore.dylib            0x00000001a1b2c3d4 Swift._assertionFailure(_:_:file:line:flags:) + 264\n'
    '1   Bookshelf                     0x0000000102f1c3a0 closure #1 in ShelfStore.loadShelf(named:) + 52 (ShelfStore.swift:42)\n'
    '2   Bookshelf                     0x0000000102f1c111 ReadingStats.pagesLeft.getter + 12 (ReadingStats.swift:17)\n'
    '3   SwiftUI                       0x00000001b2c3d4e5 ViewGraph.updateOutputs() + 120\n'
    '4   Bookshelf                     0x0000000102f14000 $s9Bookshelf10ShelfStoreC4loadyyF + 20\n'
    '\n'
    'Binary Images:\n'
    '0x102f14000 - 0x102f2ffff Bookshelf arm64  <0a1b2c> /private/var/containers/Bundle/Application/1A2B/Bookshelf.app/Bookshelf\n'
    '\n'
    'Bookshelf/Stores/ShelfStore.swift:42: Fatal error: Unexpectedly found nil while unwrapping an Optional value\n'
    'Fatal error: Index out of range: file /Users/jdoe/dev/Bookshelf/Sources/ReadingStats.swift, line 17\n'
    '  * frame #0: 0x0000000100003f20 Bookshelf`ShelfStore.loadShelf(named:) at ShelfStore.swift:42:9\n'
    '    frame #1: 0x00000001a1b2c3d4 libswiftCore.dylib`Swift._assertionFailure(_:_:file:line:flags:) + 264\n'
    '1      0x0000000100003f20 ShelfStore.loadShelf(named:) + 52 in Bookshelf at /Users/jdoe/dev/Bookshelf/ShelfStore.swift:42:9\n'
    '2      0x00000001a1b2c3d4 closure #1 in static Foundation.Data.init() + 10 in Foundation\n'
)
SECRETS = ("Bookshelf", "bookshelf", "quillmark", "ShelfStore", "loadShelf", "named",
           "ReadingStats", "pagesLeft", "Stores", "jdoe")


class TestSwiftStackTraces(unittest.TestCase):

    def transform(self, text):
        mapping = Mapping()
        out = transform_prose(text, mapping, Allowlist.load_default(), Options(), Report())
        return out, mapping

    def test_apple_frames_stay(self):
        out, _ = self.transform(TRACE)
        for kept in (
                "libswiftCore.dylib            0x00000001a1b2c3d4 Swift._assertionFailure(_:_:file:line:flags:) + 264",
                "SwiftUI                       0x00000001b2c3d4e5 ViewGraph.updateOutputs() + 120",
                "libswiftCore.dylib`Swift._assertionFailure(_:_:file:line:flags:) + 264",
                "closure #1 in static Foundation.Data.init() + 10 in Foundation",
                "Fatal error: Unexpectedly found nil while unwrapping an Optional value",
                "Fatal error: Index out of range: file /Users/"):
            self.assertIn(kept, out)

    def test_app_names_get_aliases_and_numbers_stay(self):
        out, mapping = self.transform(TRACE)
        for secret in SECRETS:
            self.assertNotIn(secret, out)
        module = mapping.alias_of("Bookshelf")
        store = mapping.alias_of("ShelfStore")
        load = mapping.alias_of("loadShelf")
        self.assertIn("%s                     0x0000000102f1c3a0 closure #1 in %s.%s(" % (module, store, load), out)
        self.assertIn("+ 52 (%s.swift:42)" % store, out)
        self.assertIn("frame #0: 0x0000000100003f20 %s`%s.%s(" % (module, store, load), out)
        self.assertIn(":42:9", out)
        self.assertIn("Identifier:            com.", out)
        self.assertIn("/private/var/containers/Bundle/Application/", out)

    def test_round_trip(self):
        out, mapping = self.transform(TRACE)
        self.assertEqual(restore_prose(out, mapping).text, TRACE)

    def test_plain_prose_is_not_a_header_or_frame(self):
        text = "Path: see the notes below.\nI tried 2 times and it failed.\n"
        out, _ = self.transform(text)
        self.assertEqual(out, text)

    def test_registered(self):
        from codeveil.core.traces import FORMATS
        self.assertEqual([f.name for f in FORMATS][:2], ["swift", "jvm"])


if __name__ == "__main__":
    unittest.main()
