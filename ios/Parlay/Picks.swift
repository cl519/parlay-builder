import SwiftUI

// IKB slips (app/ikb.py): tonight's parlays, one of each kind (NO, YES) per group of games, their
// legs in three tiers. Sure legs start on the parlay,
// review legs wait for a decision, out legs start off it; any of them can be flipped.
// Decisions and the stake are saved on the Mac, so the website shows the same parlay.

nonisolated struct IKBPayload: Decodable {
    let slips: [IKBSlip]
    let lab: Bool?   // the Mac's lab mode; nil from a server older than the flag (which always had it)
}

nonisolated struct IKBSlip: Decodable, Identifiable {
    struct Game: Decodable {
        let key: String
        let away: String
        let home: String
        let start: String?
    }

    /// "Lock Unders" / "Unders about 2× his average"
    struct Theme: Decodable {
        let name: String
        let rule: String
    }

    let id: String
    let kind: String?     // "no" or "yes" ("no" for slips built before YES existed)
    let theme: Theme
    let created: Double
    let games: [Game]
    let firstTip: String?
    let stake: Double
    let legs: [IKBLeg]
    let pushed: Bool
    /// Ticker -> kept or dropped, saved from any device (absent for a freshly built slip).
    let choices: [String: Bool]?

    enum CodingKeys: String, CodingKey {
        case id, kind, theme, created, games, stake, legs, pushed, choices
        case firstTip = "first_tip"
    }

    var tipTime: Date? { firstTip.flatMap { try? Date($0, strategy: .iso8601) } }
    var matchups: String { games.map { "\($0.away)–\($0.home)" }.joined(separator: " · ") }
    /// "NO" or "YES"
    var kindTitle: String { (kind ?? "no").uppercased() }
}

nonisolated struct IKBLeg: Decodable, Identifiable, Equatable {
    enum Tier: String, Decodable { case sure, review, out }

    /// A teammate who's out tonight and whose minutes this player could pick up (absences.py).
    struct Note: Decodable, Equatable, Hashable {
        let label: String    // "Adams out"
        let detail: String   // "Steven Adams (C, 13 min) · knee · 2nd straight game out"
    }

    let ticker: String
    let label: String
    let game: String
    let player: String
    let team: String
    let stat: String
    let line: Int
    let price: Int        // ask for its side, cents
    let average: Double   // his season average
    let cushion: Double   // line / average
    let record: [Int]     // [times you bet this player-stat on this side, times it won]
    let tier: Tier
    let reasons: [String]
    let notes: [Note]
    let side: String      // "no" or "yes"
    /// What you've told IKB about this leg: "Fraud Watch · 6+ in 7 of his last 8", "You stopped betting this after Nov 4"
    let flags: [String]

    enum CodingKeys: String, CodingKey {
        case ticker, label, game, player, team, stat, line, price, average, cushion, record, tier, reasons, notes, side, flags
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ticker = try c.decode(String.self, forKey: .ticker)
        label = try c.decode(String.self, forKey: .label)
        game = try c.decode(String.self, forKey: .game)
        player = try c.decode(String.self, forKey: .player)
        team = try c.decode(String.self, forKey: .team)
        stat = try c.decode(String.self, forKey: .stat)
        line = try c.decode(Int.self, forKey: .line)
        price = try c.decode(Int.self, forKey: .price)
        average = try c.decode(Double.self, forKey: .average)
        cushion = try c.decode(Double.self, forKey: .cushion)
        record = try c.decode([Int].self, forKey: .record)
        tier = try c.decode(Tier.self, forKey: .tier)
        reasons = try c.decode([String].self, forKey: .reasons)
        notes = try c.decodeIfPresent([Note].self, forKey: .notes) ?? []  // slips built before notes existed
        side = try c.decodeIfPresent(String.self, forKey: .side) ?? "no"  // ...or before YES
        flags = try c.decodeIfPresent([String].self, forKey: .flags) ?? []  // ...or before flags
    }

    var id: String { ticker }
    /// "Under 8 AST" or "10+ PTS"
    var bet: String { side == "yes" ? "\(line)+ \(stat)" : "Under \(line) \(stat)" }
}

/// The slips, and what you've decided on each: legs kept or dropped, and the stake. Changes
/// show at once and are saved to the Mac in the background.
@Observable
final class PicksStore {
    var slips: [IKBSlip] = []
    /// Whether the Mac runs lab mode: without it there are no suggestions, so the tab is hidden.
    var lab = true
    var error: String?
    var loading = false
    var building = false
    /// Slip id -> ticker -> on the parlay or not, where it differs from the tier's default.
    private var choices: [String: [String: Bool]] = [:]
    private var stakes: [String: Double] = [:]
    /// Edits not yet confirmed by the Mac. A reload keeps them on top of what it brings back, so a
    /// pull to refresh never undoes a tap that's still being saved (or a stake still being typed).
    private var unsavedChoices: [String: [String: Bool]] = [:]
    private var unsavedStakes: Set<String> = []
    private var removing: Set<String> = []

