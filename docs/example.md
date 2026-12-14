# Example: a real round trip

This page shows two complete exchanges with a real model, GLM-5.3-Flash, run through codeveil's
own send pipeline in December 2026. The code is invented for the example. Every request and answer
below is the exact text of the run: nothing was edited by hand.

## 1. The code

Two files are sent together. `DispatchPlanner.planRoutes` sorts the pallets that are ready and
hands them to `LoadSplitter.split`, in the other file, to fill the trucks.

```kotlin
import java.time.Instant

class DispatchPlanner(private val fleet: FleetGateway) {
    // North warehouse pallets ship first; a truck carries at most 12 pallets
    fun planRoutes(pallets: List<PalletOrder>, now: Instant): List<TruckLoad> {
        val queue = pallets
            .filter { it.readyAt <= now }
            .sortedBy { it.readyAt }
            .sortedBy { it.warehouse != "NORTH" }
        return LoadSplitter.split(queue, MAX_PALLETS_PER_TRUCK)
            .map { batch -> TruckLoad(fleet.reserveTruck(), batch) }
    }

    companion object {
        const val MAX_PALLETS_PER_TRUCK = 12
    }
}
```

```kotlin
object LoadSplitter {
    // Splits the queue into consecutive loads of at most `capacity` items
    fun <T> split(items: List<T>, capacity: Int): List<List<T>> {
        val loads = mutableListOf<List<T>>()
        var start = 0
        while (start + capacity <= items.size) {
            loads += items.subList(start, start + capacity)
            start += capacity
        }
        return loads
    }
}
```

The bug is in `split`: the loop only emits full loads, so when the queue does not divide evenly by
12 the last pallets are dropped. The symptom shows up in `planRoutes`, one file away.

## 2. Run A: a message that describes the business

> Every morning some pallets from the north warehouse are never assigned to a truck. A truck 
> carries 12 pallets and north warehouse pallets must ship first. Why does `planRoutes` lose them? 
> Return the fixed function.

### What the model receives

The user message exactly as it was sent. Both files share one alias map: `LoadSplitter` is `Cls5`
in the file that declares it and in the file that calls it. `planRoutes`, written between
backticks in the message, became `fn1` there too. Both comments were removed.

````text
Every morning some pallets from the north warehouse are never assigned to a truck. A truck carries 12 pallets and north warehouse pallets must ship first. Why does `fn1` lose them? Return the fixed function.

File: Cls1.kt
```kotlin
import java.time.Instant

class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: List<Cls3>, prop3: Instant): List<Cls4> {
        val prop4 = prop2
            .filter { it.prop5 <= prop3 }
            .sortedBy { it.prop5 }
            .sortedBy { it.prop6 != "STR_1" }
        return Cls5.split(prop4, CONST_1)
            .map { prop7 -> Cls4(prop1.fn2(), prop7) }
    }

    companion object {
        const val CONST_1 = 12
    }
}

```

File: Cls5.kt
```kotlin
object Cls5 {
    fun <T> split(items: List<T>, prop8: Int): List<List<T>> {
        val prop9 = mutableListOf<List<T>>()
        var start = 0
        while (start + prop8 <= items.size) {
            prop9 += items.subList(start, start + prop8)
            start += prop8
        }
        return prop9
    }
}

```
````

The message itself went as written: "north warehouse", "12 pallets" and "must ship first" are your
words, not code, so codeveil does not change them. The leak report warned that the words
"pallets" and "warehouse" match identifiers of the code (`pallets`, `warehouse`), which the code
itself had veiled. `split`, `items` and `start` stay readable because they are common Kotlin
words on the allowlist.

### What the model answers

````text
## Why pallets are lost

The bug is not in the sorting — `sortedBy` is stable in Kotlin, so the second sort correctly puts the north warehouse (`"STR_1"`) pallets first while keeping their original time order inside each group.

The pallets are lost in `Cls5.split`. Its loop condition is:

```kotlin
while (start + prop8 <= items.size)
```

This only emits **complete** chunks of exactly `CONST_1` (12) pallets. If the morning's list ends with, say, 7 pallets, `start + 12 > items.size` is true, the loop stops, and those 7 pallets are silently dropped — they never become a `Cls4` (truck).

## Fix

Let the last chunk be smaller than the truck capacity instead of discarding it:

File: Cls5.kt
```kotlin
object Cls5 {
    fun <T> split(items: List<T>, prop8: Int): List<List<T>> {
        val prop9 = mutableListOf<List<T>>()
        var start = 0
        while (start < items.size) {
            val end = minOf(start + prop8, items.size)
            prop9 += items.subList(start, end)
            start = end
        }
        return prop9
    }
}
```

`fn1` itself needs no changes — with the fixed `split`, the leftovers form one final (partial) truck, and because north warehouse pallets are sorted ahead of the rest, they are always placed on the earliest trucks and never remain unassigned.

File: Cls1.kt
```kotlin
import java.time.Instant

class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: List<Cls3>, prop3: Instant): List<Cls4> {
        val prop4 = prop2
            .filter { it.prop5 <= prop3 }
            .sortedBy { it.prop5 }
            .sortedBy { it.prop6 != "STR_1" }
        return Cls5.split(prop4, CONST_1)
            .map { prop7 -> Cls4(prop1.fn2(), prop7) }
    }

    companion object {
        const val CONST_1 = 12
    }
}
```
````

### What you see

````text
## Why pallets are lost

The bug is not in the sorting — `sortedBy` is stable in Kotlin, so the second sort correctly puts the north warehouse (`"NORTH"`) pallets first while keeping their original time order inside each group.

