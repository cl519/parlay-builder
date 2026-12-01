// Suggested: the parlays IKB builds from your betting history (app/ikb.py), one of each kind
// (NO, YES) per group of games, the same ones the phone shows. Keep/drop decisions and the stake are saved on the server, so you can start
// on the phone and finish here (or the other way round); this page re-reads them every 20s.
//
// Left: what's left to review, as cards with each player's last games, then what's on the
// parlay and what was left off. Right: the stake and Price, through the slip's own confirm popup.

import { getJSON, post } from "./api.js";
import { refreshBoard } from "./board.js";
import { esc, usd } from "./format.js";
import { startPlaceBet } from "./place.js";
import { note as slipNote, renderSlip } from "./slip.js";
import { loadPicks } from "./state.js";
import { logTableHTML } from "./tooltip.js";
import { reloadBets } from "./bets.js";

const POLL_MS = 20000;
const QUICK_STAKES = [25, 50, 100];
const STAKE_SAVE_MS = 700;  // save the stake once you pause typing

const $ = (id) => document.getElementById(id);
let slips = [];
let selected = null;         // slip id shown; the newest by default
let lastData = "";
let poll = null;
let stakeTimer = null;
const logs = {};             // "team|name" -> game log, kept for the session

// ---------- Decisions ----------

const current = () => slips.find((s) => s.id === selected) ?? slips[0];
const kindOf = (slip) => slip.kind ?? "no";
/** "Under 8 REB" or "10+ PTS" */
const betText = (leg) => (leg.side === "yes" ? `${leg.line}+ ${leg.stat}` : `Under ${leg.line} ${leg.stat}`);
/** The newest parlay of each kind: what the Lock Unders / Lock Overs / Tight Unders switch flips between. */
const newestByKind = () => ["no", "yes", "tight"].map((k) => slips.find((s) => kindOf(s) === k)).filter(Boolean);
const isOn = (slip, leg) => slip.choices?.[leg.ticker] ?? leg.tier === "sure";
const isDecided = (slip, leg) => leg.tier !== "review" || slip.choices?.[leg.ticker] != null;
const onParlay = (slip) => slip.legs.filter((l) => isOn(slip, l));
const toReview = (slip) => slip.legs.filter((l) => !isDecided(slip, l));
const leftOff = (slip) => slip.legs.filter((l) => isDecided(slip, l) && !isOn(slip, l));

/** Show the change at once, then save it; a failed save is reported, not undone. */
async function choose(slip, tickers, keep) {
  slip.choices = { ...slip.choices };
  for (const t of tickers) slip.choices[t] = keep;
  render();
  try {
    await post("/api/ikb/choose", { slip: slip.id, tickers, keep });
  } catch (e) {
    note(`Couldn't save to your Mac: ${e.message}`);
  }
}

function setStake(slip, value, { save = true } = {}) {
  slip.stake = value;
  renderSide();
  clearTimeout(stakeTimer);
  if (save) stakeTimer = setTimeout(() => post("/api/ikb/stake", { slip: slip.id, stake: value }).catch(() => {}), STAKE_SAVE_MS);
}

/** The legs' prices multiplied: what the parlay would pay before Kalshi's markup. */
function multiplier(slip) {
  const legs = onParlay(slip);
  return legs.length ? 1 / legs.reduce((m, l) => m * l.price / 100, 1) : null;
}

// ---------- Loading ----------

async function load() {
  try {
    const data = await getJSON("/api/ikb", { private: true });
    const text = JSON.stringify(data.slips);
    if (text === lastData) return;
    lastData = text;
    slips = data.slips;
    if (!slips.some((s) => s.id === selected)) selected = slips[0]?.id ?? null;
    render();
  } catch (e) {
    if (!slips.length) $("suggested").innerHTML = `<div class="empty">Couldn't load suggestions: ${esc(e.message)}</div>`;
  }
}

async function loadLog(el) {
  const key = el.dataset.log;
  if (!logs[key]) {
    const [team, ...name] = key.split("|");
    try {
      logs[key] = await getJSON(`/api/player?${new URLSearchParams({ team, name: name.join("|") })}`);
    } catch {
      el.innerHTML = `<div class="muted">Couldn't load his games.</div>`;
      return;
    }
  }
  el.innerHTML = logTableHTML(logs[key], true);
}

// ---------- Rendering ----------

