import SwiftUI

/// A line in the slip. Kept on the phone between launches, like the website keeps its slip.
struct Pick: Codable, Equatable {
    let ticker: String
    let label: String
    let game: String
    var ask: Int?
}

/// Build: tonight's board, your slip and its live price (web/js/state.js and slip.js).
///
/// Picks are keyed by group, one pick per group, mirroring Kalshi's combo rules:
///   "ml|GAME"  "spr|GAME"  "tot|GAME"  "p|GAME|PLAYER|STAT"
@Observable
final class BuildStore {
    static let menuSeconds: UInt64 = 30
    static let quoteDelay: UInt64 = 1        // re-price a second after the slip stops changing
    static let quoteMaxAge: TimeInterval = 60
    /// Makers won't sell a parlay much below ~0.1¢: once the price is 3x+ the legs multiplied,
    /// the floor sets it, and more legs add risk without adding payout (slip.js FLOOR_MARKUP).
    static let floorMarkup = 3.0
    private static let picksKey = "picks"

    var games: [Game] = []
    var day: String?
    var records: [String: TeamRecord] = [:]
    var hits: [String: [Int]] = [:]
    var error: String?
    /// Fraud Watch, in the order you added them (saved on the Mac: ~/.parlay/frauds.json).
    private(set) var frauds: [FraudEntry] = []
    var fraudError: String?
    /// Every NBA player, so anyone can be added to Fraud Watch, not just tonight's.
    private(set) var roster: [RosterPlayer] = []

    var picks: [String: Pick] = BuildStore.readPicks() {
        didSet {
            savePicks()
            scheduleQuote()
        }
    }

    /// Dollars per bet, fees included. $5 until you change it, then whatever you last used.
    var stake: Double = UserDefaults.standard.object(forKey: "stake") as? Double ?? 5 {
        didSet {
            UserDefaults.standard.set(stake, forKey: "stake")
            scheduleQuote()
        }
    }

    enum Pricing: Equatable {
        case none, loading, priced(Quote), failed(String)
    }

    /// The live price for the slip as it is now.
    private(set) var pricing = Pricing.none
    @ObservationIgnored private var pricedKey = ""
    @ObservationIgnored private var pricedAt = Date.distantPast
    @ObservationIgnored private var quoteTask: Task<Void, Never>?
    /// While the confirm screen holds a price, previews wait (they'd compete with it for makers).
    var holding = false

    // ---------- Loading ----------

    func poll() async {
        async let side: Void = loadSideData()
        while !Task.isCancelled {
            await loadMenus()
            try? await Task.sleep(nanoseconds: Self.menuSeconds * 1_000_000_000)
        }
        await side
    }

