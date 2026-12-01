// Wiring: data loading, polling and user events. Rendering lives in board.js / slip.js.

import { getJSON } from "./api.js";
import { applyFrauds, renderBoard, refreshBoard, renderDays, syncGroup } from "./board.js";
import { dayLabel, esc } from "./format.js";
import { loadFrauds, mountFrauds, toggleFraudPlayer, toggleFraudTeam } from "./frauds.js";
import { startPlaceBet } from "./place.js";
import { installBalance } from "./balance.js";
import { installBets, onBetsLoaded, refreshBetsProgress, reloadBets, showBets } from "./bets.js";
import { installSuggested, showSuggested } from "./suggested.js";
import { note, renderSlip, stake } from "./slip.js";
import {
  clearPicks, days, onPicksChangedElsewhere, pickedLegs, removePick, setDay, setLive, setMenus, state, togglePick,
} from "./state.js";
import { installTooltips } from "./tooltip.js";

const $ = (id) => document.getElementById(id);
const MENU_POLL_MS = 30000;
const LIVE_POLL_MS = 20000;            // while a game is on or about to start
const LIVE_IDLE_MS = 5 * 60000;        // otherwise: nothing moves, so a check every few minutes is plenty
const LIVE_SOON_MS = 30 * 60000;       // "about to start": tipping within this
const HITS_RETRY_MS = 60000;           // until the server's first sync lands (a fresh install)
const HITS_STALE_MS = 60 * 60000;      // they change once a night: re-read this often (and on coming back)
const STANDINGS_POLL_MS = 10 * 60000;  // the server caches 10 minutes too
const ABSENCES_POLL_MS = 5 * 60000;    // injury reports change through the afternoon; the server caches 5
// Lab mode (~/.parlay/config.json "lab": true) adds the Suggested tab; the server fills this in
const LAB = document.querySelector('meta[name="parlay-lab"]')?.content === "1";

let liveSig = "";
let menusAt = 0, liveAt = 0, hitsAt = 0, hitsReady = false;

async function loadMenus(force = false) {
  menusAt = Date.now();
  $("updated").textContent = "Updating…";
  try {
    const data = await getJSON("/api/games" + (force ? "?refresh=1" : ""));
    setMenus(data.games);
    renderDays(days(), dayLabel);
    refreshBoard();
    renderSlip();
    $("updated").textContent = "Prices as of " + new Date(data.updated).toLocaleTimeString();
  } catch (e) {
    $("updated").textContent = "Load failed: " + e.message;
    if (!state.games.length) $("games").innerHTML = `<div class="loading">Couldn't load games: ${esc(e.message)}</div>`;
  }
}

async function loadLive() {
  liveAt = Date.now();
  try {
    const data = await getJSON("/api/live");
    const sig = JSON.stringify(data.games || {});
    if (sig === liveSig) return;  // nothing changed
    liveSig = sig;
    setLive(data);
    if (state.games.length) { refreshBoard(); renderSlip(); }
    refreshBetsProgress();
  } catch { /* live stats are a nice-to-have; keep the last ones */ }
}

async function loadHits() {
  hitsAt = Date.now();
  try {
    const data = await getJSON("/api/history", { private: true });
    hitsReady = data.ready;
    if (JSON.stringify(data.rates) === JSON.stringify(state.hits)) return;
    state.hits = data.rates;
    if (state.games.length) refreshBoard();
  } catch { /* hit rates are a nice-to-have; keep the last ones */ }
}

async function loadStandings() {
  try {
    const data = await getJSON("/api/standings");
    if (JSON.stringify(data.teams) === JSON.stringify(state.records)) return;
    state.records = data.teams;
    if (state.games.length) refreshBoard();
  } catch { /* records are a nice-to-have; keep the last ones */ }
}

async function loadAbsences() {
  try {
    const data = await getJSON("/api/absences");
    if (JSON.stringify(data.games) === JSON.stringify(state.absences)) return;
    state.absences = data.games;
    if (state.games.length) refreshBoard();
  } catch { /* who's out is a nice-to-have; keep the last list */ }
}

/** Picks changed wholesale (cleared, placed, another tab): patch every button, redraw the slip. */
function refreshAll() {
  refreshBoard();
  renderSlip();
}