function render() {
  const slip = current();
  const main = $("suggested");
  if (!slip) {
    main.innerHTML = `<div class="sg-empty"><h2>Nothing suggested yet</h2>
      <p>About 35 minutes before each group of games, a NO parlay is built from your betting history,
      and your phone gets a notification.</p>
      <button class="btn primary" data-build>Build one now</button></div>`;
    $("sgSide").innerHTML = "";
    return;
  }
  const review = toReview(slip), on = onParlay(slip), off = leftOff(slip);
  main.innerHTML = headerHTML(slip, review.length, on.length)
    + (review.length ? `<section class="sg-section">
        <div class="sg-title"><h3>To review <span>${review.length}</span></h3>
          <button class="sg-bulk drop" data-bulk="0">Drop all</button>
          <button class="sg-bulk keep" data-bulk="1">Keep all</button></div>
        <div class="sg-cards">${review.map(cardHTML).join("")}</div></section>` : "")
    + `<section class="sg-section"><div class="sg-title"><h3>On the parlay <span>${on.length}</span></h3></div>
        <div class="sg-rows">${on.map((l) => rowHTML(l, "on")).join("") || '<div class="empty">Nothing kept yet</div>'}</div></section>`
    + (off.length ? `<details class="sg-section sg-off"><summary class="sg-title"><h3>Left off <span>${off.length}</span></h3>
        <span class="muted">Out of your usual range, or dropped</span></summary>
        <div class="sg-rows">${off.map((l) => rowHTML(l, "off")).join("")}</div></details>` : "");
  main.querySelectorAll(".sg-log[data-log]").forEach(loadLog);
  renderSide();
}

function headerHTML(slip, review, on) {
  const tip = slip.first_tip ? new Date(slip.first_tip).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : null;
  const matchups = slip.games.map((g) => `${esc(g.away)}–${esc(g.home)}`).join(" · ");
  const picker = slips.length > 2 ? `<select class="sg-picker" data-pick title="Earlier parlays">${slips.map((s) =>
    `<option value="${esc(s.id)}" ${s.id === slip.id ? "selected" : ""}>${kindOf(s).toUpperCase()} · ${esc(new Date(s.created * 1000).toLocaleString([], { hour: "numeric", minute: "2-digit", month: "short", day: "numeric" }))} · ${s.games.length} games</option>`).join("")}</select>` : "";
  const kinds = newestByKind();
  const switcher = kinds.length > 1 ? `<div class="sg-kinds">${kinds.map((s) =>
    `<button data-kind="${esc(s.id)}" class="${s.id === slip.id ? "on" : ""}">${esc(s.theme?.name ?? kindOf(s).toUpperCase())}</button>`).join("")}</div>` : "";
  return `<div class="sg-head">
    <div class="sg-kicker">✦ Suggested from your betting history</div>
    <div class="sg-head-row"><h2>${esc(slip.theme?.name ?? `${kindOf(slip).toUpperCase()} parlay`)}</h2>${switcher}</div>
    <div class="sg-sub">${tip ? `First game ${esc(tip)} · ` : ""}${matchups}</div>
    <div class="sg-badges"><span class="sg-badge keep">${on} on the parlay</span>
      ${review ? `<span class="sg-badge warn">${review} to review</span>` : ""}${picker}
      <button class="linkish" data-build>Build a fresh one</button></div>
  </div>`;
}

/** "BKN vs OKC" from the game key, his team first when he's home. */
function matchup(leg) {
  const away = leg.game.slice(-6, -3), home = leg.game.slice(-3);
  return leg.team === home ? `${home} vs ${away}` : `${away} at ${home}`;
}

function tagsHTML(leg) {
  const spelled = (n) => leg.reasons.some((r) => r.startsWith(n.label));
  const notes = (leg.notes ?? []).filter((n) => !spelled(n))
    .map((n) => `<span class="note-chip" data-tip="${esc(n.detail)}">${esc(n.label)}</span>`);
  const flags = (leg.flags ?? []).map((f) => `<span class="sg-tag flag">⚑ ${esc(f)}</span>`);
  const reasons = leg.reasons.map((r, i) =>
    `<span class="sg-tag ${leg.tier === "out" ? "out" : i > 0 ? "warn" : ""}">${esc(r)}</span>`);
  return [...flags, ...notes, ...reasons].join("");
}

function cardHTML(leg) {
  return `<article class="sg-card">
    <div class="sg-card-top">
      <div><div class="sg-player">${esc(leg.player)}</div><div class="sg-meta">${esc(matchup(leg))}</div></div>
      <span class="sg-price">${leg.price}¢</span>
    </div>
    <div class="sg-bet"><b>${esc(betText(leg))}</b>
      <span>${leg.cushion.toFixed(1)}× his ${leg.average} avg</span></div>
    <div class="sg-tags">${tagsHTML(leg)}</div>
    <div class="sg-log plog" data-log="${esc(`${leg.team}|${leg.player}`)}"></div>
    <div class="sg-actions">
      <button class="btn sg-drop" data-choose="0" data-ticker="${esc(leg.ticker)}">✕ Drop</button>
      <button class="btn primary" data-choose="1" data-ticker="${esc(leg.ticker)}">✓ Keep</button>
    </div>
  </article>`;
}

function rowHTML(leg, where) {
  return `<div class="sg-row ${where}">
    <span class="sg-row-name">${esc(leg.player)}</span>
    <span class="sg-row-bet">${esc(betText(leg))}</span>
    <span class="sg-row-px">${leg.price}¢</span>
    <span class="sg-row-cushion">${leg.cushion.toFixed(1)}× avg ${leg.average}</span>
    <span class="sg-tags">${tagsHTML(leg)}</span>
    <button class="linkish" data-choose="${where === "on" ? 0 : 1}" data-ticker="${esc(leg.ticker)}">${where === "on" ? "Drop" : "Add"}</button>
  </div>`;
}

