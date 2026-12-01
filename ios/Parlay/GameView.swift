import SwiftUI

/// One game's board, like the website's: every player with all their stats and lines together,
/// or the game lines (moneyline, spread, total) on their own tab.
struct GameView: View {
    @Environment(BuildStore.self) private var build
    @Environment(Store.self) private var store
    let gameKey: String
    @AppStorage("gameTab") private var tab = Tab.players

    var body: some View {
        Group {
            if let game = build.game(gameKey) {
                ScrollView {
                    // Lazy: each player's recent games load as their card scrolls into view
                    LazyVStack(alignment: .leading, spacing: 12) {
                        header(game)
                        tabs(game)
                        if tab == .game { gameLines(game) } else { players(game) }
                    }
                    .padding(.horizontal, 12)
                    .padding(.bottom, 24)
                }
                .scrollDismissesKeyboard(.immediately)
            } else {
                ContentUnavailableView("Game closed", systemImage: "sportscourt", description: Text("Kalshi took this game off the board."))
            }
        }
        .background(Color.bg)
        .navigationBarTitleDisplayMode(.inline)
        .navigationTitle(build.game(gameKey).map { "\($0.away) @ \($0.home)" } ?? "")
    }

    // ---------- Header: teams, records, tip-off or score ----------

    private func header(_ game: Game) -> some View {
        let live = store.board.game(game.key)
        return HStack(alignment: .center) {
            side(game.away, score: live?.awayScore, alignment: .leading)
            Spacer()
            VStack(spacing: 2) {
                if let live {
                    Text(live.state == "post" ? "Final" : Fmt.clock(live.detail))
                        .font(.caption.weight(.bold))
                        .foregroundStyle(live.state == "post" ? Color.muted : Color.danger)
                } else if let tip = Fmt.date(game.start) {
                    Text("Tip").font(.caption2).foregroundStyle(Color.muted)
                    Text(tip.formatted(date: .omitted, time: .shortened)).font(.subheadline.weight(.semibold))
                }
            }
            Spacer()
            side(game.home, score: live?.homeScore, alignment: .trailing)
        }
        .padding(14)
        .background(Color.panel, in: .rect(cornerRadius: 14))
        .padding(.top, 4)
    }

    private func side(_ team: String, score: Int?, alignment: HorizontalAlignment) -> some View {
        VStack(alignment: alignment, spacing: 4) {
            HStack(spacing: 6) {
                TeamLogo(team: team, size: 30)
                if let score { Text("\(score)").font(.system(size: 24, weight: .bold)).monospacedDigit() }
            }
            Text(Teams.name(team) + (build.fraud(team: team) ? " 🚩" : "")).font(.subheadline.weight(.semibold))
            if let r = build.records[team] {
                Text([r.record, r.streak].compactMap { $0 }.joined(separator: " · "))
                    .font(.caption2).foregroundStyle(Color.muted).monospacedDigit()
            }
        }
    }

    // ---------- Players or game lines ----------

    enum Tab: String { case players, game }

    private func tabs(_ game: Game) -> some View {
        HStack(spacing: 6) {
            ForEach([Tab.players, .game], id: \.self) { t in
                let n = picks(in: game, tab: t)
                Button {
                    withAnimation(.snappy) { tab = t }
                } label: {
                    HStack(spacing: 4) {
                        Text(t == .players ? "Players" : "Game lines")
                        if n > 0 { Text("\(n)").font(.caption2.weight(.bold)).foregroundStyle(Color.accent) }
                    }
                    .font(.subheadline.weight(.semibold))
                    .padding(.horizontal, 14)
                    .padding(.vertical, 7)
                    .foregroundStyle(tab == t ? Color.bg : Color.text)
                    .background(tab == t ? Color.text : Color.chip, in: .capsule)
                }
                .buttonStyle(.plain)
            }
        }
    }

    /// Lines picked from this game on one tab, for the count on its button.
    private func picks(in game: Game, tab: Tab) -> Int {
        let lines = [Groups.ml(game.key), Groups.spread(game.key), Groups.total(game.key)]
        return build.picks.keys.filter { tab == .game ? lines.contains($0) : $0.hasPrefix("p|\(game.key)|") }.count
    }

