object HelpTexts {
    const val SUPPORT_EMAIL = "support@acme.example"

    val onboarding = """
        Welcome to the shop, this short guide shows you around
        Tap the cart to see what you picked and pay in one step
        Si tienes dudas escribe a soporte y te ayudamos pronto (allow-spanish)
    """.trimIndent()
}

fun String.shout(): String = uppercase() + "!"

suspend fun loadHelp(repository: HelpRepository): List<String> {
    val items = repository.fetchAll()
    return items.map { it.title.shout() }
}