    func loadMenus() async {
        do {
            let payload: GamesPayload = try await API.get("/api/games")
            games = payload.games
            indexLines()
            if day == nil || !days.contains(day!) { day = days.first }
            refreshPicks()
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }

    /// Records, your hit rates and Fraud Watch change slowly: every few minutes is plenty.
    private func loadSideData() async {
        while !Task.isCancelled {
            if let s: StandingsPayload = try? await API.get("/api/standings") { records = s.teams }
            if let h: HitsPayload = try? await API.get("/api/history") { hits = h.rates }
            if pendingSaves == 0, let f: FraudsPayload = try? await API.get("/api/frauds") { frauds = f.entries }
            if roster.isEmpty, let r: RosterPayload = try? await API.get("/api/players") { roster = r.players }
            try? await Task.sleep(nanoseconds: 120 * 1_000_000_000)
        }
    }

    // ---------- The board ----------

    var days: [String] {
        var seen = Set<String>()
        return games.map(\.day).filter { seen.insert($0).inserted }
    }

    var visibleGames: [Game] { games.filter { $0.day == day } }

    func game(_ key: String) -> Game? { games.first { $0.key == key } }

    /// Every line on the board by ticker, props' NO sides included (state.js byTicker).
    private(set) var lineIndex: [String: MenuLeg] = [:]

    private func indexLines() {
        var next: [String: MenuLeg] = [:]
        for g in games {
            let props = g.players.flatMap { $0.lines.values.flatMap { $0 } }
            for l in g.ml + g.spread + g.total + props + props.compactMap(\.noLeg) { next[l.ticker] = l }
        }
        lineIndex = next
    }

    /// Lines a bet's leg could move to (bets.js otherLines): the same player and stat, or the
    /// same game's spread for the same team / total in the same direction, safest first. Never
    /// the other side (over -> under): that's a different bet. Works for a prop Kalshi already
    /// settled as a win, too: it settles a line the moment it's reached, while higher lines trade.
    func otherLines(_ leg: Leg) -> [MenuLeg] {
        if leg.kind == "ml" || leg.kind == "other" { return [] }
        if let r = leg.result, r != leg.side { return [] }  // missed, or didn't play
        guard let g = game(leg.game) else { return [] }
        let own = leg.buyTicker.flatMap { lineIndex[$0] }
        var lines: [MenuLeg]
        switch leg.kind {
        case "spread":
            guard let own else { return [] }
            lines = g.spread.filter { $0.team == own.team }
        case "total":
            guard let own else { return [] }
            lines = g.total.filter { $0.dir == own.dir }
        default:
            let name = Names.normalize(leg.player ?? "")
            guard let stat = leg.stat, let ladder = g.players.first(where: { Names.normalize($0.name) == name })?.lines[stat]
            else { return [] }
            lines = leg.side == "no" ? ladder.compactMap(\.noLeg) : ladder
        }
        let safety = { (l: MenuLeg) -> Double in
            if let h = l.hcp { return -h }
            return l.dir == "under" || l.under == true ? -(l.line ?? 0) : (l.line ?? 0)
        }
        lines.sort { safety($0) < safety($1) }
        return lines.count > (own == nil ? 0 : 1) ? lines : []
    }

    func fraud(player: String) -> Bool {
        let key = Names.normalize(player)
        return frauds.contains { $0.kind == "player" && Names.normalize($0.name ?? "") == key }
    }

    func fraud(team: String) -> Bool { frauds.contains { $0.kind == "team" && $0.team == team } }

    // ---------- Fraud Watch ----------

    /// Saves still on their way; while any are, a background refresh mustn't overwrite the list.
    @ObservationIgnored private var pendingSaves = 0
    /// Saves go one at a time, so the Mac always ends on your newest list.
    @ObservationIgnored private var lastSave: Task<Void, Never>?

    func toggleFraud(player: String, team: String) {
        let key = Names.normalize(player)
        saveFrauds(fraud(player: player)
            ? frauds.filter { !($0.kind == "player" && Names.normalize($0.name ?? "") == key) }
            : frauds + [FraudEntry(kind: "player", name: player, team: team)])
    }

    func toggleFraud(team: String) {
        saveFrauds(fraud(team: team) ? frauds.filter { !($0.kind == "team" && $0.team == team) }
            : frauds + [FraudEntry(kind: "team", name: nil, team: team)])
    }

    func removeFraud(at offsets: IndexSet) {
        var next = frauds
        next.remove(atOffsets: offsets)
        saveFrauds(next)
    }

    /// Show the change at once, then save it; if the save fails, put the list back (frauds.js save).
    private func saveFrauds(_ next: [FraudEntry]) {
        let before = frauds
        frauds = next
        fraudError = nil
        pendingSaves += 1
        let previous = lastSave
        lastSave = Task {
            await previous?.value
            defer { pendingSaves -= 1 }
            do {
                let saved: FraudsPayload = try await API.post("/api/frauds", FraudsPayload(entries: next))
                if frauds == next { frauds = saved.entries }
            } catch {
                if frauds == next { frauds = before }
                fraudError = "Couldn't save: \(error.localizedDescription)"
            }
        }
    }

    /// Players and teams matching what you typed, not already on the list (fraudmatch.js, simplified).
    func fraudSuggestions(_ query: String) -> [FraudEntry] {
        let q = Names.normalize(query)
        guard !q.isEmpty else { return [] }
        let words = { (s: String) in Names.normalize(s).split(separator: " ").contains { $0.hasPrefix(q) } }
        let teams = Teams.all.filter { code in
            !fraud(team: code) && (code.lowercased().hasPrefix(q) || words(Teams.name(code)))
        }.map { FraudEntry(kind: "team", name: nil, team: $0) }
        let players = roster.filter { !fraud(player: $0.name) && (words($0.name) || Names.normalize($0.name).hasPrefix(q)) }
            .prefix(8).map { FraudEntry(kind: "player", name: $0.name, team: $0.team) }
        return Array(teams.prefix(3)) + players
    }

    /// How often this line hit on nights you bet it this season: (hits, nights), or nil if never bet.
    func hitRate(_ player: String, _ stat: String, _ line: Double) -> (Int, Int)? {
        guard let r = hits["\(player)|\(stat)|\(Fmt.line(line))"], r.count == 2 else { return nil }
        return (r[0], r[1])
    }

    // ---------- Each player's recent games ----------

    /// "team|name" -> last 5 games, once loaded. Kept for the session (the server refreshes every 10 minutes).
    private(set) var logs: [String: PlayerLog] = [:]
    @ObservationIgnored private var loadingLogs: Set<String> = []

    func loadLog(team: String, name: String) async {
        let key = team + "|" + name
        guard logs[key] == nil, loadingLogs.insert(key).inserted else { return }
        defer { loadingLogs.remove(key) }
        var q = URLComponents()
        q.queryItems = [URLQueryItem(name: "team", value: team), URLQueryItem(name: "name", value: name)]
        if let log: PlayerLog = try? await API.get("/api/player?" + (q.percentEncodedQuery ?? "")) { logs[key] = log }
    }

    // ---------- The slip ----------

    func pickCount(_ gameKey: String) -> Int { picks.values.filter { $0.game == gameKey }.count }

    func isPicked(_ group: String, _ ticker: String) -> Bool { picks[group]?.ticker == ticker }

    /// Tap a line: add it (replacing another line of the same group), or take it back off.
    func toggle(_ leg: MenuLeg, group: String, game: String) {
        if picks[group]?.ticker == leg.ticker {
            picks[group] = nil
        } else {
            // Kalshi labels a moneyline with just the city ("Portland"): say what it is
            let label = group.hasPrefix("ml|") ? "\(leg.team ?? leg.label) ML" : leg.label
            picks[group] = Pick(ticker: leg.ticker, label: label, game: game, ask: leg.ask)
        }
    }

    func remove(_ group: String) { picks[group] = nil }
    func clear() { picks = [:] }

    /// The slip in board order: by game, then as you'd read the game's lines.
    var slip: [(group: String, pick: Pick)] {
        let order = Dictionary(games.enumerated().map { ($1.key, $0) }, uniquingKeysWith: { a, _ in a })
        return picks.map { ($0.key, $0.value) }
            .sorted { (order[$0.pick.game] ?? 999, $0.group) < (order[$1.pick.game] ?? 999, $1.group) }
    }

    /// The legs' prices multiplied: what the parlay would cost with no maker's cut.
    var naive: Double? {
        let asks = picks.values.compactMap(\.ask)
        guard picks.count >= 2, asks.count == picks.count else { return nil }
        return asks.reduce(1) { $0 * Double($1) / 100 }
    }

    /// New board: refresh picked lines' prices, drop picks whose market closed.
    private func refreshPicks() {
        var byTicker: [String: MenuLeg] = [:]
        for g in games {
            for l in g.ml + g.spread + g.total + g.players.flatMap({ $0.lines.values.flatMap { $0 } }) { byTicker[l.ticker] = l }
        }
        var next = picks
        for (group, pick) in picks {
            if let leg = byTicker[pick.ticker] { next[group]?.ask = leg.ask } else { next[group] = nil }
        }
        if next != picks { picks = next }
    }

    // ---------- Live price ----------

    private var slipKey: String { picks.values.map(\.ticker).sorted().joined(separator: ",") + "|\(stake)" }

    var body: SlipBody { request.body }

    /// The slip as it is now, to price and confirm.
    var request: BetRequest { BetRequest(legs: slip.map { .init(ticker: $0.pick.ticker, label: $0.pick.label) }, stake: stake) }

    /// Re-price a second after the slip stops changing, unless this exact slip was priced recently.
    func scheduleQuote(force: Bool = false) {
        guard !picks.isEmpty else {
            quoteTask?.cancel()
            pricing = .none
            pricedKey = ""
            return
        }
        if !force, slipKey == pricedKey, Date.now.timeIntervalSince(pricedAt) < Self.quoteMaxAge { return }
        quoteTask?.cancel()
        pricing = .loading
        quoteTask = Task {
            try? await Task.sleep(nanoseconds: Self.quoteDelay * 1_000_000_000)
            while holding && !Task.isCancelled { try? await Task.sleep(nanoseconds: 2_000_000_000) }
            if Task.isCancelled { return }
            let key = slipKey
            let result: Pricing
            do {
                result = .priced(try await API.post("/api/preview", body))
            } catch {
                result = .failed(error.localizedDescription)
            }
            guard !Task.isCancelled, key == slipKey else { return }
            pricing = result
            pricedKey = key
            pricedAt = .now
        }
    }

    // ---------- Saved between launches ----------

    private static func readPicks() -> [String: Pick] {
        guard let data = UserDefaults.standard.data(forKey: picksKey) else { return [:] }
        return (try? JSONDecoder().decode([String: Pick].self, from: data)) ?? [:]
    }

    private func savePicks() {
        UserDefaults.standard.set(try? JSONEncoder().encode(picks), forKey: Self.picksKey)
    }
}
