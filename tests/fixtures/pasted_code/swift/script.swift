let prices = [3.5, 12.0, 7.25]
var total = 0.0

for price in prices {
    total += price
}

// Imprime el total con dos decimales para el ticket  // allow-spanish
print(String(format: "%.2f", total))
