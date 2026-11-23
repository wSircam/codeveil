"""Tests de la stdlib conservada, el import coherente y el alias de archivo."""

from __future__ import annotations

import re
import unittest

from ofuscador.mapping import Mapping
from ofuscador.obfuscate import Block, InputDoc, obfuscate
from ofuscador.restore import restore_filename
from ofuscador.textproc import Options

CODIGO = """package com.game.unwitnessed.engine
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

PROMPT = "Revisa LanternManager: puede lanzar ConcurrentModificationException."


def _ofuscar(bloques, mapa=None, prompt=PROMPT):
    doc = InputDoc(prompt, [Block(n, c) for n, c in bloques])
    return obfuscate(doc, Options(), mapa)


class TestStdlibConservada(unittest.TestCase):
    def setUp(self):
        self.res = _ofuscar([("LanternManager.kt", CODIGO)])
        self.codigo = self.res.doc.blocks[0].code

    def test_nombres_estandar_quedan(self):
        for nombre in ("add", "remove", "invoke", "compareAndSet", "coerceAtMost",
                       "isNaN", "get", "set", "delay", "launch"):
            self.assertRegex(self.codigo, r"\.%s\(|\b%s\(" % (nombre, nombre), nombre)
        self.assertIn("Math.exp(", self.codigo)
        self.assertIn("AtomicBoolean(false)", self.codigo)
        self.assertIn("ConcurrentModificationException", self.res.doc.prompt)

    def test_nombres_de_dominio_se_ofuscan(self):
        for nombre in ("LanternManager", "currentFuel", "refuel", "addListener",
                       "removeListener", "startFuelDrain", "notifyListeners",
                       "updateLanternIntensity", "isDraining", "listeners"):
            self.assertNotIn(nombre, self.codigo, nombre)
        self.assertNotIn("LanternManager", self.res.doc.prompt)

    def test_tanda_de_stdlib_en_la_allowlist(self):
        from ofuscador.allowlist import Allowlist

        allow = Allowlist.load_default()
        for nombre in ("addAll", "removeAll", "clear", "isFinite", "isInfinite",
                       "coerceIn", "getAndSet", "incrementAndGet",
                       "CopyOnWriteArrayList", "ConcurrentHashMap",
                       "IllegalStateException", "IllegalArgumentException",
                       "NullPointerException", "IndexOutOfBoundsException",
                       "Job", "SupervisorJob", "CoroutineScope", "StateFlow",
                       "MutableStateFlow", "asStateFlow", "collect", "runBlocking"):
            self.assertTrue(allow.keeps(nombre), nombre)
        for dominio in ("Lantern", "Player", "Inventory", "Fuel", "score"):
            self.assertFalse(allow.keeps(dominio), dominio)


class TestImportCoherente(unittest.TestCase):
    def test_import_conservado_deja_el_uso_igual(self):
        codigo = (
            "import java.util.concurrent.atomic.AtomicBoolean\n"
            "import com.google.gson.GsonBuilder\n"
            "class Foo { val a = AtomicBoolean(false); val g = GsonBuilder() }\n"
        )
        res = _ofuscar([("Foo.kt", codigo)], prompt="hola")
        salida = res.doc.blocks[0].code
        self.assertIn("AtomicBoolean(false)", salida)
        self.assertIn("GsonBuilder()", salida)
        self.assertIn("import com.google.gson.GsonBuilder", salida)

    def test_import_propio_no_se_conserva(self):
        codigo = "import com.game.Lantern\nclass Foo { val a = Lantern() }\n"
        salida = _ofuscar([("Foo.kt", codigo)], prompt="x").doc.blocks[0].code
        self.assertNotIn("Lantern", salida)

    def test_termino_sensible_gana_al_import(self):
        codigo = "import java.util.Secreto\nclass Foo { val a = Secreto() }\n"
        doc = InputDoc("x", [Block("Foo.kt", codigo)], terms=["Secreto"])
        salida = obfuscate(doc, Options()).doc.blocks[0].code
        self.assertNotIn("Secreto()", salida)


class TestAliasDeArchivo(unittest.TestCase):
    def test_archivo_sin_clase_homonima_usa_file(self):
        res = _ofuscar([("lanternManager.kt", CODIGO)])
        nombre = res.doc.blocks[0].filename
        self.assertRegex(nombre, r"^File\d+\.kt$")
        self.assertEqual(res.mapping.files["lanternManager.kt"], nombre)
        # No consume un alias de simbolo.
        self.assertNotIn("lanternManager", res.mapping.symbols)

    def test_archivo_con_clase_homonima_reusa_alias_de_clase(self):
        res = _ofuscar([("LanternManager.kt", CODIGO)])
        alias_clase = res.mapping.symbols["LanternManager"]["alias"]
        self.assertEqual(res.doc.blocks[0].filename, alias_clase + ".kt")
        self.assertRegex(res.doc.blocks[0].filename, r"^Cls\d+\.kt$")

    def test_dos_archivos_sin_clase_tienen_file_distintos(self):
        res = _ofuscar([("a_utils.kt", "fun uno() {}"), ("b_utils.kt", "fun dos() {}")])
        nombres = [b.filename for b in res.doc.blocks]
        self.assertEqual(nombres, ["File1.kt", "File2.kt"])

    def test_restaura_nombre_de_archivo(self):
        res = _ofuscar([("lanternManager.kt", CODIGO), ("LanternManager.kt", CODIGO)])
        for original, bloque in zip(("lanternManager.kt", "LanternManager.kt"),
                                    res.doc.blocks):
            self.assertEqual(restore_filename(bloque.filename, res.mapping), original)

    def test_mapa_viejo_conserva_alias_guardado(self):
        # Mapa guardado antes del cambio: el archivo usaba un alias prop.
        viejo = Mapping()
        viejo.symbols["lanternManager"] = {"alias": "prop8", "kind": "prop"}
        viejo.counters["prop"] = 8
        viejo.files["lanternManager.kt"] = "prop8.kt"
        recargado = Mapping.from_json(viejo.to_json())
        res = _ofuscar([("lanternManager.kt", CODIGO)], recargado)
        self.assertEqual(res.doc.blocks[0].filename, "prop8.kt")
        self.assertEqual(restore_filename("prop8.kt", res.mapping), "lanternManager.kt")
        self.assertEqual(res.mapping.counters["File"], 0)

    def test_alias_file_no_choca_con_alias_de_simbolo(self):
        res = _ofuscar([("util.kt", "fun uno() {}\nval File1 = 3")])
        nombres = {e["alias"] for e in res.mapping.symbols.values()}
        self.assertNotIn(res.doc.blocks[0].filename[:-3], nombres)


if __name__ == "__main__":
    unittest.main()
