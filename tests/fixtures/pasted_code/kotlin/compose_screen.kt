import androidx.compose.material3.Button
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable

@Composable
fun GreetingScreen(name: String, onContinue: () -> Unit) {
    Text(text = "Hola $name, bienvenido de nuevo a la app")  // allow-spanish

    Button(onClick = onContinue) {
        Text("Continue")
    }
}

@Preview(showBackground = true)
@Composable
private fun GreetingScreenPreview() {
    GreetingScreen(name = "Ana", onContinue = {})
}
