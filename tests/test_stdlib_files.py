"""Tests for the kept stdlib, the consistent import and the file alias."""

from __future__ import annotations

import re
import unittest

from codeveil.core.mapping import Mapping
from codeveil.core.obfuscate import Block, InputDoc, obfuscate
from codeveil.core.restore import restore_filename
from codeveil.core.textproc import Options

CODE = """package com.game.unwitnessed.engine
import kotlinx.coroutines.*
import java.util.concurrent.atomic.AtomicBoolean
class LanternManager(private val maxCapacity: Float = 100f) {
    private var currentFuel: Float = maxCapacity
    private val isDraining = AtomicBoolean(false)
    private val listeners = mutableListOf<(Float) -> Unit>()
    fun addListener(listener: (Float) -> Unit) { listeners.add(listener) }
    fun removeListener(listener: (Float) -> Unit) { listeners.remove(listener) }
    fun startFuelDrain(drainRatePerSecond: Float) {
        if (isDraining.compareAndSet(false, true)) {
            GlobalScope.launch(Dispatchers.Default) {
                while (isDraining.get() && currentFuel > 0f) { delay(100); currentFuel -= drainRatePerSecond * 0.1f; notifyListeners(currentFuel) }
                isDraining.set(false)
            }
        }
    }
    private fun notifyListeners(fuel: Float) { for (listener in listeners) { listener.invoke(fuel) } }
    fun refuel(amount: Float) { currentFuel = (currentFuel + amount).coerceAtMost(maxCapacity); notifyListeners(currentFuel) }
}
fun updateLanternIntensity(currentLight: Float, targetLight: Float, deltaTime: Float, decayRate: Float): Float {
    val factor = (targetLight - currentLight) * (1f - Math.exp((-decayRate * deltaTime).toDouble())).toFloat()
    val result = currentLight + factor
    return if (result.isNaN() || result < 0f) 0f else result
}
"""

PROMPT = "Review LanternManager: it may throw ConcurrentModificationException."


def _obfuscate(blocks, mapping=None, prompt=PROMPT):
    doc = InputDoc(prompt, [Block(n, c) for n, c in blocks])
    return obfuscate(doc, Options(), mapping)


class TestKeptStdlib(unittest.TestCase):
    def setUp(self):
        self.res = _obfuscate([("LanternManager.kt", CODE)])
        self.code = self.res.doc.blocks[0].code

    def test_standard_names_stay(self):
        for name in ("add", "remove", "invoke", "compareAndSet", "coerceAtMost",
                       "isNaN", "get", "set", "delay", "launch"):
            self.assertRegex(self.code, r"\.%s\(|\b%s\(" % (name, name), name)
        self.assertIn("Math.exp(", self.code)
        self.assertIn("AtomicBoolean(false)", self.code)
        self.assertIn("ConcurrentModificationException", self.res.doc.prompt)

    def test_domain_names_are_obfuscated(self):
        for name in ("LanternManager", "currentFuel", "refuel", "addListener",
                       "removeListener", "startFuelDrain", "notifyListeners",
                       "updateLanternIntensity", "isDraining", "listeners"):
            self.assertNotIn(name, self.code, name)
        self.assertNotIn("LanternManager", self.res.doc.prompt)

    def test_stdlib_batch_in_the_allowlist(self):
        from codeveil.core.allowlist import Allowlist

        allow = Allowlist.load_default(active_units=("kotlin",))
        for name in ("addAll", "removeAll", "clear", "isFinite", "isInfinite",
                       "coerceIn", "getAndSet", "incrementAndGet",
                       "CopyOnWriteArrayList", "ConcurrentHashMap",
                       "IllegalStateException", "IllegalArgumentException",
                       "NullPointerException", "IndexOutOfBoundsException",
                       "Job", "SupervisorJob", "CoroutineScope", "StateFlow",
                       "MutableStateFlow", "asStateFlow", "collect", "runBlocking"):
            self.assertTrue(allow.keeps(name), name)
        for domain in ("Lantern", "Player", "Inventory", "Fuel", "score"):
            self.assertFalse(allow.keeps(domain), domain)


