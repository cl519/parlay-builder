import SwiftUI

// Rebuilding a parlay on its card, as on the website (web/js/bets.js): tap a leg to move it to
// another line or drop it, then Replace… prices and places the result as a NEW bet. The old
// parlay keeps riding; cash it out on the website if you want out of it.

/// What Replace… would buy for a parlay as you've edited it.
struct Rebet {
    var legs: [BetRequest.Line]
    var drops: Int
    var adjusts: Int
    var alreadyHit: Int   // left out: they're done (unless moved to a higher line)
}

extension Store {
    /// The line a leg was moved to, while it's still on the board.
    func target(_ p: Parlay, _ leg: Leg, _ build: BuildStore) -> MenuLeg? {
        adjusted[p.ticker]?[leg.ticker].flatMap { build.lineIndex[$0] }
    }

    /// Legs for the new parlay (bets.js replacementLegs): not dropped, not out, and still to go,
    /// each on its new line if you picked one. A leg that already hit is left out, unless you
    /// moved it to a higher line it hasn't reached (10+ hit, now 15+); that works even after
    /// Kalshi settled the original line.
    func rebet(_ p: Parlay, _ build: BuildStore) -> Rebet {
        let drops = dropped[p.ticker] ?? []
        var legs: [BetRequest.Line] = []
        var alreadyHit = 0
        for l in p.legs {
            let t = target(p, l, build)
            if board.won(l) && t == nil { alreadyHit += 1 }
            guard !drops.contains(l.ticker), board.outReason(l) == nil else { continue }
            if let t {
                if !board.missed(l) { legs.append(.init(ticker: t.ticker, label: t.label)) }
            } else if board.isOpen(l), l.status == "active", !board.reached(l), let buy = l.buyTicker {
                legs.append(.init(ticker: buy, label: l.label))
            }
        }
        let adjusts = (adjusted[p.ticker] ?? [:]).keys.filter { !drops.contains($0) }.count
        return Rebet(legs: legs, drops: drops.count, adjusts: adjusts, alreadyHit: alreadyHit)
    }
}

enum LineText {
    /// A chip's title: "+5.5", "O 220.5", "U 25", "25+".
    static func chip(_ l: MenuLeg) -> String {
        if let h = l.hcp { return Fmt.handicap(h) }
        if let d = l.dir { return "\(d == "over" ? "O" : "U") \(Fmt.line(l.line ?? 0))" }
        return l.under == true ? "U \(Fmt.line(l.line ?? 0))" : "\(Fmt.line(l.line ?? 0))+"
    }

    /// "Stephon Castle 15+ → 10+ PTS", "Over 225.5 → 219.5", "BOS −7.5 → −3.5"
    static func adjusted(_ leg: Leg, _ t: MenuLeg) -> String {
        if let player = leg.player, let stat = leg.stat, let a = leg.line, let b = t.line {
            return t.under == true ? "\(player) under \(Fmt.line(a)) → under \(Fmt.line(b)) \(stat)"
                : "\(player) \(Fmt.line(a))+ → \(Fmt.line(b))+ \(stat)"
        }
        return "\(leg.label) → \(leg.kind == "total" ? Fmt.line(t.line ?? 0) : chip(t))"
    }
}

/// Under a tapped leg: its other lines as chips (yours marked with a dot), and Drop leg.
struct LineEditor: View {
    @Environment(Store.self) private var store
    @Environment(BuildStore.self) private var build
    let parlay: Parlay
    let leg: Leg
    let lines: [MenuLeg]

    var body: some View {
        let dropped = store.isDropped(parlay, leg)
        let chosen = store.adjusted[parlay.ticker]?[leg.ticker] ?? leg.buyTicker
        VStack(alignment: .leading, spacing: 8) {
            ScrollViewReader { proxy in
                ScrollView(.horizontal) {
                    HStack(spacing: 6) {
                        ForEach(lines, id: \.ticker) { l in
                            chip(l, on: l.ticker == chosen && !dropped).id(l.ticker)
                        }
                    }
                    .padding(.vertical, 2)
                }
                .scrollIndicators(.hidden)
                .onAppear { if let chosen { proxy.scrollTo(chosen, anchor: .center) } }
            }
            side(dropped)
        }
        .padding(.horizontal, 10)
        .padding(.bottom, 10)
    }

    private func chip(_ l: MenuLeg, on: Bool) -> some View {
        let mine = l.ticker == leg.buyTicker  // always pickable: picking it undoes the change
        let blocked = !mine && (!l.buyable || reached(l))
        return Button {
            withAnimation(.snappy(duration: 0.2)) { store.adjust(parlay, leg, to: l.ticker) }
        } label: {
            VStack(spacing: 1) {
                Text(LineText.chip(l) + (mine ? " ·" : "")).font(.system(size: 14, weight: .semibold))
                Text(l.buyable ? "\(l.ask!)¢" : "–").font(.system(size: 12)).opacity(0.75)
            }
            .monospacedDigit()
            .foregroundStyle(on ? Color.bg : Color.text)
            .frame(minWidth: 58)
            .padding(.horizontal, 8)
            .padding(.vertical, 7)
            .background(on ? Color.accent : Color.chip, in: .rect(cornerRadius: 10))
            .overlay(alignment: .topLeading) {
                if l.thin { Circle().fill(Color.warn).frame(width: 5, height: 5).offset(x: 5, y: 5) }
            }
        }
        .buttonStyle(.plain)
        .disabled(blocked)
        .opacity(blocked ? 0.4 : 1)
        .sensoryFeedback(.selection, trigger: on)
    }

