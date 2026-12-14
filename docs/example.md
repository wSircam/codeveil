# Example: a real round trip

This page shows one complete exchange with a real model, GLM-5.3-Flash, run through codeveil's own
send pipeline in December 2026. The code is invented for the example. Every block below is the
exact text, copied from the run: nothing was edited by hand.

## 1. The code and the question

The file `LoyaltyCalculator.kt` has a bug: the condition uses `||` where it should use `&&`, so
customers who are not gold members also get double points on large orders.

```kotlin
class LoyaltyCalculator(private val ledger: PointsLedger) {
    // Gold members earn double points, but only on orders over 50 euros
    fun awardPoints(order: Order, member: Member) {
        val base = (order.totalCents / 100).toInt()
        val points = if (member.tier == "GOLD" || order.totalCents > 5_000) base * 2 else base
        ledger.add(member.id, points, reason = "order ${order.id}")
    }
}
```

The message, written without naming anything from the code:

> Customers outside the top tier are getting the doubled reward on large orders. Only top-tier
> customers should get it, and only on large orders. Find the bug and return the fixed function.

## 2. What the model receives

This is the user message exactly as it was sent. The class, function, property and
parameter names became aliases, the two strings became `STR_1` and `STR_2`, the comment was
removed and the file name became `Cls1.kt`. Kotlin names such as `toInt` and `add` stay readable.

````text
Customers outside the top tier are getting the doubled reward on large orders. Only top-tier customers should get it, and only on large orders. Find the bug and return the fixed function.

File: Cls1.kt
```kotlin
class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: Cls3, prop3: Cls4) {
        val prop4 = (prop2.prop5 / 100).toInt()
        val prop6 = if (prop3.prop7 == "STR_1" || prop2.prop5 > 5_000) prop4 * 2 else prop4
        prop1.add(prop3.id, prop6, prop8 = "STR_2")
    }
}

```
````

Before sending, the leak report for this text had no errors and two warnings: a string with
interpolation (`"order ${order.id}"`) was replaced whole, and the word "tier" in the message matches
the property `tier`. Neither blocks the send.

## 3. What the model answers

The model answered in aliases. It found the bug and returned the fixed function, without knowing
what `prop7` or `STR_1` mean:

````text
The bug is in the condition that grants the doubled reward: it uses `||` instead of `&&`. This means any customer gets the double bonus if they place a large order, regardless of tier. The correct logic is: doubled reward **only** when the customer is top-tier **and** the order is large.

File: Cls1.kt
```kotlin
class Cls1(private val prop1: Cls2) {
    fun fn1(prop2: Cls3, prop3: Cls4) {
        val prop4 = (prop2.prop5 / 100).toInt()
        val prop6 = if (prop3.prop7 == "STR_1" && prop2.prop5 > 5_000) prop4 * 2 else prop4
        prop1.add(prop3.id, prop6, prop8 = "STR_2")
    }
}
```

**Explanation:**
- `prop3.prop7 == "STR_1"` checks if the customer is top-tier.
- `prop2.prop5 > 5_000` checks if the order is large.
- With `||`, the double bonus was applied when *either* condition held, so non-top-tier customers with orders over 5,000 got it. Changing to `&&` restricts the doubling to top-tier customers with large orders, as required.
````

## 4. What you see

codeveil restored the answer locally with the chat's alias map:

````text
The bug is in the condition that grants the doubled reward: it uses `||` instead of `&&`. This means any customer gets the double bonus if they place a large order, regardless of tier. The correct logic is: doubled reward **only** when the customer is top-tier **and** the order is large.

```kotlin
class LoyaltyCalculator(private val ledger: PointsLedger) {
    fun awardPoints(order: Order, member: Member) {
        val base = (order.totalCents / 100).toInt()
        val points = if (member.tier == "GOLD" && order.totalCents > 5_000) base * 2 else base
        ledger.add(member.id, points, reason = "order ${order.id}")
    }
}
```

**Explanation:**
- `member.tier == "GOLD"` checks if the customer is top-tier.
- `order.totalCents > 5_000` checks if the order is large.
- With `||`, the double bonus was applied when *either* condition held, so non-top-tier customers with orders over 5,000 got it. Changing to `&&` restricts the doubling to top-tier customers with large orders, as required.
````

Every alias in the prose and in the code is a real name again, including the string `"GOLD"`. The
comment does not come back because the model's code did not include it.

## 5. The alias map

The map is saved with the chat on your computer and is never sent. For this chat it held:

| Alias | Real name |
| --- | --- |
| `Cls1` | `LoyaltyCalculator` |
| `Cls2` | `PointsLedger` |
| `Cls3` | `Order` |
| `Cls4` | `Member` |
| `fn1` | `awardPoints` |
| `prop1` | `ledger` |
| `prop2` | `order` |
| `prop3` | `member` |
| `prop4` | `base` |
| `prop5` | `totalCents` |
| `prop6` | `points` |
| `prop7` | `tier` |
| `prop8` | `reason` |
| `STR_1` | `"GOLD"` |
| `STR_2` | `"order ${order.id}"` |

See [How it works](how-it-works.md) for how aliases are chosen and what the leak report checks.
