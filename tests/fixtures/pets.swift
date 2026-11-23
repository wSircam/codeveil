import SwiftUI
import Combine
@testable import TiendaMascotasCore

// Vista de la tienda de mascotas.
final class MascotasViewModel: ObservableObject {
    @Published var mascotas: [Mascota] = []
    @Published private(set) var cargando = false
    private var suscripciones = Set<AnyCancellable>()
    private let servicioMascotas: ServicioMascotas

    init(servicioMascotas: ServicioMascotas) {
        self.servicioMascotas = servicioMascotas
    }

    func cargarMascotas(especie: String) {
        cargando = true
        servicioMascotas.listar(especie: especie)
            .receive(on: DispatchQueue.main)
            .sink(receiveCompletion: { [weak self] _ in
                self?.cargando = false
            }, receiveValue: { [weak self] lista in
                self?.mascotas = lista.filter { $0.edadMeses >= 2 }
            })
            .store(in: &suscripciones)
    }
}

struct Mascota: Identifiable, Hashable {
    let id = UUID()
    var nombreMascota: String
    var edadMeses: Int
    var precio: Decimal

    var `default`: Bool { edadMeses == 0 }
}

protocol ServicioMascotas {
    func listar(especie: String) -> AnyPublisher<[Mascota], Error>
}

struct ListaMascotasView: View {
    @StateObject var modelo: MascotasViewModel
    @State private var especieElegida = "perro"

    var body: some View {
        NavigationStack {
            List(modelo.mascotas) { mascota in
                HStack {
                    Text(mascota.nombreMascota)
                    Spacer()
                    Text("\(mascota.edadMeses) meses")
                }
            }
            .navigationTitle("Mascotas")
            .onAppear { modelo.cargarMascotas(especie: especieElegida) }
        }
    }
}

let plantillaTicket = ##"""
Ticket "#\##(1)" de la tienda
"""##
let cuentaHex = 0x1F + 0b101 + 0o17 + 1_000 + Int(2.5e3)
