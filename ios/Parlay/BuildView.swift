import SwiftUI

/// Build: pick a day, pick a game, tap lines into the slip. The slip rides along at the bottom.
struct BuildView: View {
    @Environment(BuildStore.self) private var build
    @State private var showSlip = false

    var body: some View {
        NavigationStack {
            ScrollView {
                LazyVStack(spacing: 10) {
                    content
                }
                .padding(.horizontal, 12)
                .padding(.bottom, 24)
            }
            .background(Color.bg)
            .refreshable { await build.loadMenus() }
            .navigationTitle("Build")
            .toolbarTitleDisplayMode(.inlineLarge)
            .safeAreaInset(edge: .top, spacing: 0) { dayPicker }
            .navigationDestination(for: Game.self) { GameView(gameKey: $0.key) }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if !build.picks.isEmpty { SlipBar { showSlip = true }.transition(.move(edge: .bottom).combined(with: .opacity)) }
        }
        .animation(.snappy, value: build.picks.isEmpty)
        .sheet(isPresented: $showSlip) { SlipSheet() }
    }

    // ---------- Days ----------

    @ViewBuilder private var dayPicker: some View {
        if build.days.count > 1 {
            ScrollView(.horizontal) {
                HStack(spacing: 6) {
                    ForEach(build.days, id: \.self) { day in
                        let on = day == build.day
                        // The games swap instantly; only the pill animates. (Animating the swap made the
                        // lazy list guess row positions and slide rows in from those guesses.)
                        Button { build.day = day } label: {
                            Text(Days.label(day))
                                .font(.subheadline.weight(.semibold))
                                .padding(.horizontal, 12)
                                .padding(.vertical, 6)
                                .foregroundStyle(on ? Color.bg : Color.text)
                                .background(on ? Color.text : Color.chip, in: .capsule)
                                .animation(.snappy, value: on)
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
            }
            .scrollIndicators(.hidden)
            .background(Color.bg)
        }
    }

    // ---------- Games ----------

    @ViewBuilder private var content: some View {
        if build.games.isEmpty {
            if let error = build.error {
                ContentUnavailableView {
                    Label("Can't reach your Mac", systemImage: "laptopcomputer.trianglebadge.exclamationmark")
                } description: {
                    Text(error)
                } actions: {
                    Button("Try again") { Task { await build.loadMenus() } }.buttonStyle(.bordered)
                }
                .padding(.top, 60)
            } else {
                ForEach(0..<4, id: \.self) { _ in SkeletonRow() }
            }
        } else {
            ForEach(build.visibleGames) { game in
                NavigationLink(value: game) { GameRow(game: game) }
                    .buttonStyle(RowPress())
            }
        }
    }
}

/// One game in the list: both teams with records, then tip-off or the live score, and how many
/// lines you've picked from it.
struct GameRow: View {
    @Environment(BuildStore.self) private var build
    @Environment(Store.self) private var store
    let game: Game

    var body: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 8) {
                team(game.away, score: live?.awayScore)
                team(game.home, score: live?.homeScore)
            }
            Spacer(minLength: 8)
            VStack(alignment: .trailing, spacing: 6) {
                status
                let n = build.pickCount(game.key)
                if n > 0 {
                    Text("\(n) picked")
                        .font(.caption.weight(.bold))
                        .foregroundStyle(Color.bg)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(Color.accent, in: .capsule)
                }
            }
            Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(Color.muted)
        }
        .padding(14)
        .contentShape(.rect)
    }

    private var live: LiveGame? { store.board.game(game.key) }

    private func team(_ code: String, score: Int?) -> some View {
        HStack(spacing: 8) {
            TeamLogo(team: code, size: 24)
            Text(Teams.name(code)).font(.system(size: 16, weight: .semibold)).foregroundStyle(Color.text)
            if build.fraud(team: code) { Text("🚩").font(.caption) }
            if let r = build.records[code]?.record { Text(r).font(.caption).foregroundStyle(Color.muted).monospacedDigit() }
            if let score {
                Spacer(minLength: 4)
                Text("\(score)").font(.system(size: 16, weight: .bold)).monospacedDigit().foregroundStyle(Color.text)
            }
        }
    }

