// Hover tooltips: bid/ask detail on every price button, explanation on the "Thin market" legend,
// and a player's season on their name. The player card stays open once it appears, so the mouse
// can move into it and scroll his games; a click outside it (or Esc) closes it.

import { getJSON } from "./api.js";
import { esc, espnAbbr, headshotHTML, logoHTML, period, teamName } from "./format.js";
import { liveGame, playerStats } from "./markets.js";
import { lineExposure } from "./exposure.js";
import { state } from "./state.js";

const LEGEND_TEXT = '<div class="tt">Thin market</div>Few trades on this line, so the bid and ask are 10¢+ apart '
  + "and the button price is less reliable. Hover any button to see its bid and ask.";
const TARGETS = ".chip[data-t], #legend, .pname[data-team], .hr[data-tip], .pflag[data-tip], .note-chip[data-tip]";
// Columns of the game log: a stat, or [made, tried] shown as "5/12"
const LOG_STATS = ["MIN", "PTS", "REB", "AST", ["FG", "FGM", "FGA"], ["3PT", "3PM", "3PA"], "STL", "BLK"];
const VISIBLE_ROWS = 5;  // a table shows 5 games at a time (dashes if fewer), so every player is the same height
// On the page the header, the games and the average are three tables (only the games scroll), so
// they share column widths: in proportion to the widest each column got across every player this
// season, so they line up at any width (full size on Build, narrower inside a Suggested card).
const COLUMN_PX = [84, 50, 50, 50, 44, 84, 76, 42, 42];
const TOTAL_PX = COLUMN_PX.reduce((a, b) => a + b, 0);
const COLGROUP = `<colgroup>${COLUMN_PX.map((w) => `<col style="width:${(100 * w / TOTAL_PX).toFixed(3)}%">`).join("")}</colgroup>`;
const headCell = (s) => `<th>${Array.isArray(s) ? s[0] : s}</th>`;
const statCells = (row, fmt) => LOG_STATS.map((s) =>
  `<td>${esc(Array.isArray(s) ? `${fmt(row[s[1]])}/${fmt(row[s[2]])}` : fmt(row[s]))}</td>`).join("");

let el, timer, current = null;  // current: the element the tooltip is for (async content checks it)
let pinned = false;  // a player card is open: it ignores mouseout and waits for a click outside

function position(target) {
  el.classList.remove("below");
  const r = target.getBoundingClientRect();
  const w = el.offsetWidth, h = el.offsetHeight;
  const left = Math.max(8, Math.min(r.left + r.width / 2 - w / 2, window.innerWidth - w - 8));
  let top = r.top - h - 10;
  if (top < 8) { top = r.bottom + 10; el.classList.add("below"); }
  el.style.left = left + "px";
  el.style.top = top + "px";
  el.style.setProperty("--ax", r.left + r.width / 2 - left + "px");
}

function show(target, html) {
  el.innerHTML = html;
  el.classList.toggle("wide", target.matches(".pname"));
  el.classList.toggle("text", target.matches("[data-tip]"));  // a line of text: as wide as it is
  position(target);
  el.classList.add("show");
}

function hide() {
  clearTimeout(timer);
  current = null;
  pinned = false;
  el.classList.remove("show", "card");
}

function chipHTML(chip) {
  const leg = state.byTicker[chip.dataset.t];
  if (!leg) return "";
  const { bid, ask } = leg;
  const hasAsk = ask != null && ask > 0 && ask < 100;
  const hasBid = bid != null && bid > 0;
  const row = (k, v) => `<span>${k}</span><span>${v}</span>`;
  let html = `<div class="tt">${esc(leg.label)}</div><div class="grid">`
    + row("Ask (you buy at)", hasAsk ? `${ask}¢` : "none")
    + row("Bid", hasBid ? `${bid}¢` : "none")
    + (hasAsk && hasBid ? row("Midpoint", `~${Math.round((bid + ask) / 2)}¢`) : "")
    + "</div>";
  const own = lineExposure(chip.dataset.t);
  if (own) html += `<div class="own-tip">In ${own.n} open ${own.n === 1 ? "parlay" : "parlays"}</div>`;
  if (chip.classList.contains("thin")) {
    html += `<div class="warn">Thin market: ${ask - bid}¢ gap, so the ask overstates the price. `
      + "Your parlay's live price is set by makers, not this number.</div>";
  }
  return html;
}