    // ---------- Game lines ----------

    @ViewBuilder private func gameLines(_ game: Game) -> some View {
        Block("Moneyline") {
            HStack(spacing: 8) {
                ForEach(game.ml, id: \.ticker) { leg in
                    PriceChip(leg: leg, group: Groups.ml(game.key), game: game.key, title: "\(leg.team ?? "") ML", wide: true)
                }
            }
        }
        Block("Spread") {
            ForEach([game.away, game.home], id: \.self) { team in
                let legs = game.spread.filter { $0.team == team }
                if !legs.isEmpty {
                    LadderRow(label: team, legs: legs, group: Groups.spread(game.key), game: game.key,
                              pivot: legs.firstIndex { ($0.hcp ?? 0) < 0 }) { Fmt.handicap($0.hcp ?? 0) }
                }
            }
        }
        Block("Game total") {
            ForEach(["over", "under"], id: \.self) { dir in
                let legs = game.total.filter { $0.dir == dir }
                if !legs.isEmpty {
                    LadderRow(label: dir.capitalized, legs: legs, group: Groups.total(game.key), game: game.key,
                              pivot: legs.count / 2) { Fmt.line($0.line ?? 0) }
                }
            }
        }
    }

    // ---------- One stat, every player ----------

    @ViewBuilder private func players(_ game: Game) -> some View {
        if game.players.isEmpty {
            ContentUnavailableView("No player lines", systemImage: "list.bullet", description: Text("Kalshi hasn't listed any for this game."))
        }
        ForEach([game.away, game.home], id: \.self) { team in
            let mine = game.players.filter { $0.team == team }
            if !mine.isEmpty {
                HStack(spacing: 6) {
                    TeamLogo(team: team, size: 18)
                    Text(Teams.name(team)).font(.caption.weight(.bold)).textCase(.uppercase).kerning(0.6)
                    FraudFlag(on: build.fraud(team: team)) { build.toggleFraud(team: team) }
                        .padding(.vertical, -8)
                }
                .foregroundStyle(Color.muted)
                .padding(.top, 6)
                .padding(.leading, 4)
                ForEach(mine) { p in PlayerCard(player: p, game: game) }
            }
        }
    }
}

/// One player, as on the website's Build: name, his season's games, then a row of lines per stat.
struct PlayerCard: View {
    @Environment(BuildStore.self) private var build
    @Environment(Store.self) private var store
    let player: MenuPlayer
    let game: Game

    var body: some View {
        let fraud = build.fraud(player: player.name) || build.fraud(team: player.team)
        let tonight = store.board.game(game.key).flatMap { Names.find($0.players, player.name) }
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(player.name).font(.system(size: 16, weight: .semibold))
                if let pos = build.logs[player.id]?.pos { Text(pos).font(.caption).foregroundStyle(Color.muted) }
                FraudFlag(on: build.fraud(player: player.name)) { build.toggleFraud(player: player.name, team: player.team) }
                    .padding(.vertical, -8)
                Spacer(minLength: 4)
                if let t = tonight {
                    Text("\(t.pts) PTS · \(t.reb) REB · \(t.ast) AST · \(t.min)m")
                        .font(.caption.weight(.semibold)).foregroundStyle(Color.blue).monospacedDigit()
                }
            }
            RecentTable(log: build.logs[player.id], picked: pickedLines)
            VStack(alignment: .leading, spacing: 8) {
                ForEach(propStats.filter { player.lines[$0] != nil }, id: \.self) { stat in
                    LadderRow(label: stat, legs: player.lines[stat] ?? [], group: Groups.prop(game.key, player.name, stat), game: game.key, pivot: nil,
                              hitRate: { build.hitRate(player.name, stat, $0.line ?? 0) },
                              reached: { leg in tonight?.value(stat).map { Double($0) >= (leg.line ?? .infinity) } ?? false }) {
                        "\(Fmt.line($0.line ?? 0))+"
                    }
                }
            }
        }
        .padding(12)
        .background(Color.panel, in: .rect(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(fraud ? Color.danger.opacity(0.35) : Color.clear))
        .task { await build.loadLog(team: player.team, name: player.name) }
    }

    /// stat -> the line you picked for this player, to color the games that would have cleared it.
    private var pickedLines: [String: Double] {
        var out: [String: Double] = [:]
        for (stat, legs) in player.lines {
            if let leg = legs.first(where: { build.isPicked(Groups.prop(game.key, player.name, stat), $0.ticker) }) { out[stat] = leg.line }
        }
        return out
    }
}

