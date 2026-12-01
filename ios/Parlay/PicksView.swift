import SwiftUI

/// Suggested: the parlays IKB builds from your betting history. The tab is a feed, a card per
/// parlay, newest first; tapping one opens it to review its legs, set the stake and price it.
/// A notification opens its parlay directly, with the feed one step back.
struct PicksView: View {
    @Environment(PicksStore.self) private var picks
    @State private var path: [String] = []  // the open parlay's id, when one is open
    @State private var request: BetRequest?
    @State private var confirmingClear = false

    var body: some View {
        NavigationStack(path: $path) {
            feed
                .background(Color.bg)
                .navigationTitle("Suggested")
                .toolbarTitleDisplayMode(.inlineLarge)
                .toolbar { ToolbarItem(placement: .topBarTrailing) { buildButton } }
                .confirmationDialog("Clear \(picks.slips.count) suggested \(picks.slips.count == 1 ? "parlay" : "parlays")?",
                                    isPresented: $confirmingClear, titleVisibility: .visible) {
                    Button("Clear all", role: .destructive) { picks.removeAll() }
                } message: {
                    Text("They leave the feed on every device. New ones still arrive before each group of games.")
                }
                .refreshable { await picks.load() }
                .navigationDestination(for: String.self) { id in
                    if let slip = picks.slips.first(where: { $0.id == id }) {
                        SlipPage(slip: slip, request: $request)
                            .navigationTitle(slip.theme.name)
                            .navigationBarTitleDisplayMode(.inline)
                    } else {
                        ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity).background(Color.bg)
                    }
                }
        }
        .task {
            await picks.load()
            #if DEBUG
            // Screenshot runs: "-openKind yes" opens the newest Lock Overs; "-showPlayer" the first
            // parlay and its first player's card
            let args = ProcessInfo.processInfo.arguments
            if let i = args.firstIndex(of: "-openKind"), i + 1 < args.count,
               let slip = picks.slips.first(where: { ($0.kind ?? "no") == args[i + 1] }) {
                path = [slip.id]
            } else if args.contains("-showPlayer"), let first = picks.slips.first {
                path = [first.id]
            }
            #endif
        }
        // A tapped notification: open its parlay (loading it first if it's newer than what we have)
        .onChange(of: Inbox.shared.openSlip, initial: true) { _, id in
            guard let id else { return }
            Inbox.shared.openSlip = nil
            path = [id]
            if !picks.slips.contains(where: { $0.id == id }) { Task { await picks.load() } }
        }
        .sheet(item: $request) { req in
            PlaceSheet(request: req, source: .card) { _ in }
        }
    }

    @ViewBuilder private var feed: some View {
        if picks.slips.isEmpty {
            if picks.loading {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                empty
            }
        } else {
            // A List (not a stack) so each card can be swiped away
            List {
                if let error = picks.error {
                    Text(error)
                        .font(.footnote)
                        .foregroundStyle(Color.danger)
                        .feedRow()
                }
                ForEach(Day.group(picks.slips)) { day in
                    HStack {
                        Text(day.id)
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(Color.muted)
                            .textCase(.uppercase)
                        Spacer()
                        // On the top header only: clears the whole feed, every day
                        if day.id == Day.group(picks.slips).first?.id {
                            Button("Clear all") { confirmingClear = true }
                                .font(.footnote.weight(.semibold))
                                .foregroundStyle(Color.danger)
                                .buttonStyle(.plain)
                        }
                    }
                    .padding(.top, 8)
                    .padding(.horizontal, 4)
                    .feedRow()
                    ForEach(day.slips) { slip in
                        Button { path.append(slip.id) } label: { FeedCard(slip: slip) }
                            .buttonStyle(.plain)
                            .feedRow()
                            .swipeActions(edge: .trailing) {
                                Button(role: .destructive) { picks.remove(slip) } label: {
                                    Label("Remove", systemImage: "trash")
                                }
                            }
                    }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
        }
    }

    private var empty: some View {
        ContentUnavailableView {
            Label("Nothing suggested yet", systemImage: "sparkles")
        } description: {
            Text("About 35 minutes before each group of games, parlays are built from your betting history, and you get a notification for each.")
        } actions: {
            buildButton.buttonStyle(.borderedProminent).tint(.accent).foregroundStyle(Color.bg)
        }
    }

    private var buildButton: some View {
        Button {
            Task { _ = await picks.buildNow() }  // the new cards appear at the top of the feed
        } label: {
            Label(picks.building ? "Building…" : "Build now", systemImage: picks.building ? "hourglass" : "wand.and.stars")
        }
        .disabled(picks.building)
    }
}

// ---------- A parlay in the feed ----------

private extension View {
    /// A feed row draws only its card: no list background, divider or default insets.
    func feedRow() -> some View {
        listRowBackground(Color.clear)
            .listRowSeparator(.hidden)
            .listRowInsets(.init(top: 6, leading: 16, bottom: 6, trailing: 16))
    }
}

/// One day's parlays, earliest games first: the feed's sections.
private struct Day: Identifiable {
    let id: String       // "Tomorrow · Mon, Nov 30"
    let slips: [IKBSlip]

    static func group(_ slips: [IKBSlip]) -> [Day] {
        let byDay = Dictionary(grouping: slips) { SlipText.day($0) }
        let order = slips.map { SlipText.day($0) }.reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }
        return order.map { day in
            Day(id: day, slips: byDay[day, default: []].sorted {
                ($0.firstTip ?? "", $0.kindTitle) < ($1.firstTip ?? "", $1.kindTitle)
            })
        }
    }
}