/**
 * A player's games and season average as a table. The hover card holds every game this season,
 * 6 at a time: its header and average stick while the games scroll beneath them. On the page
 * (board: Build, Suggested) it holds every game this season: the header and the average stay
 * fixed and only the games between them scroll, 5 at a time; at either end the page stays put.
 * No dates there, and a "Games" label.
 * `live`: tonight's game (see liveRow), shown as the top row.
 */
export function logTableHTML(log, board = false, live = null) {
  if (log.missing) return `<div class="muted">Not found on ESPN's roster.</div>`;
  if (!log.played) return `<div class="muted">No regular-season games yet.</div>`;
  const day = (iso) => new Date(iso).toLocaleDateString(undefined, { month: "numeric", day: "numeric" });
  const tonight = live && (live.stats || board);
  const games = log.games;
  let rows = games.map((g) => `<tr>${board ? "" : `<td class="d">${day(g.date)}</td>`}`
    + `<td class="d">${g.at ? "@" : "vs"} ${esc(g.opp)} <i class="${g.result === "W" ? "w" : "l"}">${esc(g.result)}</i></td>`
    + `${statCells(g, String)}</tr>`).join("");
  const lead = board ? 1 : 2;  // label columns before the stats
  // Tonight on top, a row like the games below with LIVE where the W/L goes. On Build every
  // player in the game gets it (dashes until he plays), so they stay the same height.
  if (tonight) {
    const cls = live.result === "LIVE" ? "live" : live.result === "W" ? "w" : "l";
    const cells = live.stats ? statCells(live.stats, String) : LOG_STATS.map(() => "<td>–</td>").join("");
    // The score (his team first) and quarter where LIVE was, so a blowout shows at a glance
    const mark = live.result === "LIVE" ? `${live.score} <span>${esc(live.period)}</span>` : `${live.result} <span>${live.score}</span>`;
    rows = `<tr class="tonight">${board ? "" : '<td class="d">Today</td>'}`
      + `<td class="d">${live.at ? "@" : "vs"} ${esc(live.opp)} <i class="${cls}">${mark}</i></td>${cells}</tr>${rows}`;
  }
  // On Build: games not played yet are rows of dashes, so the average always sits at the bottom
  const none = `<tr class="none"><td class="d">–</td>${LOG_STATS.map(() => "<td>–</td>").join("")}</tr>`;
  if (board) rows += none.repeat(Math.max(0, VISIBLE_ROWS - games.length - (tonight ? 1 : 0)));
  const corner = board ? `<th class="cap">Games <span class="n">${log.played}</span></th>` : "<th></th><th></th>";
  const head = `<tr>${corner}${LOG_STATS.map(headCell).join("")}</tr>`;
  const avg = `<tr class="avg"><td colspan="${lead}">${board ? "Avg" : `Season avg <span class="muted">(${log.played} GP)</span>`}</td>`
    + `${statCells(log.avg, (x) => x.toFixed(1))}</tr>`;
  if (!board) return `<div class="log-scroll"><table class="log"><thead>${head}</thead><tbody>${rows}</tbody><tfoot>${avg}</tfoot></table></div>`;
  return `<div class="log-frame">`
    + `<div class="log-edge"><table class="log">${COLGROUP}<thead>${head}</thead></table></div>`
    + `<div class="log-body"><table class="log">${COLGROUP}<tbody>${rows}</tbody></table></div>`
    + `<div class="log-edge"><table class="log">${COLGROUP}<tfoot>${avg}</tfoot></table></div></div>`;
}