class TestConsistentImport(unittest.TestCase):
    def test_kept_import_leaves_the_usage_the_same(self):
        code = (
            "import java.util.concurrent.atomic.AtomicBoolean\n"
            "import com.google.gson.GsonBuilder\n"
            "class Foo { val a = AtomicBoolean(false); val g = GsonBuilder() }\n"
        )
        res = _obfuscate([("Foo.kt", code)], prompt="hello")
        output = res.doc.blocks[0].code
        self.assertIn("AtomicBoolean(false)", output)
        self.assertIn("GsonBuilder()", output)
        self.assertIn("import com.google.gson.GsonBuilder", output)

    def test_own_import_is_not_kept(self):
        code = "import com.game.Lantern\nclass Foo { val a = Lantern() }\n"
        output = _obfuscate([("Foo.kt", code)], prompt="x").doc.blocks[0].code
        self.assertNotIn("Lantern", output)

    def test_sensitive_term_wins_over_the_import(self):
        code = "import java.util.Secret\nclass Foo { val a = Secret() }\n"
        doc = InputDoc("x", [Block("Foo.kt", code)], terms=["Secret"])
        output = obfuscate(doc, Options()).doc.blocks[0].code
        self.assertNotIn("Secret()", output)


class TestFileAlias(unittest.TestCase):
    def test_file_without_a_same_name_class_uses_file(self):
        res = _obfuscate([("lanternManager.kt", CODE)])
        name = res.doc.blocks[0].filename
        self.assertRegex(name, r"^File\d+\.kt$")
        self.assertEqual(res.mapping.files["lanternManager.kt"], name)
        # It does not consume a symbol alias.
        self.assertNotIn("lanternManager", res.mapping.symbols)

    def test_file_with_a_same_name_class_reuses_the_class_alias(self):
        res = _obfuscate([("LanternManager.kt", CODE)])
        class_alias = res.mapping.symbols["LanternManager"]["alias"]
        self.assertEqual(res.doc.blocks[0].filename, class_alias + ".kt")
        self.assertRegex(res.doc.blocks[0].filename, r"^Cls\d+\.kt$")

    def test_two_files_without_a_class_get_different_file_aliases(self):
        res = _obfuscate([("a_utils.kt", "fun one() {}"), ("b_utils.kt", "fun two() {}")])
        names = [b.filename for b in res.doc.blocks]
        self.assertEqual(names, ["File1.kt", "File2.kt"])

    def test_restores_the_file_name(self):
        res = _obfuscate([("lanternManager.kt", CODE), ("LanternManager.kt", CODE)])
        for original, block in zip(("lanternManager.kt", "LanternManager.kt"),
                                   res.doc.blocks):
            self.assertEqual(restore_filename(block.filename, res.mapping), original)

    def test_old_map_keeps_the_stored_alias(self):
        # Map stored before the change: the file used a prop alias.
        old = Mapping()
        old.symbols["lanternManager"] = {"alias": "prop8", "kind": "prop"}
        old.counters["prop"] = 8
        old.files["lanternManager.kt"] = "prop8.kt"
        reloaded = Mapping.from_json(old.to_json())
        res = _obfuscate([("lanternManager.kt", CODE)], reloaded)
        self.assertEqual(res.doc.blocks[0].filename, "prop8.kt")
        self.assertEqual(restore_filename("prop8.kt", res.mapping), "lanternManager.kt")
        self.assertEqual(res.mapping.counters["File"], 0)

    def test_file_alias_does_not_clash_with_a_symbol_alias(self):
        res = _obfuscate([("util.kt", "fun one() {}\nval File1 = 3")])
        names = {e["alias"] for e in res.mapping.symbols.values()}
        self.assertNotIn(res.doc.blocks[0].filename[:-3], names)


RANGES_CODE = """import java.time.Clock
import java.time.Instant
class ShiftPlanner(private val clock: Clock) {
    fun slots(count: Int): List<Int> {
        val forward = (0 until count step 2).toList()
        val backward = (count downTo 1).toList()
        return forward + backward
    }
    fun ordered(shifts: List<Shift>): List<Shift> =
        shifts.sortedWith(compareBy<Shift> { it.start }.thenByDescending { it.length })
    fun late(shifts: List<Shift>): List<Shift> =
        shifts.filter { it.end < Instant.now() && it.start < clock.instant() }
}
"""


class TestKeptRangesAndComparators(unittest.TestCase):
    """Infix range functions, comparator builders and java.time factories
    are public API: veiling them (0 prop1 count) would hide the logic."""

    def test_names_stay(self):
        code = _obfuscate([("ShiftPlanner.kt", RANGES_CODE)]).doc.blocks[0].code
        self.assertIn("(0 until ", code)
        self.assertRegex(code, r" step 2\)")
        self.assertRegex(code, r" downTo 1\)")
        self.assertIn("compareBy<", code)
        self.assertIn(".thenByDescending {", code)
        self.assertIn("Instant.now()", code)
        self.assertRegex(code, r"\.instant\(\)")
        for name in ("ShiftPlanner", "slots", "forward", "backward", "ordered", "late"):
            self.assertNotIn(name, code, name)


if __name__ == "__main__":
    unittest.main()