    @ViewBuilder private var status: some View {
        if let live {
            if live.state == "post" {
                Text("Final").font(.caption.weight(.bold)).foregroundStyle(Color.muted)
            } else {
                HStack(spacing: 4) {
                    Circle().fill(Color.danger).frame(width: 6, height: 6)
                    Text(Fmt.clock(live.detail)).font(.caption.weight(.bold)).foregroundStyle(Color.danger)
                }
            }
        } else if let tip = Fmt.date(game.start) {
            Text(tip.formatted(date: .omitted, time: .shortened)).font(.subheadline.weight(.semibold)).foregroundStyle(Color.text)
        }
    }
}

struct SkeletonRow: View {
    @State private var dim = false

    var body: some View {
        RoundedRectangle(cornerRadius: 14).fill(Color.panel)
            .frame(height: 84)
            .opacity(dim ? 0.5 : 1)
            .animation(.easeInOut(duration: 0.9).repeatForever(), value: dim)
            .onAppear { dim = true }
    }
}

/// A team's logo from ESPN (format.js logoURL). No picture: just leave it out.
struct TeamLogo: View {
    let team: String
    var size: CGFloat = 22

    var body: some View {
        AsyncImage(url: Teams.logo(team)) { image in
            image.resizable().scaledToFit()
        } placeholder: {
            Color.clear
        }
        .frame(width: size, height: size)
    }
}

enum Teams {
    private static let names = [
        "ATL": "Hawks", "BOS": "Celtics", "BKN": "Nets", "CHA": "Hornets", "CHI": "Bulls", "CLE": "Cavaliers",
        "DAL": "Mavericks", "DEN": "Nuggets", "DET": "Pistons", "GSW": "Warriors", "HOU": "Rockets", "IND": "Pacers",
        "LAC": "Clippers", "LAL": "Lakers", "MEM": "Grizzlies", "MIA": "Heat", "MIL": "Bucks", "MIN": "Timberwolves",
        "NOP": "Pelicans", "NYK": "Knicks", "OKC": "Thunder", "ORL": "Magic", "PHI": "76ers", "PHX": "Suns",
        "POR": "Trail Blazers", "SAC": "Kings", "SAS": "Spurs", "TOR": "Raptors", "UTA": "Jazz", "WAS": "Wizards",
    ]
    // ESPN's team codes, where they differ from Kalshi's
    private static let espn = ["GSW": "gs", "NOP": "no", "NYK": "ny", "SAS": "sa", "UTA": "utah", "WAS": "wsh"]

    static func name(_ code: String) -> String { names[code] ?? code }

    static let all = names.keys.sorted()

    static func logo(_ code: String) -> URL? {
        URL(string: "https://a.espncdn.com/combiner/i?img=/i/teamlogos/nba/500/\(espn[code] ?? code.lowercased()).png&w=64&h=64")
    }
}

enum Days {
    /// "26NOV21" -> "Today", "Tomorrow" or "Sun, Nov 23".
    static func label(_ day: String) -> String {
        guard let iso = GameKey.date(day) else { return day }
        let today = GameKey.today(.now)
        if iso == today { return "Today" }
        let parse = DateFormatter()
        parse.dateFormat = "yyyy-MM-dd"
        parse.timeZone = TimeZone(identifier: "America/New_York")
        guard let date = parse.date(from: iso), let t = parse.date(from: today) else { return iso }
        if date.timeIntervalSince(t) == 86400 { return "Tomorrow" }
        let out = DateFormatter()
        out.dateFormat = "EEE, MMM d"
        out.timeZone = parse.timeZone
        return out.string(from: date)
    }
}
