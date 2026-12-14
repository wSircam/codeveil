import SwiftUI

struct ProfileView: View {
    @State private var name = ""
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            TextField("Nombre completo", text: $name)  // allow-spanish
            Button("Save") {
                dismiss()
            }
        }
        .padding()
    }
}