/// The card answers, at a glance: what kind of parlay (its theme and rule), what to expect (the
/// odds and the payout), which games, and how much is left to decide.
private struct FeedCard: View {
    @Environment(PicksStore.self) private var picks
    let slip: IKBSlip

    var body: some View {
        let on = picks.legs(slip).count
        let review = picks.toReview(slip).count
        VStack(alignment: .leading, spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                HStack {
                    Text(slip.theme.name)
                        .font(.system(size: 20, weight: .bold))
                        .foregroundStyle(Color.text)
                    Spacer()
                    KindBadge(kind: slip.kind ?? "no")
                }
                Text(slip.theme.rule)
                    .font(.subheadline)
                    .foregroundStyle(Color.muted)
            }

            if let m = picks.multiplier(slip) {
                HStack(alignment: .firstTextBaseline) {
                    Text("1 in \(m < 10 ? m.formatted(.number.precision(.fractionLength(1))) : Int(m.rounded()).formatted())")
                        .font(.system(size: 30, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.text)
                    Spacer()
                    VStack(alignment: .trailing, spacing: 1) {
                        Text("\(dollars(picks.stake(slip))) → \(dollars(picks.stake(slip) * m))")
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(Color.accent)
                        Text("before Kalshi's markup")
                            .font(.caption2)
                            .foregroundStyle(Color.muted)
                    }
                }
            }

            Divider().overlay(Color.line)

            VStack(alignment: .leading, spacing: 3) {
                Text([slip.tipTime.map { $0.formatted(date: .omitted, time: .shortened) },
                      "\(slip.games.count) game\(slip.games.count == 1 ? "" : "s")"]
                        .compactMap { $0 }.joined(separator: " · "))
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color.text)
                Text(slip.matchups)
                    .font(.subheadline)
                    .foregroundStyle(Color.muted)
                    .lineLimit(2)
            }

            HStack(spacing: 8) {
                Badge(text: "\(on) legs", color: .accent)
                if review > 0 { Badge(text: "\(review) to review", color: .warn) }
                Spacer()
                Image(systemName: "chevron.right")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Color.muted)
            }
        }
        .padding(16)
        .background(Color.panel, in: .rect(cornerRadius: 18))
        .overlay(RoundedRectangle(cornerRadius: 18).stroke(Color.line))
        .contentShape(.rect)
    }

    /// "$3,238": whole dollars, since the markup moves the real payout far more than cents
    private func dollars(_ value: Double) -> String {
        value.formatted(.currency(code: "USD").precision(.fractionLength(0)))
    }
}

/// NO in the Build tiles' red, YES in their green, so a parlay's kind reads the same everywhere.
private struct KindBadge: View {
    let kind: String

    var body: some View {
        let color: Color = kind == "yes" ? .accent : .danger
        Text(kind.uppercased())
            .font(.caption.weight(.heavy))
            .foregroundStyle(color)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(color.opacity(0.14), in: .capsule)
    }
}

// ---------- One slip ----------

private struct SlipPage: View {
    @Environment(PicksStore.self) private var picks
    let slip: IKBSlip
    @Binding var request: BetRequest?
    @State private var showLeftOff = false
    @State private var player: IKBLeg?  // whose card is open (tap a name)