/// A player's whole season (newest on top) and his averages, every stat at once, like the
/// website's table. It scrolls both ways: up and down through the games (five rows tall, the
/// half row under them says there's more) with the header and average fixed, and sideways
/// through the columns with the game column pinned. A stat with a picked line is colored per
/// game: green if that game would have won the bet, red if not.
struct RecentTable: View {
    let log: PlayerLog?
    let picked: [String: Double]
    /// The picked lines are unders: a game wins by staying below the line.
    var under = false

    /// The website's columns. FG and 3PT show made/attempted; a line picked on threes colors 3PT.
    static let columns = ["MIN", "PTS", "REB", "AST", "FG", "3PT", "STL", "BLK"]

    /// Each column at full size: "13/27" needs more room than "34".
    private static let widths: [String: CGFloat] = ["FG": 56, "3PT": 50, "STL": 36, "BLK": 36]
    private static func width(_ column: String) -> CGFloat { widths[column] ?? 38 }
    private static let tableWidth = labelWidth + columns.reduce(0) { $0 + width($1) } + CGFloat(columns.count)

    /// The grid lines: 1pt gaps between cells let this faint gray show through.
    static let rule = Color.white.opacity(0.07)
    private static let rowHeight: CGFloat = 22
    private static let labelWidth: CGFloat = 66
    private static let visibleRows = 5.5

    /// How far the columns are scrolled sideways: the game column moves back by this much, so it stays put.
    @State private var scrolledX: CGFloat = 0

