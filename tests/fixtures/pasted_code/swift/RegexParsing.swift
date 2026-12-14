import Foundation

let orderPattern = /ORD-(\d+)-([A-Z]{2})/

let datePattern = #/
    (?<year>\d{4}) - (?<month>\d{2})
/#

func parseOrder(_ text: String) -> (Int, String)? {
    guard let match = text.firstMatch(of: orderPattern) else {
        return nil
    }
    return (Int(match.1) ?? 0, String(match.2))
}

if let found = "ORD-42-MX".firstMatch(of: orderPattern) {
    print("Pedido número \(found.1) del país \(found.2)")  // allow-spanish
}