    /// Already past this line tonight: a "yes" that's done, or an under that already lost.
    private func reached(_ l: MenuLeg) -> Bool {
        guard let stat = l.stat, let line = l.line, let v = store.board.stats(leg)?.value(stat) else { return false }
        return Double(v) >= line
    }

    /// A leg that already hit is left out of a new parlay anyway, and its own line is often settled
    /// and off the board, so a button takes it back to the original instead of a chip.
    @ViewBuilder private func side(_ dropped: Bool) -> some View {
        if !store.board.won(leg) {
            Button(dropped ? "Keep leg" : "Drop leg") {
                withAnimation(.snappy) { store.toggleDrop(parlay, leg) }
            }
            .font(.footnote.weight(.semibold))
            .buttonStyle(.bordered)
            .tint(dropped ? .accent : .danger)
        } else if store.target(parlay, leg, build) != nil, let buy = leg.buyTicker {
            Button("Keep \(leg.player != nil ? "\(Fmt.line(leg.line ?? 0))+" : "original")") {
                withAnimation(.snappy) { store.adjust(parlay, leg, to: buy) }
            }
            .font(.footnote.weight(.semibold))
            .buttonStyle(.bordered)
            .tint(.muted)
        } else {
            Text("Hit · pick a higher line to keep it in a new parlay").font(.caption).foregroundStyle(Color.muted)
        }
    }
}

/// At the bottom of a card you've edited: what the new parlay is, its stake, Undo and Replace….
struct RebetFooter: View {
    @Environment(Store.self) private var store
    @Environment(BuildStore.self) private var build
    let parlay: Parlay
    @State private var request: BetRequest?
    /// What's in the stake box. Its own text, so the 20-second refresh can't rewrite it while you
    /// type (an empty box would snap back to the last number it could read).
    @State private var stakeText = ""
    @FocusState private var typing: Bool

    static let quickStakes: [Double] = [5, 10, 25]

    var body: some View {
        let r = store.rebet(parlay, build)
        let ok = r.legs.count >= 2
        VStack(alignment: .leading, spacing: 10) {
            let hitNote = r.alreadyHit > 0 ? " · \(r.alreadyHit) already hit, left out" : ""
            Text("\(Text(summary(r)).foregroundStyle(Color.text)) → new \(Text("\(r.legs.count)-leg").bold().foregroundStyle(Color.text)) parlay\(hitNote)")
                .font(.footnote)
                .foregroundStyle(Color.muted)
            HStack(spacing: 8) {
                stakeField
                ForEach(Self.quickStakes, id: \.self) { x in
                    Button("$\(Int(x))") {
                        store.stakes[parlay.ticker] = x
                        stakeText = Self.text(x)
                        typing = false
                    }
                        .font(.footnote.weight(.semibold))
                        .buttonStyle(.bordered)
                        .tint(stake == x ? .accent : .muted)
                }
                Spacer(minLength: 0)
            }
            HStack(spacing: 8) {
                Button("Undo") { withAnimation(.snappy) { store.clearEdits(parlay) } }
                    .buttonStyle(.bordered)
                    .tint(.muted)
                Button {
                    request = BetRequest(legs: r.legs, stake: max(stake, 1))
                } label: {
                    Text(ok ? "Replace… · \(Fmt.usd(max(stake, 1)))" : "Need 2+ legs")
                        .font(.subheadline.weight(.bold))
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .tint(.accent)
                .foregroundStyle(Color.bg)
                .disabled(!ok)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .background(Color.accent.opacity(0.06))
        .overlay(alignment: .top) { Rectangle().fill(Color.line).frame(height: 1) }
        .sheet(item: $request) { req in
            PlaceSheet(request: req, source: .card) { _ in store.clearEdits(parlay) }
        }
    }

    private var stake: Double { store.stakes[parlay.ticker] ?? Store.defaultStake }

    private var stakeField: some View {
        HStack(spacing: 2) {
            Text("$").foregroundStyle(Color.muted).fixedSize()
            TextField(Self.text(Store.defaultStake), text: $stakeText)
                .keyboardType(.decimalPad)
                .focused($typing)
                .frame(width: 54)
                .onChange(of: stakeText) { _, t in
                    if let v = Double(t), v > 0 { store.stakes[parlay.ticker] = v }
                }
                // Done, or tapping away: show the amount that will be bet (an empty box keeps the last one)
                .onChange(of: typing) { _, on in if !on { stakeText = Self.text(stake) } }
        }
        .onAppear { if stakeText.isEmpty { stakeText = Self.text(stake) } }
        .contentShape(.rect)
        .onTapGesture { typing = true }
        .font(.subheadline.weight(.bold))
        .monospacedDigit()
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .background(Color.chip, in: .rect(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.line))
    }

    /// 5 -> "5", 7.5 -> "7.50"
    static func text(_ x: Double) -> String { x == x.rounded() ? String(Int(x)) : String(format: "%.2f", x) }

    /// "Drop 1 leg, adjust 2"
    private func summary(_ r: Rebet) -> String {
        let parts = [r.drops > 0 ? "drop \(r.drops) leg\(r.drops == 1 ? "" : "s")" : nil,
                     r.adjusts > 0 ? "adjust \(r.adjusts)" : nil].compactMap { $0 }.joined(separator: ", ")
        return parts.prefix(1).uppercased() + parts.dropFirst()
    }
}