/** The stake and Price. Redrawn on its own so typing in the stake box is never interrupted. */
function renderSide() {
  const slip = current();
  const side = $("sgSide");
  if (!slip) return;
  const legs = onParlay(slip).length;
  const m = multiplier(slip);
  const typing = document.activeElement?.id === "sgStake";
  if (!side.querySelector("#sgStake")) {
    side.innerHTML = `<h3>Your parlay</h3>
      <div class="stake"><span>$</span><input id="sgStake" type="number" min="1" step="1"></div>
      <div class="sg-quick">${QUICK_STAKES.map((x) => `<button class="btn" data-quick="${x}">$${x}</button>`).join("")}</div>
      <div class="kv"><span>Legs</span><span class="v" id="sgLegs"></span></div>
      <div class="kv muted"><span>Legs multiplied</span><span class="v" id="sgMult"></span></div>
      <div class="kv big"><span>Up to</span><span class="v" id="sgUpTo"></span></div>
      <button class="btn primary" id="sgPrice"></button>
      <button class="btn" id="sgToBuild" title="Put the kept legs in the Build slip (replacing it): see every player's full ladder with your lines highlighted">Open in Build</button>
      <div class="note">Kalshi prices it live, usually below the legs multiplied (its markup). Nothing is charged until you confirm.</div>
      <div class="note" id="sgNote"></div>`;
  }
  if (!typing) $("sgStake").value = slip.stake;
  side.querySelectorAll("[data-quick]").forEach((b) => b.classList.toggle("on", Number(b.dataset.quick) === slip.stake));
  $("sgLegs").textContent = legs;
  $("sgMult").textContent = m ? `${m >= 10 ? Math.round(m) : m.toFixed(1)}×` : "–";
  $("sgUpTo").textContent = m ? usd(slip.stake * m) : "–";
  $("sgPrice").textContent = legs ? `Price ${legs}-leg parlay · ${usd(slip.stake)}` : "Keep at least 1 leg";
  $("sgPrice").disabled = !legs;
  $("sgToBuild").disabled = !legs;
}

function note(text) {
  const el = $("sgNote");
  if (el) el.textContent = text;
}

// ---------- Events ----------

async function onClick(e) {
  const slip = current();
  const kind = e.target.closest("[data-kind]");
  if (kind) { selected = kind.dataset.kind; return render(); }
  const pick = e.target.closest("[data-choose]");
  if (pick && slip) return choose(slip, [pick.dataset.ticker], pick.dataset.choose === "1");
  const bulk = e.target.closest("[data-bulk]");
  if (bulk && slip) return choose(slip, toReview(slip).map((l) => l.ticker), bulk.dataset.bulk === "1");
  const quick = e.target.closest("[data-quick]");
  if (quick && slip) return setStake(slip, Number(quick.dataset.quick));
  if (e.target.closest("#sgToBuild") && slip) return openInBuild(slip);
  if (e.target.closest("#sgPrice") && slip) {
    return startPlaceBet(onParlay(slip).map((l) => ({ ticker: l.ticker })), slip.stake, () => reloadBets());
  }
  if (e.target.closest("[data-build]")) {
    note("Building from tonight's board…");
    try {
      const fresh = await post("/api/ikb/build", { notify: false });
      selected = fresh.slips[0]?.id ?? selected;
      lastData = "";
      await load();
    } catch (err) {
      note(`Couldn't build one: ${err.message}`);
    }
  }
}

/** The kept legs into the Build slip (replacing it), then Build: every player's whole ladder,
 * with the lines on this parlay highlighted as you scroll. */
function openInBuild(slip) {
  const legs = onParlay(slip);
  const loaded = loadPicks(legs.map((l) => l.ticker));
  refreshBoard();
  renderSlip();
  location.hash = "#build";
  const missing = legs.length - loaded;
  slipNote(`Loaded ${loaded} legs from the suggested parlay`
    + (missing ? ` · ${missing} no longer on the board` : "") + ".", "ok");
}

export function installSuggested() {
  $("suggested").addEventListener("click", onClick);
  $("sgSide").addEventListener("click", onClick);
  $("suggested").addEventListener("change", (e) => {
    if (e.target.matches("[data-pick]")) { selected = e.target.value; render(); }
  });
  $("sgSide").addEventListener("input", (e) => {
    const value = Number(e.target.value);
    if (e.target.id === "sgStake" && value >= 1 && current()) setStake(current(), value);
  });
}

/** The tab was opened: show what's there and keep it fresh while it's open. */
export function showSuggested() {
  load();
  clearInterval(poll);
  poll = setInterval(() => {
    if (document.body.dataset.view !== "suggested") return clearInterval(poll);
    if (!document.hidden) load();
  }, POLL_MS);
}