    var body: some View {
        if let log, !log.games.isEmpty {
            ScrollView(.horizontal) { table(log) }
                .scrollBounceBehavior(.basedOnSize, axes: .horizontal)
                .onScrollGeometryChange(for: CGFloat.self, of: { $0.contentOffset.x + $0.contentInsets.leading }) { _, x in
                    scrolledX = max(0, x)
                }
                .clipShape(.rect(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(Self.rule))
        } else if log != nil {
            Text("No games this season yet").font(.caption).foregroundStyle(Color.muted)
        } else {
            RoundedRectangle(cornerRadius: 8).fill(Color.chip.opacity(0.4)).frame(height: 160)
        }
    }

    private func table(_ log: PlayerLog) -> some View {
            VStack(spacing: 1) {
                row(label("Games \(log.games.count)", weight: .semibold, size: 10)) { header($0) }
                ScrollView {
                    LazyVStack(spacing: 1) {
                        ForEach(Array(log.games.enumerated()), id: \.offset) { _, g in
                            row(gameLabel(g)) { c in
                                let v = c == "MIN" ? g.MIN : g.value(c)
                                let text = c == "FG" || c == "3PT" ? g.shooting(c) : v.map(String.init)
                                cell(text ?? "–", won: picked[c].flatMap { line in v.map { wins(Double($0), line) } })
                            }
                        }
                    }
                }
                .frame(width: Self.tableWidth, height: Self.bodyHeight(log.games.count))
                .scrollBounceBehavior(.basedOnSize)
                row(label("Avg", weight: .semibold)) { c in
                    cell(average(log, c) ?? "–", won: nil, muted: true)
                }
            }
            .monospacedDigit()
            .background(Self.rule)
    }

    private func wins(_ value: Double, _ line: Double) -> Bool { under ? value < line : value >= line }

    /// "31.3", or "8.4/17.7" for the shooting columns, as on the website.
    private func average(_ log: PlayerLog, _ column: String) -> String? {
        let one = { (key: String) in log.avg?[key].map { String(format: "%.1f", $0) } }
        switch column {
        case "MIN": return one("MIN")
        case "FG": return one("FGM").flatMap { m in one("FGA").map { "\(m)/\($0)" } }
        case "3PT": return one("3PM").flatMap { m in one("3PA").map { "\(m)/\($0)" } }
        default: return log.average(column).map { String(format: "%.1f", $0) }
        }
    }

    /// Up to five and a half rows: all of them when there are few, else a cut-off row that invites a scroll.
    private static func bodyHeight(_ games: Int) -> CGFloat {
        let rows = games > Int(visibleRows) ? visibleRows : Double(games)
        return rows * rowHeight + (rows.rounded(.up) - 1)
    }

    /// Every column has a fixed width, so the header, the scrolling games and the average line
    /// up. The first column is shifted back by the sideways scroll and drawn on top: pinned.
    private func row<Cell: View>(_ first: some View, @ViewBuilder cell: @escaping (String) -> Cell) -> some View {
        HStack(spacing: 1) {
            first
                .frame(width: Self.labelWidth)
                .overlay(alignment: .trailing) { Rectangle().fill(Self.rule).frame(width: 1).offset(x: 1) }
                .offset(x: scrolledX)
                .zIndex(1)
            ForEach(Self.columns, id: \.self) { c in cell(c).frame(width: Self.width(c)) }
        }
    }

    /// "@ OKC  W"
    private func gameLabel(_ g: PlayerLog.LogGame) -> some View {
        HStack(spacing: 3) {
            Text((g.at ? "@ " : "vs ") + g.opp).foregroundStyle(Color.muted)
            if let r = g.result { Text(r).font(.system(size: 9, weight: .bold)).foregroundStyle(r == "W" ? Color.accent : Color.danger) }
        }
        .font(.system(size: 11))
        .lineLimit(1)
        .frame(maxWidth: .infinity, minHeight: Self.rowHeight, alignment: .leading)
        .padding(.leading, 6)
        .background(Color.panel)
    }

    private func label(_ text: String, weight: Font.Weight = .regular, size: CGFloat = 11) -> some View {
        Text(text)
            .font(.system(size: size, weight: weight))
            .foregroundStyle(Color.muted)
            .lineLimit(1)
            .frame(maxWidth: .infinity, minHeight: Self.rowHeight, alignment: .leading)
            .padding(.leading, 6)
            .background(Color.panel)
    }

    private func header(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 10, weight: .semibold))
            .foregroundStyle(Color.muted)
            .frame(maxWidth: .infinity, minHeight: Self.rowHeight)
            .background(Color.panel)
    }

    private func cell(_ text: String, won: Bool?, muted: Bool = false) -> some View {
        let tint = won.map { $0 ? Color.accent : Color.danger }
        return Text(text)
            .font(.system(size: 12, weight: won == nil ? .regular : .bold))
            .foregroundStyle(tint ?? (muted ? Color.muted : Color.text))
            .lineLimit(1)
            .minimumScaleFactor(0.85)  // only the averages' "8.4/17.7" ever needs it
            .padding(.horizontal, 1)
            .frame(maxWidth: .infinity, minHeight: Self.rowHeight)
            .background(tint?.opacity(0.14) ?? .clear)
            .background(Color.panel)
    }
}

/// A row of price buttons that scrolls sideways, starting at `pivot` (or your pick).
struct LadderRow: View {
    @Environment(BuildStore.self) private var build
    let label: String?
    let legs: [MenuLeg]
    let group: String
    let game: String
    let pivot: Int?
    var hitRate: ((MenuLeg) -> (Int, Int)?)? = nil
    var reached: (MenuLeg) -> Bool = { _ in false }
    let title: (MenuLeg) -> String

