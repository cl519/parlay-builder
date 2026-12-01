import SwiftUI
import UIKit

/// Pinned above the tab bar while the slip has legs: how many, what it pays. Tap to open the slip.
struct SlipBar: View {
    @Environment(BuildStore.self) private var build
    let open: () -> Void

    var body: some View {
        Button(action: open) {
            HStack(spacing: 10) {
                Text("\(build.picks.count)")
                    .font(.subheadline.weight(.bold))
                    .foregroundStyle(Color.bg)
                    .frame(minWidth: 26, minHeight: 26)
                    .background(Color.accent, in: .circle)
                VStack(alignment: .leading, spacing: 1) {
                    Text("Bet slip").font(.subheadline.weight(.semibold)).foregroundStyle(Color.text)
                    Text(summary).font(.caption).foregroundStyle(Color.muted).monospacedDigit()
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.up").font(.subheadline.weight(.semibold)).foregroundStyle(Color.muted)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .background(Color.panel2, in: .rect(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(Color.line))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 12)
        .padding(.bottom, 6)
    }

    private var summary: String {
        switch build.pricing {
        case .priced(let q): "\(Fmt.usd(build.stake)) → \(Fmt.usd(q.payout)) · \(Fmt.multiple(q.price))"
        case .loading: "\(Fmt.usd(build.stake)) · pricing…"
        case .failed: "No price yet"
        case .none: Fmt.usd(build.stake)
        }
    }
}

/// The slip: your legs, the stake, the live price, and Place bet.
struct SlipSheet: View {
    @Environment(BuildStore.self) private var build
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var placing: BetRequest?
    @FocusState private var editingStake: Bool

    static let quickStakes: [Double] = [5, 10, 25, 50]

    var body: some View {
        NavigationStack {
            List {
                // Stake and what it pays first: at half height that's what shows above Place bet
                stakeSection
                priceSection
                legs
            }
            .listStyle(.insetGrouped)
            .scrollContentBackground(.hidden)
            .background(Color.bg)
            .navigationTitle("Bet slip")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Clear", role: .destructive) { build.clear(); dismiss() }.tint(.danger)
                }
                ToolbarItem(placement: .topBarTrailing) { Button("Done") { dismiss() } }
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("Done") { editingStake = false }
                }
            }
            .safeAreaInset(edge: .bottom) { placeButton }
            .sheet(item: $placing) { req in
                PlaceSheet(request: req, source: .slip) { clearSlip in if clearSlip { build.clear(); dismiss() } }
            }
        }
        .presentationDetents([.medium, .large])
        .presentationBackground(Color.bg)
        .onChange(of: build.picks.isEmpty) { _, empty in if empty { dismiss() } }
        .onAppear { build.scheduleQuote() }
    }

    // ---------- Legs ----------

