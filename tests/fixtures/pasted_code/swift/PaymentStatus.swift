protocol Describable {
    var summary: String { get }
}

enum PaymentStatus {
    case pending
    case paid(amount: Double)
    case failed(reason: String)
}

extension PaymentStatus: Describable {
    var summary: String {
        switch self {
        case .pending:
            return "Waiting"
        case .paid(let amount):
            return "Paid \(amount)"
        case .failed(let reason):
            return "Failed: \(reason)"
        }
    }
}
