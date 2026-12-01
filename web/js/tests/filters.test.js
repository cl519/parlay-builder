// Run from the repo root: node --test web/js/tests/*.test.js

import assert from "node:assert/strict";
import { test } from "node:test";
import { nightOf, optionsFor, parlayId, passes, restoreFilters, suggest, teamBets } from "../filters.js";

const leg = (player, stat, line) => ({ player, stat, line });
const A = { ticker: "KXMVE-S2026X-AABN7QOAK", legs: [leg("Jarrett Allen", "REB", 10), leg("Nikola Jokić", "PTS", 25)] };
const B = { ticker: "KXMVE-S2026Y-QQ1234567", legs: [leg("Jarrett Allen", "PTS", 15)] };
const C = { ticker: "KXMVE-S2026Z-ZZ0000001", legs: [leg("Rudy Gobert", "REB", 8)] };

test("parlayId: last 6 characters of the ticker", () => {
  assert.equal(parlayId(A.ticker), "N7QOAK");
});

test("passes: player, then stat, then line; With and Without; all filters together", () => {
  const allen = { kind: "player", player: "Jarrett Allen", stat: null, line: null, hide: false };
  assert.deepEqual([A, B, C].filter((p) => passes(p, [allen])), [A, B]);
  assert.deepEqual([A, B, C].filter((p) => passes(p, [{ ...allen, stat: "REB" }])), [A]);
  assert.deepEqual([A, B, C].filter((p) => passes(p, [{ ...allen, stat: "REB", line: 8 }])), []);
  assert.deepEqual([A, B, C].filter((p) => passes(p, [{ ...allen, hide: true }])), [C]);
  const noJokic = { kind: "player", player: "Nikola Jokić", stat: null, line: null, hide: true };
  assert.deepEqual([A, B, C].filter((p) => passes(p, [allen, noJokic])), [B]);
});

test("passes: a parlay ID with With keeps its whole stack", () => {
  const f = { kind: "id", id: "N7QOAK", hide: false };
  assert.equal(passes(B, [f], [A, B]), true);
  assert.equal(passes(C, [f], [C]), false);
  assert.equal(passes(A, [{ ...f, hide: true }], [A, B]), false);
  assert.equal(passes(B, [{ ...f, hide: true }], [A, B]), true);
});

test("suggest: names without accents, word starts first, and IDs", () => {
  assert.deepEqual(suggest([A, B, C], "jokic").players.map((x) => x.name), ["Nikola Jokić"]);
  assert.deepEqual(suggest([A, B, C], "jarr").players.map((x) => [x.name, x.n]), [["Jarrett Allen", 2]]);
  assert.deepEqual(suggest([A, B, C], "7qo").ids, ["N7QOAK"]);
  assert.deepEqual(suggest([A, B, C], " ").players, []);
});

test("optionsFor: stat -> line -> parlay count", () => {
  const o = optionsFor([A, B, C], "Jarrett Allen");
  assert.deepEqual([...o.keys()], ["REB", "PTS"]);
  assert.equal(o.get("REB").get(10), 1);
});

test("team filter: ML, spreads and its games' totals; one bet; unders kept apart from overs", () => {
  const was = { kind: "ml", team: "WAS", label: "WAS ML", game: "26NOV24BOSWAS" };
  const spr = { kind: "spread", team: "WAS", label: "WAS -5.5", game: "26NOV24BOSWAS" };
  const tot = { kind: "total", label: "Over 225.5", game: "26NOV24BOSWAS" };
  const P = { ticker: "KXMVE-S-AAAAAAAAA", legs: [spr, leg("Trae Young", "AST", 6)] };
  const Q = { ticker: "KXMVE-S-BBBBBBBBB", legs: [was, tot] };
  const R = { ticker: "KXMVE-S-CCCCCCCCC", legs: [{ player: "Trae Young", stat: "AST", line: 6, under: true }] };
  assert.deepEqual(suggest([P, Q, R], "wiz").teams, [{ team: "WAS", n: 2 }]);
  assert.deepEqual(suggest([P, Q, R], "bos").teams, [{ team: "BOS", n: 1 }]);  // via the total
  const f = { kind: "team", team: "WAS", label: "WAS -5.5", hide: true };
  assert.deepEqual([P, Q, R].filter((p) => passes(p, [f])), [Q, R]);
  assert.deepEqual([P, Q, R].filter((p) => passes(p, [{ ...f, label: null }])), [R]);
  assert.deepEqual([...teamBets([P, Q, R], "WAS").keys()].sort(), ["Over 225.5", "WAS -5.5", "WAS ML"]);
  const over6 = { kind: "player", player: "Trae Young", stat: "AST", line: 6, hide: false };
  assert.deepEqual([P, Q, R].filter((p) => passes(p, [over6])), [P]);
  assert.deepEqual([P, Q, R].filter((p) => passes(p, [{ ...over6, line: -6 }])), [R]);
});

test("saved filters: kept within the same betting night, dropped the next", () => {
  const at = (h, day = 24) => new Date(2026, 10, day, h).getTime();
  assert.equal(nightOf(at(23)), nightOf(at(2, 25)));   // 11 PM and 2 AM are the same night
  assert.notEqual(nightOf(at(23)), nightOf(at(7, 25))); // 7 AM is a new one
  const f = [{ kind: "player", player: "Anthony Black", stat: null, line: null, hide: true }];
  const raw = JSON.stringify({ night: nightOf(at(23)), filters: f });
  assert.deepEqual(restoreFilters(raw, nightOf(at(1, 25))), f);
  assert.deepEqual(restoreFilters(raw, nightOf(at(9, 25))), []);
  assert.deepEqual(restoreFilters("not json"), []);
  assert.deepEqual(restoreFilters(null), []);
});