    private var legs: some View {
        Section {
            ForEach(build.slip, id: \.group) { item in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.pick.label).font(.system(size: 15, weight: .semibold))
                        Text(gameLabel(item.pick.game)).font(.caption).foregroundStyle(Color.muted)
                    }
                    Spacer()
                    if let ask = item.pick.ask { Text("\(ask)¢").monospacedDigit().foregroundStyle(Color.muted) }
                    if let n = store.owned[item.pick.ticker], n > 0 {
                        Text("in \(n)").font(.caption2.weight(.bold)).foregroundStyle(Color.blue)
                    }
                }
                .listRowBackground(Color.panel)
            }
            .onDelete { rows in
                let groups = rows.map { build.slip[$0].group }
                withAnimation { groups.forEach(build.remove) }
            }
        } header: {
            Text("\(build.picks.count) \(build.picks.count == 1 ? "leg" : "legs") · swipe to remove")
        }
    }

    private func gameLabel(_ key: String) -> String {
        guard let g = build.game(key) else { return key }
        return "\(Teams.name(g.away)) @ \(Teams.name(g.home))"
    }

    // ---------- Stake ----------

    /// A field that looks like one (box, pencil, hint) so it's clear you can type any amount,
    /// with one-tap amounts under it.
    private var stakeSection: some View {
        @Bindable var build = build
        return Section {
            VStack(spacing: 10) {
                HStack(spacing: 6) {
                    Text("$").foregroundStyle(Color.muted)
                    TextField("Amount", value: $build.stake, format: .number.precision(.fractionLength(0...2)))
                        .keyboardType(.decimalPad)
                        .focused($editingStake)
                    Spacer(minLength: 4)
                    if !editingStake {
                        Label("Tap to type any amount", systemImage: "pencil")
                            .font(.caption)
                            .foregroundStyle(Color.muted)
                    }
                }
                .font(.system(size: 22, weight: .bold))
                .monospacedDigit()
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(Color.chip, in: .rect(cornerRadius: 10))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(editingStake ? Color.accent : Color.line, lineWidth: editingStake ? 1.5 : 1))
                .contentShape(.rect)
                .onTapGesture { editingStake = true }

                HStack(spacing: 8) {
                    ForEach(Self.quickStakes, id: \.self) { x in
                        Button {
                            build.stake = x
                            editingStake = false
                        } label: {
                            Text("$\(Int(x))").font(.subheadline.weight(.semibold)).frame(maxWidth: .infinity)
                        }
                        .buttonStyle(.bordered)
                        .tint(build.stake == x ? .accent : .muted)
                    }
                }
            }
            .padding(.vertical, 4)
            .listRowBackground(Color.panel)
        } header: {
            Text("Stake, fees included")
        }
    }

    // ---------- Live price ----------

    @ViewBuilder private var priceSection: some View {
        Section {
            switch build.pricing {
            case .none:
                EmptyView()
            case .loading:
                HStack { ProgressView(); Text("Asking market makers…").foregroundStyle(Color.muted) }
                    .listRowBackground(Color.panel)
            case .failed(let message):
                Label(message, systemImage: "exclamationmark.triangle").foregroundStyle(Color.warn).font(.subheadline)
                    .listRowBackground(Color.panel)
            case .priced(let q):
                row("Price", Fmt.cents(q.price))
                row("Chance · multiplier", "\(Fmt.percent(q.price)) · \(Fmt.multiple(q.price))")
                row("Cost + fee", "\(Fmt.usd(q.principal)) + \(Fmt.usd(q.fee))")
                row("To win", Fmt.usd(q.payout), color: .accent, bold: true)
                if let naive = build.naive {
                    row("Legs multiplied", Fmt.cents(naive), muted: true)
                    let markup = q.price / naive
                    if markup >= BuildStore.floorMarkup {
                        Text("At the makers' price floor: you're paying \(Int(markup.rounded()))x what these legs multiply to, so more legs add risk but barely raise the payout.")
                            .font(.caption).foregroundStyle(Color.warn)
                            .listRowBackground(Color.warn.opacity(0.1))
                    }
                }
            }
        } header: {
            HStack {
                Text("Live price")
                Spacer()
                if let balance = store.balance { Text("Balance \(Fmt.usd(balance))").monospacedDigit() }
            }
        } footer: {
            Text("Updates a second after the slip changes. Nothing is charged until you confirm.")
        }
    }

    private func row(_ k: String, _ v: String, color: Color = .text, bold: Bool = false, muted: Bool = false) -> some View {
        HStack {
            Text(k).foregroundStyle(muted ? Color.muted : Color.text)
            Spacer()
            Text(v).monospacedDigit().foregroundStyle(muted ? Color.muted : color).fontWeight(bold ? .bold : .regular)
        }
        .font(bold ? .headline : .subheadline)
        .listRowBackground(Color.panel)
    }

    private var placeButton: some View {
        Button {
            editingStake = false
            placing = build.request
        } label: {
            Text(build.picks.count == 1 ? "Place single bet · \(Fmt.usd(build.stake))" : "Place bet · \(Fmt.usd(build.stake))")
                .font(.headline)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 6)
        }
        .buttonStyle(.borderedProminent)
        .tint(.accent)
        .foregroundStyle(Color.bg)
        .disabled(build.picks.isEmpty || build.stake < 1)
        .padding(.horizontal, 16)
        .padding(.bottom, 8)
    }
}

/// Place a bet, as on the website: get a held price, show exactly what fills, then Confirm buys
/// at exactly that price (or better for a single), or nothing.
struct PlaceSheet: View {
    @Environment(BuildStore.self) private var build
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var phase
    /// What to price, fixed when you tapped Place bet / Replace….
    let request: BetRequest
    /// The slip offers Keep / Clear slip after a fill; a rebuilt card just closes.
    enum Source { case slip, card }
    let source: Source
    /// After a fill: true = clear the slip (or the card's edits), false = keep building on it.
    let onPlaced: (Bool) -> Void