function onClick(e) {
  const chip = e.target.closest(".chip[data-t]");
  if (chip && !chip.disabled) {
    togglePick(chip.dataset.g, chip.dataset.t);
    syncGroup(chip.dataset.g);
    renderSlip();
    return;
  }
  const flag = e.target.closest(".pflag");
  if (flag) {
    if (flag.dataset.fwt) toggleFraudTeam(flag.dataset.fwt);
    else { const [team, ...name] = flag.dataset.fwp.split("|"); toggleFraudPlayer(name.join("|"), team); }
    return;
  }
  const remove = e.target.closest("[data-rm]");
  if (remove) {
    removePick(remove.dataset.rm);
    syncGroup(remove.dataset.rm);
    renderSlip();
  }
}

// The current view lives in the URL (#build / #bets), so reloads, bookmarks and the
// back button all keep you where you were. Tabs are plain links that change the hash.
const VIEWS = LAB ? ["build", "suggested", "bets"] : ["build", "bets"];

function applyView() {
  const view = VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "build";
  if (document.body.dataset.view === view) return;
  document.body.dataset.view = view;
  $("tabs").querySelectorAll("[data-view]").forEach((t) => t.classList.toggle("on", t.dataset.view === view));
  if (view === "bets") showBets();
  if (view === "suggested") showSuggested();
  window.scrollTo(0, 0);
}

function onDayClick(e) {
  const button = e.target.closest("[data-day]");
  if (!button) return;
  setDay(button.dataset.day);
  renderDays(days(), dayLabel);
  renderBoard();
  window.scrollTo(0, 0);
}

document.addEventListener("click", onClick);
$("days").addEventListener("click", onDayClick);
$("slipHead").addEventListener("click", () => $("slip").classList.toggle("open"));
$("stake").addEventListener("input", renderSlip);
$("refresh").addEventListener("click", () => loadMenus(true));
$("clearBtn").addEventListener("click", () => { clearPicks(); refreshAll(); note("Slip cleared."); });
$("placeBtn").addEventListener("click", () =>
  startPlaceBet(pickedLegs(), stake(), () => { clearPicks(); refreshAll(); reloadBets(); }, { canKeep: true }));
window.addEventListener("hashchange", applyView);
onPicksChangedElsewhere(refreshAll);
installTooltips();
installBets();
if (LAB) installSuggested();
else document.querySelector('#tabs [data-view="suggested"]').remove();
onBetsLoaded(() => { if (state.games.length) refreshBoard(); });
installBalance();
for (const id of ["frauds", "fraudStrip"]) mountFrauds($(id), { games: () => state.games, onChange: applyFrauds });

applyView();
loadMenus();
loadLive();
loadHits();
loadStandings();
if (LAB) loadAbsences();  // who's out: built on lab mode's data
loadFrauds();
// Polling stops while the tab is hidden, and catches up when you come back
const whileVisible = (fn) => () => { if (!document.hidden) fn(); };
setInterval(whileVisible(loadMenus), MENU_POLL_MS);
setInterval(whileVisible(() => { if (gameOnOrSoon() || Date.now() - liveAt >= LIVE_IDLE_MS) loadLive(); }), LIVE_POLL_MS);
setInterval(whileVisible(() => { if (!hitsReady || Date.now() - hitsAt >= HITS_STALE_MS) loadHits(); }), HITS_RETRY_MS);
setInterval(whileVisible(loadStandings), STANDINGS_POLL_MS);
if (LAB) setInterval(whileVisible(loadAbsences), ABSENCES_POLL_MS);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  if (Date.now() - menusAt >= MENU_POLL_MS) loadMenus();
  if (Date.now() - liveAt >= LIVE_POLL_MS) loadLive();
  if (Date.now() - hitsAt >= HITS_STALE_MS) loadHits();
});

/** A game in progress, or one due to tip within LIVE_SOON_MS that ESPN hasn't started yet. */
function gameOnOrSoon() {
  const live = state.live.games || {};
  if (Object.values(live).some((g) => g.state === "in")) return true;
  const now = Date.now();
  return state.games.some((g) => {
    const tip = g.start && Date.parse(g.start);
    return tip && tip - now <= LIVE_SOON_MS && now - tip < 4 * 3600000 && live[g.key]?.state === "pre";
  });
}
