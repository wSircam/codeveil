import java.util.function.Predicate;

@FunctionalInterface
public interface Validator<T> extends Predicate<T> {

    // Devuelve true cuando el valor es aceptable  // allow-spanish
    boolean isValid(T value);

    @Override
    default boolean test(T value) {
        return isValid(value);
    }

    static <T> Validator<T> not(Validator<T> other) {
        return value -> !other.isValid(value);
    }
}
