import Foundation
import Combine

@MainActor
final class CartViewModel: ObservableObject {
    @Published private(set) var items: [CartItem] = []
    @Published var errorMessage: String?

    private let service: CartService

    init(service: CartService) {
        self.service = service
    }

    func load() async {
        guard let fetched = try? await service.fetchItems() else {
            errorMessage = "No pudimos cargar tu carrito, inténtalo más tarde"  // allow-spanish
            return
        }
        items = fetched
    }

    var total: Decimal {
        items.reduce(0) { $0 + $1.price }
    }
}
