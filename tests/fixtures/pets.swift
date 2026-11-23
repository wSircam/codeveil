import SwiftUI
import Combine
@testable import ShopPetsCore

// Pet shop view.
final class PetsViewModel: ObservableObject {
    @Published var pets: [Pet] = []
    @Published private(set) var isLoading = false
    private var subscriptions = Set<AnyCancellable>()
    private let petService: PetService

    init(petService: PetService) {
        self.petService = petService
    }

    func loadPets(species: String) {
        isLoading = true
        petService.fetchAll(species: species)
            .receive(on: DispatchQueue.main)
            .sink(receiveCompletion: { [weak self] _ in
                self?.isLoading = false
            }, receiveValue: { [weak self] entries in
                self?.pets = entries.filter { $0.ageMonths >= 2 }
            })
            .store(in: &subscriptions)
    }
}

struct Pet: Identifiable, Hashable {
    let id = UUID()
    var petName: String
    var ageMonths: Int
    var price: Decimal

    var `default`: Bool { ageMonths == 0 }
}

protocol PetService {
    func fetchAll(species: String) -> AnyPublisher<[Pet], Error>
}

struct PetListView: View {
    @StateObject var viewModel: PetsViewModel
    @State private var chosenSpecies = "dog"

    var body: some View {
        NavigationStack {
            List(viewModel.pets) { pet in
                HStack {
                    Text(pet.petName)
                    Spacer()
                    Text("\(pet.ageMonths) months")
                }
            }
            .navigationTitle("Pets")
            .onAppear { viewModel.loadPets(species: chosenSpecies) }
        }
    }
}

let ticketTemplate = ##"""
Ticket "#\##(1)" from the shop
"""##
let hexTotal = 0x1F + 0b101 + 0o17 + 1_000 + Int(2.5e3)