    var body: some View {
        let review = picks.toReview(slip)
        let onSlip = slip.legs.filter { picks.isOn(slip, $0) }
        let leftOff = slip.legs.filter { picks.isDecided(slip, $0) && !picks.isOn(slip, $0) }

        List {
            Section { header(review: review.count, on: onSlip.count) }
                .listRowBackground(Color.clear)
                .listRowInsets(.init(top: 4, leading: 16, bottom: 4, trailing: 16))

            if !review.isEmpty {
                Section {
                    ForEach(review) { leg in
                        ReviewCard(leg: leg, showPlayer: { player = leg }) { picks.set(slip, leg, on: $0) }
                            .swipeActions(edge: .leading) { keep(leg) }
                            .swipeActions(edge: .trailing) { drop(leg) }
                    }
                } header: {
                    HStack(alignment: .firstTextBaseline) {
                        SectionTitle(text: "To review", count: review.count, note: nil)
                        BulkButton(title: "Drop all", color: .danger) { picks.setAll(slip, review, on: false) }
                        BulkButton(title: "Keep all", color: .accent) { picks.setAll(slip, review, on: true) }
                    }
                } footer: {
                    Text("Or swipe right to keep, left to drop.").font(.caption).foregroundStyle(Color.muted)
                }
            }

            Section {
                ForEach(onSlip) { leg in
                    LegCard(leg: leg, state: .on) { player = leg }
                        .swipeActions(edge: .trailing) { drop(leg) }
                }
            } header: {
                SectionTitle(text: "On the parlay", count: onSlip.count, note: nil)
            }

            if !leftOff.isEmpty {
                Section(isExpanded: $showLeftOff) {
                    ForEach(leftOff) { leg in
                        LegCard(leg: leg, state: .off) { player = leg }
                            .swipeActions(edge: .leading) { keep(leg, label: "Add") }
                    }
                } header: {
                    Button {
                        withAnimation(.snappy) { showLeftOff.toggle() }
                    } label: {
                        SectionTitle(text: "Left off", count: leftOff.count, note: showLeftOff ? nil : "Tap to see why")
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .listStyle(.insetGrouped)
        .scrollContentBackground(.hidden)
        .listSectionSpacing(14)
        .scrollDismissesKeyboard(.interactively)
        .simultaneousGesture(TapGesture().onEnded { Keyboard.dismiss() })  // tap anywhere else to put the keyboard away
        .safeAreaInset(edge: .bottom) { PlaceBar(slip: slip, request: $request) }
        .sheet(item: $player) { PlayerSheet(leg: $0) }
        #if DEBUG
        .task { if ProcessInfo.processInfo.arguments.contains("-showPlayer") { player = slip.legs.first } }
        #endif
        .sensoryFeedback(.selection, trigger: review.count)
    }

    private func header(review: Int, on: Int) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 5) {
                Image(systemName: "sparkles")
                Text("Suggested from your betting history")
            }
            .font(.caption.weight(.semibold))
            .foregroundStyle(Color.accent)
            Text(slip.theme.name)
                .font(.system(size: 24, weight: .bold))
                .foregroundStyle(Color.text)
            Text(slip.theme.rule)
                .font(.subheadline)
                .foregroundStyle(Color.muted)
            Text([SlipText.firstGame(slip), slip.matchups].compactMap { $0 }.joined(separator: " · "))
                .font(.subheadline)
                .foregroundStyle(Color.muted)
            HStack(spacing: 8) {
                Badge(text: "\(on) on the parlay", color: .accent)
                if review > 0 { Badge(text: "\(review) to review", color: .warn) }
            }
            .padding(.top, 4)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func keep(_ leg: IKBLeg, label: String = "Keep") -> some View {
        Button { picks.set(slip, leg, on: true) } label: { Label(label, systemImage: "checkmark") }
            .tint(.accent)
    }

    private func drop(_ leg: IKBLeg) -> some View {
        Button { picks.set(slip, leg, on: false) } label: { Label("Drop", systemImage: "xmark") }
            .tint(.danger)
    }
}

// ---------- A leg ----------

/// A compact row for legs already decided: on the parlay, or left off (dimmed).
private struct LegCard: View {
    enum State { case on, off }

    let leg: IKBLeg
    let state: State
    let showPlayer: () -> Void

    /// Player on top (tap for his card), the bet and its price under it, then why.
    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                PlayerName(name: leg.player, size: 15, muted: state == .off, action: showPlayer)
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text(leg.bet).font(.system(size: 14, weight: .medium))
                    Text("\(leg.price)¢").font(.system(size: 14)).monospacedDigit().foregroundStyle(Color.muted)
                }
                .foregroundStyle(state == .off ? Color.muted : Color.text)
                Text("\(SlipText.cushion(leg.cushion)) his \(SlipText.number(leg.average)) avg")
                    .font(.caption)
                    .foregroundStyle(Color.muted)
                    .padding(.top, 1)
                ReasonTags(leg: leg).padding(.top, 3)
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, 6)
        .listRowBackground(Color.panel)
        .listRowSeparatorTint(Color.line)
    }

}