const logLabel = (log) => (!log.played ? "" : log.played === 1 ? " · Only game" : " · This season");

const etDay = (iso) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
const MONTHS = "JANFEBMARAPRMAYJUNJULAUGSEPOCTNOVDEC";
const keyDay = (key) => `20${key.slice(0, 2)}-${String(MONTHS.indexOf(key.slice(2, 5)) / 3 + 1).padStart(2, "0")}-${key.slice(5, 7)}`;

/**
 * Tonight's game for the top of the table, read like the games below it: { at, opp, result,
 * stats }, result "LIVE" while it's on and W/L once final (stats null if he hasn't played). Null
 * before tip-off, and once ESPN's game log has the game.
 */
export function liveRow(gameKey, team, name, log) {
  const g = gameKey && liveGame(gameKey);
  if (!g || (g.state === "post" && log?.games?.[0] && etDay(log.games[0].date) === keyDay(gameKey))) return null;
  const away = gameKey.slice(-6, -3), home = gameKey.slice(-3), at = team === away;
  const mine = at ? g.away_score : g.home_score, theirs = at ? g.home_score : g.away_score;
  const result = g.state === "in" ? "LIVE" : mine > theirs ? "W" : "L";
  return { at, opp: espnAbbr(at ? home : away), result, score: `${mine}–${theirs}`, period: period(g.detail),
    stats: playerStats(gameKey, name) };
}

function playerLogHTML(rawName, team, log, live) {
  return `<div class="tt">${headshotHTML(team, rawName)}${esc(rawName)} <span class="muted">· ${logoHTML(team)}${esc(teamName(team))}${logLabel(log)}</span></div>`
    + logTableHTML(log, false, live);
}

async function showPlayer(target) {
  const name = target.textContent;
  current = target;
  pinned = true;
  el.classList.add("card");  // takes the mouse: hover, scroll, select
  show(target, `<div class="tt">${esc(name)}</div><div class="muted">Loading recent games…</div>`);
  let html;
  try {
    const q = new URLSearchParams({ team: target.dataset.team, name });
    const log = await getJSON(`/api/player?${q}`);
    html = playerLogHTML(name, target.dataset.team, log, liveRow(target.dataset.game, target.dataset.team, name, log));
  } catch (e) {
    html = `<div class="tt">${esc(name)}</div><div class="muted">Couldn't load games: ${esc(e.message)}</div>`;
  }
  if (current === target) show(target, html);  // still hovering this name
}

export function installTooltips() {
  el = document.getElementById("tooltip");
  document.addEventListener("mouseover", (e) => {
    if (el.contains(e.target)) { clearTimeout(timer); return; }  // reached the card: keep it
    const target = e.target.closest(TARGETS);
    if (!target) return;
    clearTimeout(timer);
    if (target === current) return;
    if (pinned && !target.matches(".pname")) return;  // passing over a price on the way to the card
    if (target.matches(".pname")) {
      timer = setTimeout(() => showPlayer(target), 250);
      return;
    }
    const isChip = target.matches(".chip");
    timer = setTimeout(() => {
      current = target;
      show(target, isChip ? chipHTML(target) : target.dataset.tip ? esc(target.dataset.tip) : LEGEND_TEXT);
    }, isChip ? 250 : 100);
  });
  document.addEventListener("mouseout", (e) => {
    if (!e.target.closest(TARGETS) || e.relatedTarget?.closest?.(TARGETS)) return;
    if (pinned) clearTimeout(timer);  // left another name before its card opened
    else hide();
  });
  // A scroll inside the card is its own; any other scroll moves the name out from under it
  window.addEventListener("scroll", (e) => { if (!el.contains(e.target)) hide(); }, true);
  document.addEventListener("pointerdown", (e) => { if (!el.contains(e.target)) hide(); }, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && current) hide(); });
}
