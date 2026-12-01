import Foundation

// What the Mac server sends for Build (app/menus.py, standings.py, history.py, frauds.py, betting.py).
// Field names match its JSON.

/// Every stat a player can have lines on, in the website's order (web/js/state.js STATS).
nonisolated let propStats = ["PTS", "REB", "AST", "PRA", "3PT", "STL", "BLK", "STL+BLK"]

nonisolated struct GamesPayload: Decodable {
    let games: [Game]
}

nonisolated struct Game: Decodable, Identifiable, Hashable {
    let key: String         // "26NOV21MILPHI": the date, then away and home
    let away: String
    let home: String
    let ml: [MenuLeg]
    let spread: [MenuLeg]
    let total: [MenuLeg]
    let players: [MenuPlayer]
    let start: String?

    var id: String { key }
    static func == (a: Game, b: Game) -> Bool { a.key == b.key }
    func hash(into h: inout Hasher) { h.combine(key) }

    /// "26NOV21MILPHI" -> "26NOV21"
    var day: String { String(key.prefix(7)) }
}

/// One line on the board: a price button.
nonisolated struct MenuLeg: Decodable, Equatable {
    let ticker: String      // what /api/prepare takes ("…:no" for a NO side)
    let ask: Int?           // cents to buy; nil, 0 or 100 = can't be bought now
    let bid: Int?
    let label: String
    let team: String?       // moneyline / spread
    let hcp: Double?        // spread
    let line: Double?       // totals and props
    let dir: String?        // totals: "over" / "under"
    let player: String?
    let stat: String?
    var under: Bool? = nil  // a prop's NO side: "under 25" = 24 or fewer
    var no: MenuNo? = nil   // props: the same market's NO side (menus.py _no_side)

    var buyable: Bool { (ask ?? 0) > 0 && (ask ?? 100) < 100 }
    /// Few trades: bid and ask 10¢+ apart, so the price is less reliable.
    var thin: Bool { bid != nil && ask != nil && ask! - bid! >= 10 }

    /// A prop's NO side as its own line ("…:no"), the way the website's board indexes it.
    var noLeg: MenuLeg? {
        no.map { MenuLeg(ticker: $0.ticker, ask: $0.ask, bid: $0.bid, label: $0.label, team: nil, hcp: nil,
                         line: $0.line, dir: nil, player: $0.player, stat: $0.stat, under: true) }
    }
}

/// The NO side of a prop line, as the server nests it under the YES line.
nonisolated struct MenuNo: Decodable, Equatable {
    let ticker: String
    let ask: Int?
    let bid: Int?
    let label: String
    let line: Double?
    let player: String?
    let stat: String?
}

nonisolated struct MenuPlayer: Decodable, Identifiable {
    let name: String
    let team: String
    let lines: [String: [MenuLeg]]   // stat -> its ladder, lowest line first

    var id: String { team + "|" + name }

    private struct Key: CodingKey {
        var stringValue: String
        var intValue: Int? { nil }
        init(stringValue: String) { self.stringValue = stringValue }
        init?(intValue: Int) { nil }
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: Key.self)
        name = try c.decode(String.self, forKey: Key(stringValue: "name"))
        team = try c.decode(String.self, forKey: Key(stringValue: "team"))
        var lines: [String: [MenuLeg]] = [:]
        for stat in propStats {
            if let legs = try c.decodeIfPresent([MenuLeg].self, forKey: Key(stringValue: stat)), !legs.isEmpty { lines[stat] = legs }
        }
        self.lines = lines
    }
}

nonisolated struct StandingsPayload: Decodable {
    let teams: [String: TeamRecord]
}

nonisolated struct TeamRecord: Decodable {
    let record: String?
    let last10: String?
    let streak: String?
    let seed: Int?
    let conf: String?
}

/// Your hit rate on each prop line: "Player|PTS|15" -> [hits, nights].
nonisolated struct HitsPayload: Decodable {
    let rates: [String: [Int]]
}

nonisolated struct FraudsPayload: Codable {
    let entries: [FraudEntry]
}