    var body: some View {
        HStack(spacing: 8) {
            if let label {
                Text(label).font(.caption.weight(.semibold)).foregroundStyle(Color.muted)
                    .lineLimit(1).minimumScaleFactor(0.7).frame(width: 44, alignment: .leading)
            }
            ScrollViewReader { proxy in
                ScrollView(.horizontal) {
                    HStack(alignment: .top, spacing: 6) {
                        ForEach(legs, id: \.ticker) { leg in
                            VStack(spacing: 3) {
                                PriceChip(leg: leg, group: group, game: game, title: title(leg), hit: reached(leg))
                                if let hitRate { HitRateText(rate: hitRate(leg)) }
                            }
                            .id(leg.ticker)
                        }
                    }
                }
                .scrollIndicators(.hidden)
                .onAppear {
                    let start = legs.firstIndex { build.isPicked(group, $0.ticker) } ?? pivot
                    if let start, legs.indices.contains(start) { proxy.scrollTo(legs[start].ticker, anchor: .center) }
                }
            }
        }
    }
}

/// A price button: the line on top, its price below. Green when picked; a green ring once the
/// player has reached it tonight; a yellow dot on a thin market; a blue count if it's already in
/// some of your open parlays.
struct PriceChip: View {
    @Environment(BuildStore.self) private var build
    @Environment(Store.self) private var store
    let leg: MenuLeg
    let group: String
    let game: String
    let title: String
    var wide = false
    var hit = false

    var body: some View {
        let on = build.isPicked(group, leg.ticker)
        let owned = store.owned[leg.ticker] ?? 0
        Button {
            withAnimation(.snappy(duration: 0.2)) { build.toggle(leg, group: group, game: game) }
        } label: {
            VStack(spacing: 1) {
                Text(title).font(.system(size: 14, weight: .semibold))
                Text(leg.buyable ? "\(leg.ask!)¢" : "–").font(.system(size: 12)).opacity(0.75)
            }
            .monospacedDigit()
            .foregroundStyle(on ? Color.bg : Color.text)
            .frame(minWidth: 58, maxWidth: wide ? .infinity : nil)
            .padding(.horizontal, 8)
            .padding(.vertical, 7)
            .background(on ? Color.accent : Color.chip, in: .rect(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(hit && !on ? Color.accent : .clear, lineWidth: 1.5))
            .overlay(alignment: .topLeading) {
                if leg.thin { Circle().fill(Color.warn).frame(width: 5, height: 5).offset(x: 5, y: 5) }
            }
            .overlay(alignment: .topTrailing) {
                if owned > 0 {
                    Text("\(owned)").font(.system(size: 10, weight: .bold)).foregroundStyle(.white)
                        .frame(minWidth: 16, minHeight: 16)
                        .background(Color.blue, in: .circle)
                        .offset(x: 5, y: -5)
                }
            }
            .padding(.top, owned > 0 ? 5 : 0)
        }
        .buttonStyle(.plain)
        .disabled(!leg.buyable)
        .opacity(leg.buyable ? 1 : 0.4)
        .sensoryFeedback(.selection, trigger: on)
    }
}

/// Under a prop: how often that line hit on nights you bet it ("3/5"), or "–" if never.
struct HitRateText: View {
    let rate: (Int, Int)?

    var body: some View {
        Text(rate.map { "\($0.0)/\($0.1)" } ?? "–")
            .font(.system(size: 10, weight: .medium))
            .foregroundStyle(rate.map { Double($0.0) / Double($0.1) >= 0.8 ? Color.accent : Double($0.0) / Double($0.1) < 0.5 ? Color.danger : Color.muted } ?? Color.muted.opacity(0.5))
            .monospacedDigit()
    }
}

/// A titled block on the game lines page.
struct Block<Content: View>: View {
    let title: String
    @ViewBuilder let content: Content

    init(_ title: String, @ViewBuilder content: () -> Content) {
        self.title = title
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.caption.weight(.bold)).textCase(.uppercase).kerning(0.6).foregroundStyle(Color.muted)
            content
        }
        .padding(12)
        .background(Color.panel, in: .rect(cornerRadius: 14))
    }
}

/// Slip groups: one pick per group, like Kalshi's combos allow (state.js).
enum Groups {
    static func ml(_ game: String) -> String { "ml|\(game)" }
    static func spread(_ game: String) -> String { "spr|\(game)" }
    static func total(_ game: String) -> String { "tot|\(game)" }
    static func prop(_ game: String, _ player: String, _ stat: String) -> String { "p|\(game)|\(player)|\(stat)" }
}
