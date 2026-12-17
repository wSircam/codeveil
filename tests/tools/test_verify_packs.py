"""The pack verifiers (tools/verify_packs.py, tools/verify_swift_packs.py):
the offline part that reads declarations out of library sources."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from repo_paths import REPO_ROOT

ROOT = REPO_ROOT


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "tools", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


JAVA = """package com.example.net;

public final class Reply<T> {
  public static final int LIMIT = 3;
  public @Nullable Body errorBody() { return null; }
  public boolean isOk() { return true; }
  public Lifecycle getLifecycle() { return lifecycle; }
  void helper() { return compute(); }
  enum Mode {
    FAST,
    SLOW
  }
}
"""

KOTLIN = """@file:JvmName("Shortcuts")
package com.example.net

fun interface Listener { fun onEvent(value: Int) }
inline fun <reified T> Reply<T>.awaitBody(): T = TODO()
val Reply<*>.size: Int get() = 0
object Registry
"""

SWIFT = """public struct Gauge {
  public init(level: Int, label name: String)
  public func record(_ value: Double, unit: String)
  public var reading: Double { get }
}
public enum Mode { case fast, slow }
"""

HEADER = """@interface XYZProbe : NSObject
- (void)startWithTimeout:(double)timeout;
- (void)measureBlock:(void (^)(void))block;
- (void)appendString:(NSString *)text;
@property (readonly) BOOL isRunning;
@property (getter=isPaused) BOOL paused;
- (void)waitForProbes:(NSArray *)probes timeout:(double)seconds NS_SWIFT_NAME(wait(for:timeout:));
@end
#define XYZAssertReady(probe) do {} while (0)
"""


class TestJvmDeclarations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool("verify_packs")

    def test_java_and_kotlin_declarations(self):
        names = self.tool.declared_names([("Reply.java", JAVA), ("Extensions.kt", KOTLIN)])
        for name in ("Reply", "LIMIT", "errorBody", "isOk", "getLifecycle", "helper", "Mode",
                     "FAST", "Shortcuts", "Listener", "onEvent", "awaitBody", "size", "Registry"):
            with self.subTest(name):
                self.assertIn(name, names)
        # A call is not a declaration.
        self.assertNotIn("compute", names)
        # "fun interface" declares Listener, not a function called interface.
        self.assertNotIn("interface", names)

    def test_kotlin_property_over_java_getter(self):
        declared = {"getLifecycle", "isOk", "setTitle"}
        self.assertTrue(self.tool.has("lifecycle", declared))
        self.assertTrue(self.tool.has("ok", declared))
        self.assertTrue(self.tool.has("title", declared))
        self.assertFalse(self.tool.has("owner", declared))

    def test_stable_versions_only(self):
        for version in ("2.0.0-beta3", "1.1.0-alpha01", "3.0.0-RC1", "1.0-SNAPSHOT"):
            with self.subTest(version):
                self.assertTrue(self.tool.UNSTABLE_RE.search(version))
        self.assertIsNone(self.tool.UNSTABLE_RE.search("2.11.0"))
        self.assertEqual(self.tool.latest(["2.9.0", "2.11.0", "2.10.1"]), "2.11.0")

    def test_every_jvm_pack_has_an_artifact(self):
        from codeveil.languages import libraries
        jvm = {pack.id for pack in libraries.builtin_packs() if pack.ecosystem == "jvm"}
        self.assertEqual(jvm, set(self.tool.PACKS))


class TestSwiftDeclarations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool("verify_swift_packs")

    def test_swiftinterface_and_header(self):
        with tempfile.TemporaryDirectory() as folder:
            swift = os.path.join(folder, "Gauge.swiftinterface")
            header = os.path.join(folder, "XYZProbe.h")
            with open(swift, "w", encoding="utf-8") as handle:
                handle.write(SWIFT)
            with open(header, "w", encoding="utf-8") as handle:
                handle.write(HEADER)
            names = self.tool.declared_names([swift, header])
        self.assertNotIn("start", names)
        for name in ("Gauge", "level", "label", "record", "unit", "reading", "Mode", "fast",
                     "slow", "XYZProbe", "startWithTimeout", "isRunning", "XYZAssertReady", "isPaused", "wait",
                     "measure", "append"):
            with self.subTest(name):
                self.assertIn(name, names)

    def test_every_swift_pack_has_modules(self):
        from codeveil.languages import libraries
        swift = {pack.id for pack in libraries.builtin_packs() if pack.ecosystem == "swift"}
        self.assertEqual(swift, set(self.tool.MODULES))


if __name__ == "__main__":
    unittest.main()
