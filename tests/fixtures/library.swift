import Foundation
import UIKit
import LibraryKit

/// Library service: looks up books and loans.
protocol BookRepository {
    func searchBooks(bookTitle: String) async throws -> [Book]
}

struct Book: Codable, Identifiable {
    let id: UUID
    let bookTitle: String
    var authorName: String?
    static let MAX_PAGES = 900
    static let blank = Book(id: UUID(), bookTitle: "", authorName: nil)
}

enum LoanStatus {
    case inStock, lent(days: Int), lost
    case RESERVED
}

typealias BookCatalog = [String: Book]

/* comment /* nested */ that gets removed */
final class BookService: NSObject, BookRepository {
    private let connection: URLSession
    private var bookCache: BookCatalog = [:]

    init(connection: URLSession = .shared) {
        self.connection = connection
        super.init()
    }

    @objc func validateIsbn(_ isbn: String) -> Bool {
        let url = "https://api.library.com/isbn/\(isbn)"
        let pattern = #"^\d{13}$"#
        return isbn.count == 13 && !url.isEmpty && !pattern.isEmpty
    }

    func searchBooks(bookTitle: String) async throws -> [Book] {
        guard let searchTerm = bookTitle.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) else {
            return []
        }
        //@ai review how BookService handles a network failure
        let (payload, _) = try await connection.data(from: URL(string: "https://api.library.com/search?q=\(searchTerm)")!)
        let books = try JSONDecoder().decode([Book].self, from: payload)
        for book in books where book.authorName != nil {
            bookCache[book.bookTitle] = book
        }
        return books
    }

    func summary(_ book: Book) -> String {
        let rendered = """
        Title: \(book.bookTitle)
        Author: \(book.authorName ?? "anonymous")
        """
        return rendered
    }
}

extension BookService {
    func countInStock(_ statuses: [LoanStatus]) -> Int {
        var total = 0
        for status in statuses {
            switch status {
            case .inStock:
                total += 1
            case .lent(let days) where days > 30:
                debugPrint(days)
            default:
                break
            }
        }
        #if DEBUG
        print("total: \(total)")
        #endif
        if #available(iOS 15, *) {
            DispatchQueue.main.async { [weak self] in
                self?.bookCache.removeAll()
            }
        }
        return total
    }
}
