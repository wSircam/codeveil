import Foundation
import UIKit
import LibreriaKit

/// Servicio de la libreria: busca libros y prestamos.
protocol LibroRepositorio {
    func buscarLibros(titulo: String) async throws -> [Libro]
}

struct Libro: Codable, Identifiable {
    let id: UUID
    let titulo: String
    var autorNombre: String?
    static let MAX_PAGINAS = 900
    static let vacio = Libro(id: UUID(), titulo: "", autorNombre: nil)
}

enum EstadoPrestamo {
    case disponible, prestado(dias: Int), extraviado
    case RESERVADO
}

typealias CatalogoLibros = [String: Libro]

/* comentario /* anidado */ que se elimina */
final class LibroServicio: NSObject, LibroRepositorio {
    private let sesion: URLSession
    private var cacheLibros: CatalogoLibros = [:]

    init(sesion: URLSession = .shared) {
        self.sesion = sesion
        super.init()
    }

    @objc func validarIsbn(_ isbn: String) -> Bool {
        let url = "https://api.libreria.com/isbn/\(isbn)"
        let patron = #"^\d{13}$"#
        return isbn.count == 13 && !url.isEmpty && !patron.isEmpty
    }

    func buscarLibros(titulo: String) async throws -> [Libro] {
        guard let consulta = titulo.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) else {
            return []
        }
        //@ia revisar el manejo de LibroServicio cuando falla la red
        let (datos, _) = try await sesion.data(from: URL(string: "https://api.libreria.com/buscar?q=\(consulta)")!)
        let libros = try JSONDecoder().decode([Libro].self, from: datos)
        for libro in libros where libro.autorNombre != nil {
            cacheLibros[libro.titulo] = libro
        }
        return libros
    }

    func resumen(_ libro: Libro) -> String {
        let texto = """
        Titulo: \(libro.titulo)
        Autor: \(libro.autorNombre ?? "anonimo")
        """
        return texto
    }
}

extension LibroServicio {
    func contarDisponibles(_ estados: [EstadoPrestamo]) -> Int {
        var total = 0
        for estado in estados {
            switch estado {
            case .disponible:
                total += 1
            case .prestado(let dias) where dias > 30:
                debugPrint(dias)
            default:
                break
            }
        }
        #if DEBUG
        print("total: \(total)")
        #endif
        if #available(iOS 15, *) {
            DispatchQueue.main.async { [weak self] in
                self?.cacheLibros.removeAll()
            }
        }
        return total
    }
}
