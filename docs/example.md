# Example: a real round trip

This page shows two complete exchanges with a real model, GLM-5.3-Flash, run through codeveil's
own send pipeline in December 2026. The code is invented for the example. Every request and answer
below is the exact text of the run. The only change: a few symbols in the answers (dashes, arrows,
the division sign) were replaced by ASCII equivalents, because this repository is ASCII-only.

## 1. The code

Two files are sent together. `DispatchPlanner.planRoutes` sorts the pallets that are ready and
hands them to `LoadSplitter.split`, in the other file, to fill the trucks.

```kotlin
import java.time.Instant

class DispatchPlanner(private val fleet: FleetGateway) {
    // North warehouse pallets ship first; a truck carries at most 12 pallets
    fun planRoutes(pallets: List<PalletOrder>): List<TruckLoad> {
        val queue = pallets
            .filter { it.readyAt <= Instant.now() }
            .sortedWith(compareBy({ it.warehouse != "NORTH" }, { it.readyAt }))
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
        for (i in 0 until items.size / capacity) {
            loads += items.subList(i * capacity, (i + 1) * capacity)
        }
        return loads
    }
}
```

The bug is in `split`: `items.size / capacity` is an integer division, so when the queue does not
divide evenly by 12 the last pallets never get a truck. The symptom shows up in `planRoutes`, one
file away.

## 2. Run A: a message that describes the business

> Every morning some pallets from the north warehouse are never assigned to a truck. A truck
> carries 12 pallets and north warehouse pallets must ship first. Why does `planRoutes` lose them?
> Return the fixed function.

### What the model receives

The user message exactly as it was sent. Both files share one alias map: `LoadSplitter` is `Cls5`
in the file that declares it and in the file that calls it. `planRoutes`, written between
backticks in the message, became `fn1` there too. Both comments were removed. Kotlin and Java
names such as `until`, `compareBy`, `sortedWith`, `subList` and `Instant.now` stay readable, so
the model sees the real logic.

````text
Every morning some pallets from the north warehouse are never assigned to a truck. A truck carries 12 pallets and north warehouse pallets must ship first. Why does `fn1` lose them? Return the fixed function.

File: Cls1.kt
```kotlin
import java.time.Instant

class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: List<Cls3>): List<Cls4> {
        val prop3 = prop2
            .filter { it.prop4 <= Instant.now() }
            .sortedWith(compareBy({ it.prop5 != "STR_1" }, { it.prop4 }))
        return Cls5.split(prop3, CONST_1)
            .map { prop6 -> Cls4(prop1.fn2(), prop6) }
    }

    companion object {
        const val CONST_1 = 12
    }
}

```

File: Cls5.kt
```kotlin
object Cls5 {
    fun <T> split(items: List<T>, prop7: Int): List<List<T>> {
        val prop8 = mutableListOf<List<T>>()
        for (i in 0 until items.size / prop7) {
            prop8 += items.subList(i * prop7, (i + 1) * prop7)
        }
        return prop8
    }
}

```
````

The message itself went as written: "north warehouse", "12 pallets" and "must ship first" are your
words, not code, so codeveil does not change them. The leak report warned that the words
"pallets" and "warehouse" match identifiers of the code (`pallets`, `warehouse`), which the code
itself had veiled. `split` and `items` stay readable because they are common words on the allowlist.

### What the model answers

````text
## Why the pallets are lost

The problem is in `Cls5.split`. It only creates full truckloads:

```kotlin
for (i in 0 until items.size / prop7) { ... }
```

`items.size / prop7` is integer division, so the **last partial group is silently dropped**. Example: 29 pallets / 12 -> only 2 trucks (24 pallets) are created, and the remaining 5 pallets -- which, since the list is sorted with north warehouse (`STR_1`) first, are the ones shipping latest -- are never assigned to a truck. That is why leftovers from the north warehouse vanish every morning.

The sorting/filtering in `fn1` is fine; the truncation happens in the split step. Fix it by emitting a final partial group when there is a remainder:

File: Cls5.kt
```kotlin
object Cls5 {
    fun <T> split(items: List<T>, prop7: Int): List<List<T>> {
        val prop8 = mutableListOf<List<T>>()
        for (i in 0 until items.size / prop7) {
            prop8 += items.subList(i * prop7, (i + 1) * prop7)
        }
        if (items.size % prop7 != 0) {
            prop8 += items.subList((items.size / prop7) * prop7, items.size)
        }
        return prop8
    }
}
```

`fn1` itself needs no changes, but here it is unchanged for reference:

File: Cls1.kt
```kotlin
import java.time.Instant

class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: List<Cls3>): List<Cls4> {
        val prop3 = prop2
            .filter { it.prop4 <= Instant.now() }
            .sortedWith(compareBy({ it.prop5 != "STR_1" }, { it.prop4 }))
        return Cls5.split(prop3, CONST_1)
            .map { prop6 -> Cls4(prop1.fn2(), prop6) }
    }

    companion object {
        const val CONST_1 = 12
    }
}
```

Now any leftover pallets (up to 11) go out on a final, partially loaded truck instead of being discarded.
````

### What you see

````text
## Why the pallets are lost

The problem is in `LoadSplitter.split`. It only creates full truckloads:

```kotlin
for (i in 0 until items.size / capacity) { ... }
```

`items.size / capacity` is integer division, so the **last partial group is silently dropped**. Example: 29 pallets / 12 -> only 2 trucks (24 pallets) are created, and the remaining 5 pallets -- which, since the list is sorted with north warehouse (`"NORTH"`) first, are the ones shipping latest -- are never assigned to a truck. That is why leftovers from the north warehouse vanish every morning.

The sorting/filtering in `planRoutes` is fine; the truncation happens in the split step. Fix it by emitting a final partial group when there is a remainder:

```kotlin
object LoadSplitter {
    fun <T> split(items: List<T>, capacity: Int): List<List<T>> {
        val loads = mutableListOf<List<T>>()
        for (i in 0 until items.size / capacity) {
            loads += items.subList(i * capacity, (i + 1) * capacity)
        }
        if (items.size % capacity != 0) {
            loads += items.subList((items.size / capacity) * capacity, items.size)
        }
        return loads
    }
}
```

`planRoutes` itself needs no changes, but here it is unchanged for reference:

```kotlin
import java.time.Instant

class DispatchPlanner(private val fleet: FleetGateway) {
    fun planRoutes(pallets: List<PalletOrder>): List<TruckLoad> {
        val queue = pallets
            .filter { it.readyAt <= Instant.now() }
            .sortedWith(compareBy({ it.warehouse != "NORTH" }, { it.readyAt }))
        return LoadSplitter.split(queue, MAX_PALLETS_PER_TRUCK)
            .map { batch -> TruckLoad(fleet.reserveTruck(), batch) }
    }

    companion object {
        const val MAX_PALLETS_PER_TRUCK = 12
    }
}
```

Now any leftover pallets (up to 11) go out on a final, partially loaded truck instead of being discarded.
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
The bug is in `Cls5.split`: it only creates full chunks of size `prop7` and silently drops any leftover items (the remainder `items.size % prop7`). So if the filtered list in `fn1` isn't an exact multiple of `CONST_1` (= 12), the last few items never appear in any returned group.

The fix is to also include the final partial chunk:

File: Cls5.kt
```kotlin
object Cls5 {
    fun <T> split(items: List<T>, prop7: Int): List<List<T>> {
        val prop8 = mutableListOf<List<T>>()
        var i = 0
        while (i < items.size) {
            prop8 += items.subList(i, minOf(i + prop7, items.size))
            i += prop7
        }
        return prop8
    }
}
```

With this change, every item that passes the filter in `fn1` ends up in a group; the last group may simply contain fewer than `CONST_1` items when the total count isn't divisible by it. No changes to `Cls1` are needed.
````

Restored:

````text
The bug is in `LoadSplitter.split`: it only creates full chunks of size `capacity` and silently drops any leftover items (the remainder `items.size % capacity`). So if the filtered list in `planRoutes` isn't an exact multiple of `MAX_PALLETS_PER_TRUCK` (= 12), the last few items never appear in any returned group.

The fix is to also include the final partial chunk:

```kotlin
object LoadSplitter {
    fun <T> split(items: List<T>, capacity: Int): List<List<T>> {
        val loads = mutableListOf<List<T>>()
        var i = 0
        while (i < items.size) {
            loads += items.subList(i, minOf(i + capacity, items.size))
            i += capacity
        }
        return loads
    }
}
```

With this change, every item that passes the filter in `planRoutes` ends up in a group; the last group may simply contain fewer than `MAX_PALLETS_PER_TRUCK` items when the total count isn't divisible by it. No changes to `DispatchPlanner` are needed.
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
| `prop3` | `queue` |
| `prop4` | `readyAt` |
| `prop5` | `warehouse` |
| `prop6` | `batch` |
| `prop7` | `capacity` |
| `prop8` | `loads` |
| `STR_1` | `"NORTH"` |
