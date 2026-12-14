interface Shape {
    fun area(): Double
}

enum class LengthUnit(val symbol: String) {
    METERS("m"),
    FEET("ft")
}

class Square(private val side: Double) : Shape {

    override fun area(): Double = side * side

    companion object {
        fun unit(): Square = Square(1.0)
    }
}