// ---------- A player's card ----------

/// A name you can tap to open his card. Only the name is the button, so swipes and the
/// Keep / Drop buttons around it work as before.
private struct PlayerName: View {
    let name: String
    let size: CGFloat
    var muted = false
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(name)
                .font(.system(size: size, weight: .semibold))
                .foregroundStyle(muted ? Color.muted : Color.text)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .buttonStyle(.plain)
    }
}

/// What a fantasy app shows when you tap a player: who he is, tonight's bet, and every game this
/// season, each colored by whether it would have won this bet.
private struct PlayerSheet: View {
    @Environment(BuildStore.self) private var build
    let leg: IKBLeg

    var body: some View {
        let log = build.logs[leg.team + "|" + leg.player]
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack(spacing: 14) {
                    Headshot(team: leg.team, name: leg.player)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(leg.player)
                            .font(.system(size: 22, weight: .bold))
                            .foregroundStyle(Color.text)
                        Text([log?.pos, SlipText.matchup(leg)].compactMap { $0 }.joined(separator: " · "))
                            .font(.subheadline)
                            .foregroundStyle(Color.muted)
                    }
                }
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(leg.bet).font(.system(size: 17, weight: .semibold)).foregroundStyle(Color.text)
                    Text("\(leg.price)¢").monospacedDigit().foregroundStyle(Color.muted)
                    Spacer()
                    Text("\(SlipText.cushion(leg.cushion)) his \(SlipText.number(leg.average)) avg")
                        .font(.caption)
                        .foregroundStyle(Color.muted)
                }
                RecentTable(log: log, picked: [leg.stat: Double(leg.line)], under: leg.side == "no")
                if let log, !log.games.isEmpty {
                    let won = log.games.filter { g in g.value(leg.stat).map { leg.side == "no" ? $0 < leg.line : $0 >= leg.line } ?? false }.count
                    Text("This bet would have won \(won) of his \(log.games.count) games.")
                        .font(.footnote)
                        .foregroundStyle(Color.muted)
                }
            }
            .padding(20)
        }
        .background(Color.bg)
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
        .task { await build.loadLog(team: leg.team, name: leg.player) }
    }
}

/// His ESPN photo, fetched through the Mac (the request carries the phone's token, which
/// AsyncImage can't add).
private struct Headshot: View {
    let team: String
    let name: String
    @State private var image: UIImage?

    var body: some View {
        ZStack {
            Circle().fill(Color.chip)
            if let image {
                Image(uiImage: image).resizable().scaledToFill()
            } else {
                Image(systemName: "person.fill").font(.title2).foregroundStyle(Color.muted)
            }
        }
        .frame(width: 64, height: 64)
        .clipShape(Circle())
        .task(id: team + name) {
            var q = URLComponents()
            q.queryItems = [URLQueryItem(name: "team", value: team), URLQueryItem(name: "name", value: name)]
            image = await API.image("/api/headshot?" + (q.percentEncodedQuery ?? ""))
        }
    }
}

// ---------- A leg to review ----------

private struct ReviewCard: View {
    let leg: IKBLeg
    let showPlayer: () -> Void
    let decide: (Bool) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    PlayerName(name: leg.player, size: 17, action: showPlayer)
                    Text(SlipText.matchup(leg)).font(.caption).foregroundStyle(Color.muted)
                }
                Spacer(minLength: 8)
                Text("\(leg.price)¢")
                    .font(.system(size: 15, weight: .bold))
                    .monospacedDigit()
                    .foregroundStyle(Color.text)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(Color.chip, in: .capsule)
            }
            HStack(spacing: 8) {
                Text(leg.bet)
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundStyle(Color.text)
                Text("\(SlipText.cushion(leg.cushion)) his \(SlipText.number(leg.average)) avg")
                    .font(.caption)
                    .foregroundStyle(Color.muted)
            }
            ReasonTags(leg: leg)
            HStack(spacing: 10) {
                Button { decide(false) } label: {
                    Label("Drop", systemImage: "xmark").frame(maxWidth: .infinity)
                }
                .buttonStyle(.bordered)
                .tint(.danger)
                .foregroundStyle(Color.danger)  // icon too, not the app's green accent
                Button { decide(true) } label: {
                    Label("Keep", systemImage: "checkmark").frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .tint(.accent)
                .foregroundStyle(Color.bg)
            }
            .font(.subheadline.weight(.semibold))
            .padding(.top, 2)
        }
        .padding(14)
        .background(Color.panel, in: .rect(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Color.line))
        .listRowBackground(Color.clear)
        .listRowSeparator(.hidden)
        .listRowInsets(.init(top: 5, leading: 16, bottom: 5, trailing: 16))
    }
}