The pallets are lost in `LoadSplitter.split`. Its loop condition is:

```kotlin
while (start + capacity <= items.size)
```

This only emits **complete** chunks of exactly `MAX_PALLETS_PER_TRUCK` (12) pallets. If the morning's list ends with, say, 7 pallets, `start + 12 > items.size` is true, the loop stops, and those 7 pallets are silently dropped — they never become a `TruckLoad` (truck).

## Fix

Let the last chunk be smaller than the truck capacity instead of discarding it:

```kotlin
object LoadSplitter {
    fun <T> split(items: List<T>, capacity: Int): List<List<T>> {
        val loads = mutableListOf<List<T>>()
        var start = 0
        while (start < items.size) {
            val end = minOf(start + capacity, items.size)
            loads += items.subList(start, end)
            start = end
        }
        return loads
    }
}
```

`planRoutes` itself needs no changes — with the fixed `split`, the leftovers form one final (partial) truck, and because north warehouse pallets are sorted ahead of the rest, they are always placed on the earliest trucks and never remain unassigned.

```kotlin
import java.time.Instant

class DispatchPlanner(private val fleet: FleetGateway) {
    fun planRoutes(pallets: List<PalletOrder>, now: Instant): List<TruckLoad> {
        val queue = pallets
            .filter { it.readyAt <= now }
            .sortedBy { it.readyAt }
            .sortedBy { it.warehouse != "NORTH" }
        return LoadSplitter.split(queue, MAX_PALLETS_PER_TRUCK)
            .map { batch -> TruckLoad(fleet.reserveTruck(), batch) }
    }

    companion object {
        const val MAX_PALLETS_PER_TRUCK = 12
    }
}
```
````

## 3. Run B: a generic message

The same code, with a message that describes the symptom without the business rules:

> Some items that pass the filter in `planRoutes` never end up in any of the returned groups. Find 
> the bug and return the fixed function.

The code part of the request is identical to Run A. The message as sent:

```text
Some items that pass the filter in `fn1` never end up in any of the returned groups. Find the bug and return the fixed function.
```

This time the leak report had no word warnings. The model still found the bug:

````text
The bug is in `Cls5.split`: the `while` loop only adds chunks of full size `prop8`, so the trailing remainder — the last `items.size % prop8` items — is silently dropped. Any filtered item that doesn't fit into a complete chunk of 12 (`CONST_1`) never makes it into a group.

The fix is to append the final partial chunk after the loop:

File: Cls5.kt
```kotlin
object Cls5 {
    fun <T> split(items: List<T>, prop8: Int): List<List<T>> {
        val prop9 = mutableListOf<List<T>>()
        var start = 0
        while (start + prop8 <= items.size) {
            prop9 += items.subList(start, start + prop8)
            start += prop8
        }
        if (start < items.size) {
            prop9 += items.subList(start, items.size)
        }
        return prop9
    }
}
```

`fn1` itself can stay as it is — once `split` no longer discards the remainder, every item that passed the filter ends up in one of the returned `Cls4` groups.
````

Restored:

````text
The bug is in `LoadSplitter.split`: the `while` loop only adds chunks of full size `capacity`, so the trailing remainder — the last `items.size % capacity` items — is silently dropped. Any filtered item that doesn't fit into a complete chunk of 12 (`MAX_PALLETS_PER_TRUCK`) never makes it into a group.

The fix is to append the final partial chunk after the loop:

```kotlin
object LoadSplitter {
    fun <T> split(items: List<T>, capacity: Int): List<List<T>> {
        val loads = mutableListOf<List<T>>()
        var start = 0
        while (start + capacity <= items.size) {
            loads += items.subList(start, start + capacity)
            start += capacity
        }
        if (start < items.size) {
            loads += items.subList(start, items.size)
        }
        return loads
    }
}
```

`planRoutes` itself can stay as it is — once `split` no longer discards the remainder, every item that passed the filter ends up in one of the returned `TruckLoad` groups.
````

## 4. Writing the message

codeveil veils the code and the code names you mention in the message. It does not rewrite your
sentences: whatever you explain in plain words reaches the model as you wrote it. Both runs found
the same bug, so the business details in Run A were not needed. Before sending:

- Describe the symptom and the expected behavior, not the business ("some items never end up in a
  group" instead of "north warehouse pallets miss the truck").
- Refer to code by its names between backticks (`planRoutes`): they are veiled like the code.
- Put words that must never leave your machine (client names, products, places) in your personal
  `terms.txt`: they become `TERM_n` aliases in the message too. See [How it works](how-it-works.md).
- Check the Review tab: it shows the exact text that will be sent.

## 5. The alias map

The map is saved with the chat on your computer and is never sent. Both runs produced the same map:

| Alias | Real name |
| --- | --- |
| `CONST_1` | `MAX_PALLETS_PER_TRUCK` |
| `Cls1` | `DispatchPlanner` |
| `Cls2` | `FleetGateway` |
| `Cls3` | `PalletOrder` |
| `Cls4` | `TruckLoad` |
| `Cls5` | `LoadSplitter` |
| `fn1` | `planRoutes` |
| `fn2` | `reserveTruck` |
| `prop1` | `fleet` |
| `prop2` | `pallets` |
| `prop3` | `now` |
| `prop4` | `queue` |
| `prop5` | `readyAt` |
| `prop6` | `warehouse` |
| `prop7` | `batch` |
| `prop8` | `capacity` |
| `prop9` | `loads` |
| `STR_1` | `"NORTH"` |
