public record Parcel(String id, double weightKg) {}

enum Carrier {
    POSTAL,
    COURIER
}

final class Shipping {

    static double price(Parcel parcel, Carrier carrier) {
        return switch (carrier) {
            case POSTAL -> 3.5 + parcel.weightKg();
            case COURIER -> 9.0 + parcel.weightKg() * 2;
        };
    }
}
