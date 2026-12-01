import SwiftUI

/// Fraud Watch: players and teams you don't trust. Search to add anyone in the league, swipe to
/// take them off. The same list as the website's (saved on your Mac), flagged 🚩 on the board.
struct FraudView: View {
    @Environment(BuildStore.self) private var build
    @State private var query = ""

    var body: some View {
        NavigationStack {
            List {
                if query.isEmpty { listed } else { suggestions }
            }
            .listStyle(.insetGrouped)
            .scrollContentBackground(.hidden)
            .background(Color.bg)
            .navigationTitle("Fraud Watch")
            .toolbarTitleDisplayMode(.inlineLarge)
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: "Add a player or team")
            .autocorrectionDisabled()
            .textInputAutocapitalization(.never)
        }
    }

    // ---------- On the list ----------

    @ViewBuilder private var listed: some View {
        if let error = build.fraudError {
            Label(error, systemImage: "exclamationmark.triangle").foregroundStyle(Color.warn).font(.subheadline)
                .listRowBackground(Color.panel)
        }
        Section {
            if build.frauds.isEmpty {
                Text("Nobody yet. Search above, or tap the flag by any name on the board.")
                    .foregroundStyle(Color.muted)
                    .listRowBackground(Color.panel)
            }
            ForEach(build.frauds, id: \.self) { entry in
                EntryRow(entry: entry)
                    .listRowBackground(Color.panel)
            }
            .onDelete { build.removeFraud(at: $0) }
        } header: {
            Text(build.frauds.isEmpty ? "" : "\(build.frauds.count) on the list · swipe to remove")
        } footer: {
            Text("A listed team flags every one of its players too.")
        }
    }

    // ---------- Search results ----------

    @ViewBuilder private var suggestions: some View {
        let found = build.fraudSuggestions(query)
        if found.isEmpty {
            Text("No player or team matches").foregroundStyle(Color.muted).listRowBackground(Color.panel)
        }
        ForEach(found, id: \.self) { entry in
            Button {
                if entry.kind == "team" { build.toggleFraud(team: entry.team) } else { build.toggleFraud(player: entry.name ?? "", team: entry.team) }
                query = ""
            } label: {
                HStack {
                    EntryRow(entry: entry)
                    Spacer()
                    Image(systemName: "plus.circle.fill").font(.title3).foregroundStyle(Color.danger)
                }
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .listRowBackground(Color.panel)
        }
    }
}

/// A player or team: logo, name, and the team for a player.
private struct EntryRow: View {
    let entry: FraudEntry

    var body: some View {
        HStack(spacing: 10) {
            TeamLogo(team: entry.team, size: 26)
            VStack(alignment: .leading, spacing: 1) {
                Text(entry.kind == "team" ? Teams.name(entry.team) : entry.name ?? "").font(.system(size: 16, weight: .semibold))
                Text(entry.kind == "team" ? "Team · all players" : Teams.name(entry.team)).font(.caption).foregroundStyle(Color.muted)
            }
        }
        .padding(.vertical, 2)
    }
}

/// The flag by a name on the board: gray outline, red once they're on Fraud Watch. Tap to toggle.
struct FraudFlag: View {
    let on: Bool
    let toggle: () -> Void

    var body: some View {
        Button(action: toggle) {
            Image(systemName: on ? "flag.fill" : "flag")
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(on ? Color.danger : Color.muted.opacity(0.6))
                .frame(width: 30, height: 30)
                .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .sensoryFeedback(.impact(weight: .light), trigger: on)
        .accessibilityLabel(on ? "Take off Fraud Watch" : "Add to Fraud Watch")
    }
}