    enum Step {
        case pricing
        case confirm(Quote, heldAt: Date)
        case placing
        case placed(PlaceResult)
        case failed(String, retry: Bool)
    }

    @State private var step = Step.pricing
    /// The held price on Kalshi; released if you back out, so it doesn't block a fresh price.
    @State private var pendingID: String?
    /// Left the app while confirming: the held price was released, so get a fresh one on return.
    @State private var repriceOnReturn = false
    static let holdSeconds: TimeInterval = 120

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                ScrollView { content.padding(16) }
                actions.padding(16)
            }
            .background(Color.bg)
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
        }
        .presentationDetents([.medium, .large])
        .presentationBackground(Color.bg)
        .interactiveDismissDisabled(isPlacing)
        .task { await prepare() }
        .onDisappear { release() }
        .onChange(of: phase) { _, p in
            if p != .active {
                if case .confirm = step { repriceOnReturn = true }
                release()
            } else if repriceOnReturn {
                repriceOnReturn = false
                Task { await prepare() }
            }
        }
    }

    private var isPlacing: Bool { if case .placing = step { true } else { false } }

    private var title: String {
        switch step {
        case .pricing: "Getting live price…"
        case .confirm(let q, _): q.isSingle ? "Confirm single bet" : "Confirm bet"
        case .placing: "Placing bet…"
        case .placed: "Bet placed"
        case .failed: "Not placed"
        }
    }

    // ---------- Steps ----------

    private func prepare() async {
        step = .pricing
        build.holding = true
        do {
            let q: Quote = try await API.post("/api/prepare", request.body)
            pendingID = q.betId
            step = .confirm(q, heldAt: .now)
        } catch {
            build.holding = false
            step = .failed(error.localizedDescription, retry: true)
        }
    }

    private func confirm() async {
        guard let id = pendingID else {
            step = .failed("That price was let go. Get a fresh one to place the bet.", retry: true)
            return
        }
        pendingID = nil
        step = .placing
        defer { build.holding = false }
        do {
            let r: PlaceResult = try await API.post("/api/place", BetIDBody(bet_id: id))
            if r.status == "executed" && r.filled > 0 {
                step = .placed(r)
                Task { await store.refresh(relayout: true) }
            } else {
                step = .failed("The order didn't fill (\(r.status ?? "unknown")\(r.reason.map { ": " + $0 } ?? "")). Nothing was charged. Try again for a fresh price.", retry: true)
            }
        } catch let e as API.Failure {
            step = .failed(e.retry ? "\(e.localizedDescription) Prices move fast during live games." : e.localizedDescription, retry: e.retry)
        } catch {
            step = .failed(error.localizedDescription, retry: false)
        }
    }

    private func release() {
        build.holding = false
        guard let id = pendingID else { return }
        pendingID = nil
        Task { let _: OK? = try? await API.post("/api/cancel", BetIDBody(bet_id: id)) }
    }

    // ---------- What's shown ----------

    @ViewBuilder private var content: some View {
        switch step {
        case .pricing:
            VStack(spacing: 14) {
                ProgressView().controlSize(.large)
                Text(request.legs.count == 1 ? "Checking what \(Fmt.usd(request.stake)) buys on the order book."
                     : "Asking market makers to price \(request.legs.count) legs for \(Fmt.usd(request.stake)).")
                Text("Nothing is charged yet.").foregroundStyle(Color.muted)
            }
            .font(.subheadline)
            .multilineTextAlignment(.center)
            .frame(maxWidth: .infinity)
            .padding(.top, 30)
        case .confirm(let q, let heldAt):
            VStack(spacing: 10) {
                if q.isSingle, let only = request.legs.first {
                    kv("Bet", only.label)
                } else {
                    kv("Legs", "\(q.legs)")
                    // From a card the slip isn't behind this sheet: say what's being bought
                    if source == .card { legList }
                }
                kv("Price per contract", Fmt.cents(q.price))
                Text(q.isSingle ? "average · never pays more than \(Fmt.cents(q.limit ?? q.price))"
                     : [q.naive.map { "legs multiplied: \(Fmt.cents($0))" }, q.quotes.map { "best of \($0) quotes" }].compactMap { $0 }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(Color.muted).frame(maxWidth: .infinity, alignment: .trailing)
                kv("Contracts", String(format: "%.2f", q.contracts))
                kv("Cost + fee", "\(Fmt.usd(q.principal)) + \(Fmt.usd(q.fee))")
                Divider().overlay(Color.line)
                kv(q.isSingle ? "Up to" : "Total charged", Fmt.usd(q.total), bold: true)
                kv(q.isSingle ? "Pays if it hits" : "Pays if every leg hits", Fmt.usd(q.payout), color: .accent, bold: true)
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    let left = max(0, Int(Self.holdSeconds - ctx.date.timeIntervalSince(heldAt)))
                    Text(q.isSingle ? "Buys at these prices or better. If someone buys first, you get fewer contracts and pay less; never a higher price."
                         : left > 0 ? "Price held for \(left / 60):\(String(format: "%02d", left % 60)). You'll get exactly this price or nothing."
                         : "This price has expired. Get a new one.")
                        .font(.caption)
                        .foregroundStyle(left > 0 ? Color.muted : Color.warn)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .monospacedDigit()
                }
                .padding(.top, 4)
            }
        case .placing:
            ProgressView().controlSize(.large).frame(maxWidth: .infinity).padding(.top, 40)
        case .placed(let r):
            VStack(spacing: 10) {
                Image(systemName: "checkmark.circle.fill").font(.system(size: 44)).foregroundStyle(Color.accent).padding(.bottom, 6)
                let partial = r.requested.map { r.filled < $0 ? String(format: " of %.2f", $0) : "" } ?? ""
                kv("Filled", String(format: "%.2f", r.filled) + partial + " contracts")
                kv("Price", Fmt.cents(r.price))
                kv("Fee", Fmt.usd(r.fee))
                kv("Pays if it hits", Fmt.usd(r.filled), color: .accent, bold: true)
            }
            .onAppear { UINotificationFeedbackGenerator().notificationOccurred(.success) }
        case .failed(let message, _):
            Label(message, systemImage: "exclamationmark.triangle.fill")
                .foregroundStyle(Color.warn)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.top, 10)
        }
    }

    private var legList: some View {
        VStack(alignment: .leading, spacing: 3) {
            ForEach(Array(request.legs.enumerated()), id: \.offset) { _, l in
                Text("· " + l.label).font(.caption).foregroundStyle(Color.muted).lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Color.panel, in: .rect(cornerRadius: 10))
    }

    private func kv(_ k: String, _ v: String, color: Color = .text, bold: Bool = false) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(k).foregroundStyle(Color.muted)
            Spacer()
            Text(v).foregroundStyle(color).fontWeight(bold ? .bold : .regular).multilineTextAlignment(.trailing)
        }
        .font(bold ? .headline : .subheadline)
        .monospacedDigit()
    }

    @ViewBuilder private var actions: some View {
        HStack(spacing: 10) {
            switch step {
            case .pricing, .placing:
                button("Cancel", primary: false) { dismiss() }.disabled(isPlacing)
            case .confirm(let q, let heldAt):
                button("Cancel", primary: false) { dismiss() }
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    if ctx.date.timeIntervalSince(heldAt) < Self.holdSeconds {
                        button("Confirm \(Fmt.usd(q.total))", primary: true) { Task { await confirm() } }
                    } else {
                        button("Get new price", primary: true) { release(); Task { await prepare() } }
                    }
                }
            case .placed:
                if source == .slip {
                    button("Keep slip", primary: false) { onPlaced(false); dismiss() }
                    button("Clear slip", primary: true) { onPlaced(true); dismiss() }
                } else {
                    button("Done", primary: true) { onPlaced(true); dismiss() }
                }
            case .failed(_, let retry):
                button("Close", primary: !retry) { dismiss() }
                if retry { button("Get new price", primary: true) { Task { await prepare() } } }
            }
        }
    }

    private func button(_ title: String, primary: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(.headline).frame(maxWidth: .infinity).padding(.vertical, 6)
        }
        .buttonStyle(.borderedProminent)
        .tint(primary ? .accent : .chip)
        .foregroundStyle(primary ? Color.bg : Color.text)
    }
}