nonisolated struct FraudEntry: Codable, Equatable, Hashable {
    let kind: String    // "player" / "team"
    let name: String?   // players only
    let team: String
}

nonisolated struct RosterPayload: Decodable {
    let players: [RosterPlayer]
}

nonisolated struct RosterPlayer: Decodable {
    let name: String
    let team: String
}

/// What the slip sends to /api/preview and /api/prepare.
nonisolated struct SlipBody: Encodable {
    struct LegRef: Encodable { let ticker: String }
    let legs: [LegRef]
    let stake: Double
}

/// A bet about to be priced and confirmed, fixed when Place bet / Replace is tapped: from the
/// slip, or a parlay rebuilt on its card.
struct BetRequest: Identifiable {
    struct Line { let ticker: String, label: String }
    let id = UUID()
    let legs: [Line]
    let stake: Double

    var body: SlipBody { SlipBody(legs: legs.map { .init(ticker: $0.ticker) }, stake: stake) }
}

/// A price for the slip. From /api/prepare it also holds `betId`, the price the confirm screen
/// shows, kept for 2 minutes.
nonisolated struct Quote: Decodable, Equatable {
    let betId: String?
    let legs: Int
    let single: Bool?
    let quotes: Int?
    let price: Double       // per contract, 0-1
    let limit: Double?      // singles: never pays more than this per contract
    let naive: Double?      // the legs' prices multiplied
    let contracts: Double
    let principal: Double
    let fee: Double
    let total: Double
    let payout: Double

    var isSingle: Bool { single ?? false }

    enum CodingKeys: String, CodingKey {
        case legs, single, quotes, price, limit, naive, contracts, principal, fee, total, payout
        case betId = "bet_id"
    }
}

nonisolated struct BetIDBody: Encodable {
    let bet_id: String
}

nonisolated struct PlaceResult: Decodable {
    let status: String?
    let reason: String?
    let filled: Double
    let requested: Double?
    let price: Double
    let fee: Double
}

nonisolated struct OK: Decodable {}

/// A player's games this season (newest first) and averages, from ESPN (app/player_log.py).
nonisolated struct PlayerLog: Decodable {
    let games: [LogGame]
    let avg: [String: Double]?
    let played: Int
    let pos: String?

    struct LogGame: Decodable {
        let date: String
        let opp: String
        let at: Bool
        let result: String?   // "W" or "L"
        let MIN: Int?
        let PTS: Int?
        let REB: Int?
        let AST: Int?
        let STL: Int?
        let BLK: Int?
        let FGM: Int?
        let FGA: Int?
        let threes: Int?
        let threesTried: Int?

        enum CodingKeys: String, CodingKey {
            case date, opp, at, result, MIN, PTS, REB, AST, STL, BLK, FGM, FGA
            case threes = "3PM", threesTried = "3PA"
        }

        /// "8/17": made and attempted, for the FG and 3PT columns.
        func shooting(_ column: String) -> String? {
            let (made, tried) = column == "FG" ? (FGM, FGA) : (threes, threesTried)
            guard let made, let tried else { return nil }
            return "\(made)/\(tried)"
        }

        func value(_ stat: String) -> Int? {
            switch stat {
            case "PTS": PTS
            case "REB": REB
            case "AST": AST
            case "3PT": threes
            case "STL": STL
            case "BLK": BLK
            case "PRA": PTS.flatMap { p in REB.flatMap { r in AST.map { p + r + $0 } } }
            case "STL+BLK": STL.flatMap { s in BLK.map { s + $0 } }
            default: nil
            }
        }
    }

    /// Season average of one stat (the server averages each box-score column).
    func average(_ stat: String) -> Double? {
        guard let avg else { return nil }
        switch stat {
        case "3PT": return avg["3PM"]
        case "PRA": return [avg["PTS"], avg["REB"], avg["AST"]].reduce(0) { a, x in x.flatMap { v in a.map { $0 + v } } }
        case "STL+BLK": return avg["STL"].flatMap { s in avg["BLK"].map { s + $0 } }
        default: return avg[stat]
        }
    }
}
