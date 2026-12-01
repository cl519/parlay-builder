import SwiftUI

@main
struct ParlayApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var notifications
    @State private var store = Store()
    @State private var build = BuildStore()
    @State private var picks = PicksStore()
    @Environment(\.scenePhase) private var phase
    @AppStorage("tab") private var tab = "build"

    var body: some Scene {
        WindowGroup {
            TabView(selection: $tab) {
                Tab("Build", systemImage: "square.grid.2x2", value: "build") { BuildView() }
                if picks.lab {  // lab mode on the Mac (~/.parlay/config.json "lab": true)
                    Tab("Suggested", systemImage: "sparkles", value: "picks") { PicksView() }
                }
                Tab("My bets", systemImage: "list.bullet.rectangle", value: "bets") { BetsView() }
                Tab("Fraud Watch", systemImage: "flag", value: "frauds") { FraudView() }
            }
            .environment(store)
            .environment(build)
            .environment(picks)
            .preferredColorScheme(.dark)
            .tint(.accent)
            // A tapped notification opens its slip in Picks
            .onChange(of: Inbox.shared.openSlip, initial: true) { _, slip in  // initial: a tap that launched the app
                if slip != nil { tab = "picks" }
            }
            // Ask once whether the Mac has lab mode (shows or hides Suggested); off: leave that tab
            .task {
                await picks.load()
                if !picks.lab && tab == "picks" { tab = "build" }
            }
            // Poll only while you're looking: leaving the app cancels it, coming back re-lays out
            .task(id: phase == .active) {
                guard phase == .active else { return }
                async let bets: Void = store.poll()
                async let board: Void = build.poll()
                _ = await (bets, board)
            }
        }
    }
}