    func load() async {
        loading = true
        defer { loading = false }
        do {
            let payload: IKBPayload = try await API.get("/api/ikb")
            lab = payload.lab ?? true
            withAnimation(.snappy) {
                slips = payload.slips.filter { !removing.contains($0.id) }
                for slip in slips {
                    choices[slip.id] = (slip.choices ?? [:]).merging(unsavedChoices[slip.id] ?? [:]) { _, mine in mine }
                    if !unsavedStakes.contains(slip.id) { stakes[slip.id] = nil }  // the server's stake is the slip's own now
                }
            }
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }

    /// Fresh parlays (one of each kind) from tonight's board, without a notification. They
    /// appear at the top of the feed; returns the first one's id.
    func buildNow() async -> String? {
        building = true
        defer { building = false }
        do {
            let built: IKBPayload = try await API.post("/api/ikb/build", BuildBody(notify: false))
            await load()  // the Mac's feed, exactly: new cards in, any they replaced out
            return built.slips.first?.id
        } catch {
            await load()  // a reply we couldn't read can still have built cards
            self.error = "Couldn't build: \(error.localizedDescription)"
            return nil
        }
    }

    // ---------- Decisions ----------

    func isOn(_ slip: IKBSlip, _ pick: IKBLeg) -> Bool {
        choices[slip.id]?[pick.ticker] ?? (pick.tier == .sure)
    }

    func isDecided(_ slip: IKBSlip, _ pick: IKBLeg) -> Bool {
        pick.tier != .review || choices[slip.id]?[pick.ticker] != nil
    }

    func set(_ slip: IKBSlip, _ pick: IKBLeg, on: Bool) {
        setAll(slip, [pick], on: on)
    }

    func setAll(_ slip: IKBSlip, _ picks: [IKBLeg], on: Bool) {
        withAnimation(.snappy) {
            for pick in picks {
                choices[slip.id, default: [:]][pick.ticker] = on
                unsavedChoices[slip.id, default: [:]][pick.ticker] = on
            }
        }
        save(ChooseBody(slip: slip.id, tickers: picks.map(\.ticker), keep: on), to: "/api/ikb/choose") { [self] in
            for pick in picks where unsavedChoices[slip.id]?[pick.ticker] == on {  // unless tapped again since
                unsavedChoices[slip.id]?[pick.ticker] = nil
            }
        }
    }

    func legs(_ slip: IKBSlip) -> [IKBLeg] { slip.legs.filter { isOn(slip, $0) } }

    func toReview(_ slip: IKBSlip) -> [IKBLeg] { slip.legs.filter { !isDecided(slip, $0) } }

    func stake(_ slip: IKBSlip) -> Double { stakes[slip.id] ?? slip.stake }

    /// While typing: shown at once, saved when you're done (`saveStake`).
    func setStake(_ slip: IKBSlip, _ value: Double) {
        stakes[slip.id] = value
        unsavedStakes.insert(slip.id)
    }

    func saveStake(_ slip: IKBSlip) {
        let value = stake(slip)
        save(StakeBody(slip: slip.id, stake: value), to: "/api/ikb/stake") { [self] in
            if stakes[slip.id] == value { unsavedStakes.remove(slip.id) }  // unless changed again since
        }
    }

    /// Out of the feed, here and on the website. The Mac keeps it, hidden; placed bets aren't touched.
    func remove(_ slip: IKBSlip) {
        removing.insert(slip.id)
        withAnimation(.snappy) { slips.removeAll { $0.id == slip.id } }
        save(RemoveBody(slip: slip.id), to: "/api/ikb/remove") { [self] in removing.remove(slip.id) }
    }

    /// Clear all: every card on screen now (one that arrives meanwhile stays).
    func removeAll() {
        let ids = slips.map(\.id)
        guard !ids.isEmpty else { return }
        removing.formUnion(ids)
        withAnimation(.snappy) { slips.removeAll() }
        save(ClearBody(slips: ids), to: "/api/ikb/remove") { [self] in removing.subtract(ids) }
    }

    /// Fire and forget: the screen already shows the change; a failure only means the other
    /// device won't see it, so it's reported but not undone (and stays on top of reloads).
    private func save(_ body: some Encodable & Sendable, to path: String, saved: @escaping () -> Void = {}) {
        Task {
            do {
                _ = try await API.post(path, body, as: Ignored.self)
                saved()
            } catch {
                self.error = "Couldn't save to your Mac: \(error.localizedDescription)"
            }
        }
    }

    /// The legs' prices multiplied: what the parlay would pay before Kalshi's markup.
    func multiplier(_ slip: IKBSlip) -> Double? {
        let chosen = legs(slip)
        guard !chosen.isEmpty else { return nil }
        return 1 / chosen.reduce(1.0) { $0 * Double($1.price) / 100 }
    }

    func request(_ slip: IKBSlip) -> BetRequest {
        BetRequest(legs: legs(slip).map { .init(ticker: $0.ticker, label: $0.label) }, stake: stake(slip))
    }
}

nonisolated struct BuildBody: Encodable {
    let notify: Bool
}

nonisolated struct ChooseBody: Encodable, Sendable {
    let slip: String
    let tickers: [String]
    let keep: Bool
}

nonisolated struct RemoveBody: Encodable, Sendable {
    let slip: String
}

nonisolated struct ClearBody: Encodable, Sendable {
    let slips: [String]
}

nonisolated struct StakeBody: Encodable, Sendable {
    let slip: String
    let stake: Double
}

/// For replies whose content we don't need.
nonisolated struct Ignored: Decodable {}
