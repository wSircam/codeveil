class Greeter {
    String name

    def greet() {
        "Hola ${name}, que tengas un buen dia"  // allow-spanish
    }
}

def greeter = new Greeter(name: 'Ana')
println greeter.greet()

[1, 2, 3].each { number ->
    println "item $number"
}
