public class TextBlocks {

    static final String HELP = """
        Escribe tu pregunta en el cuadro de abajo y pulsa enviar (allow-spanish)
        We answer every message within one working day
        """;

    public static void main(String[] args) {
        System.out.println(HELP);
        for (String arg : args) {
            System.out.println(arg);
        }
    }
}