/// A leg's tags: who's out that touches him (blue notes, tap for details), then the reasons:
/// the record in gray, warnings in yellow, an "out" reason in red. They wrap rather than truncate.
private struct ReasonTags: View {
    let leg: IKBLeg

    /// A note already spelled out by a reason ("Adams out tonight") isn't repeated.
    private var notes: [IKBLeg.Note] {
        leg.notes.filter { note in !leg.reasons.contains { $0.hasPrefix(note.label) } }
    }

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 6) { tags }
            VStack(alignment: .leading, spacing: 4) { tags }
        }
    }

    @ViewBuilder private var tags: some View {
        ForEach(leg.flags, id: \.self) { flag in
            // An HStack, not a Label: inside a List row, iOS gives a Label's icon its own
            // column, which squeezed the text out of this chip
            HStack(spacing: 4) {
                Image(systemName: "flag.fill")
                Text(flag)
            }
            .font(.caption2.weight(.bold))
            .foregroundStyle(Color.danger)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(Color.danger.opacity(0.15), in: .capsule)
            .fixedSize()
        }
        ForEach(notes, id: \.self) { NoteChip(note: $0) }
        ForEach(Array(leg.reasons.enumerated()), id: \.offset) { i, reason in
            let color: Color = leg.tier == .out ? .danger : i > 0 ? .warn : .muted
            Text(reason)
                .font(.caption2.weight(.semibold))
                .foregroundStyle(color)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(color.opacity(0.12), in: .capsule)
                .fixedSize()
        }
    }
}

/// "Adams out": a fact, not a warning. Tapping it says who, how much he plays, and for how long.
private struct NoteChip: View {
    let note: IKBLeg.Note
    @State private var open = false

    var body: some View {
        Button { open = true } label: {
            Text(note.label)
                .font(.caption2.weight(.semibold))
                .foregroundStyle(Color.blue)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(Color.blue.opacity(0.12), in: .capsule)
                .fixedSize()
        }
        .buttonStyle(.plain)
        .popover(isPresented: $open) {
            Text(note.detail)
                .font(.footnote)
                .foregroundStyle(Color.text)
                .padding(12)
                .presentationCompactAdaptation(.popover)
        }
    }
}

private struct BulkButton: View {
    let title: String
    let color: Color
    let action: () -> Void

    var body: some View {
        Button(title, action: action)
            .font(.caption.weight(.semibold))
            .foregroundStyle(color)
            .padding(.horizontal, 10)
            .padding(.vertical, 4)
            .background(color.opacity(0.14), in: .capsule)
            .buttonStyle(.plain)
            .textCase(nil)
    }
}

// ---------- Stake and Place ----------

private struct PlaceBar: View {
    @Environment(PicksStore.self) private var picks
    let slip: IKBSlip
    @Binding var request: BetRequest?
    @State private var stakeText = ""
    @FocusState private var typing: Bool

    static let quickStakes: [Double] = [25, 50, 100]

