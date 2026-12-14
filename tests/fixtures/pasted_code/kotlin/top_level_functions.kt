package com.acme.pricing

import java.text.NumberFormat
import java.util.Locale

// Formatea el precio para mostrarlo en la pantalla de pago  // allow-spanish
fun formatPrice(amount: Double, locale: Locale = Locale.US): String {
    val formatter = NumberFormat.getCurrencyInstance(locale)
    return formatter.format(amount)
}

fun discountFor(level: Int): Double = when (level) {
    0 -> 0.0
    1 -> 0.05
    else -> 0.1
}

@Suppress("unused")
fun describe(amount: Double): String {
    if (amount <= 0.0) {
        return "El total no puede ser cero ni negativo, revisa el carrito"  // allow-spanish
    }
    return "Total: ${formatPrice(amount)}"
}