    var body: some View {
        let legs = picks.legs(slip).count
        let stake = picks.stake(slip)
        VStack(spacing: 10) {
            HStack(spacing: 8) {
                stakeField(stake)
                ForEach(Self.quickStakes, id: \.self) { x in
                    Button(Fmt.usd(x).replacingOccurrences(of: ".00", with: "")) {
                        picks.setStake(slip, x)
                        picks.saveStake(slip)
                        stakeText = SlipText.amount(x)
                        typing = false
                    }
                    .font(.footnote.weight(.semibold))
                    .buttonStyle(.bordered)
                    .tint(stake == x ? .accent : .muted)
                }
                Spacer(minLength: 0)
            }
            if let m = picks.multiplier(slip) {
                Text("Legs multiplied: \(SlipText.multiple(m)) · up to \(Fmt.usd(stake * m)) before Kalshi's markup")
                    .font(.caption)
                    .foregroundStyle(Color.muted)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            Button {
                typing = false
                request = picks.request(slip)
            } label: {
                Text(legs == 0 ? "Keep at least 1 leg" : "Price \(legs)-leg parlay · \(Fmt.usd(stake))")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent)
            .tint(.accent)
            .foregroundStyle(Color.bg)
            .disabled(legs == 0)
        }
        .padding(.horizontal, 16)
        .padding(.top, 12)
        .padding(.bottom, 8)
        .background(.bar)
        .overlay(alignment: .top) { Rectangle().fill(Color.line).frame(height: 1) }
        .onAppear {
            stakeText = SlipText.amount(stake)
            #if DEBUG
            // Screenshot runs: open the stake keyboard so its layout can be checked
            if ProcessInfo.processInfo.arguments.contains("-focusStake") { typing = true }
            #endif
        }
        .onChange(of: slip.id) { stakeText = SlipText.amount(picks.stake(slip)) }
    }

    private func stakeField(_ stake: Double) -> some View {
        HStack(spacing: 2) {
            Text("$").foregroundStyle(Color.muted).fixedSize()  // never squeezed by the field
            TextField(SlipText.amount(slip.stake), text: $stakeText)
                .keyboardType(.decimalPad)
                .focused($typing)
                .frame(width: 56)
                .onChange(of: stakeText) { _, t in
                    if let v = Double(t), v >= 1 { picks.setStake(slip, v) }
                }
                .onChange(of: typing) { _, on in
                    guard !on else { return }
                    stakeText = SlipText.amount(picks.stake(slip))
                    picks.saveStake(slip)  // done typing: tell the Mac, so the website shows it too
                }
        }
        .font(.subheadline.weight(.bold))
        .monospacedDigit()
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .background(Color.chip, in: .rect(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.line))
        .contentShape(.rect)
        .onTapGesture { typing = true }
    }
}

// ---------- Small pieces ----------

private struct SectionTitle: View {
    let text: String
    let count: Int
    let note: String?

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Text(text).font(.subheadline.weight(.semibold)).foregroundStyle(Color.text)
            Text("\(count)").font(.subheadline).foregroundStyle(Color.muted).monospacedDigit()
            Spacer(minLength: 0)
            if let note { Text(note).font(.caption).foregroundStyle(Color.muted) }
        }
        .textCase(nil)
    }
}

private struct Badge: View {
    let text: String
    let color: Color

    var body: some View {
        Text(text)
            .font(.caption.weight(.semibold))
            .foregroundStyle(color)
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(color.opacity(0.14), in: .capsule)
    }
}

enum SlipText {
    /// "Tomorrow · Mon, Nov 30": the feed's section for this parlay's games
    static func day(_ slip: IKBSlip) -> String {
        guard let tip = slip.tipTime else { return "Earlier" }
        let date = tip.formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day())
        let calendar = Calendar.current
        if calendar.isDateInToday(tip) { return "Today · \(date)" }
        if calendar.isDateInTomorrow(tip) { return "Tomorrow · \(date)" }
        return date
    }

    /// "WAS at CHA" from the game key ("26NOV30WASCHA"), his team first when he's away
    static func matchup(_ leg: IKBLeg) -> String {
        let key = leg.game
        guard key.count >= 6 else { return leg.team }
        let away = String(key.suffix(6).prefix(3)), home = String(key.suffix(3))
        return leg.team == home ? "\(home) vs \(away)" : "\(away) at \(home)"
    }

    /// "First game 4:00 PM"
    static func firstGame(_ slip: IKBSlip) -> String? {
        slip.tipTime.map { "First game \($0.formatted(date: .omitted, time: .shortened))" }
    }

    /// 2.13 -> "2.1×"
    static func cushion(_ x: Double) -> String { String(format: "%.1f×", x) }

    /// 11.5 -> "11.5", 4.0 -> "4"
    static func number(_ x: Double) -> String { x == x.rounded() ? String(Int(x)) : String(format: "%.1f", x) }

    /// 50 -> "50", 7.5 -> "7.50"
    static func amount(_ x: Double) -> String { x == x.rounded() ? String(Int(x)) : String(format: "%.2f", x) }

    /// 148.6 -> "149×", 3.21 -> "3.2×"
    static func multiple(_ x: Double) -> String { x >= 10 ? "\(Int(x.rounded()))×" : String(format: "%.1f×", x) }
}
