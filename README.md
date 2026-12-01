# Parlay Builder

A side project for building and tracking NBA parlays on [Kalshi](https://kalshi.com), with live
player stats on every leg. I wanted to see every game's lines on one page and build a slip across
games, while following each leg live, so I built my own view on top of the API.

![macOS](https://img.shields.io/badge/macOS-000000?logo=apple&logoColor=white)
![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![iOS app](https://img.shields.io/badge/iOS-SwiftUI-F05138?logo=swift&logoColor=white)
![Kalshi API](https://img.shields.io/badge/Kalshi-API-00D395)

![Build](docs/screenshot.png)

<p align="center"><sub>A glimpse of the home view, where you browse a game's lines and build a slip.</sub></p>

<table>
  <tr><td><b>Build</b></td><td>Every game's lines on one page. Tap the YES or NO side of a line to add it to your slip, see Kalshi's live price, and place it.</td></tr>
  <tr><td><b>My&nbsp;bets</b></td><td>Your open parlays, followed leg by leg as the games play. Swap a leg, add more, or cash out.</td></tr>
  <tr><td><b>Suggested</b></td><td><i>Under construction.</i> Only shows up with <a href="#lab-mode">lab mode</a> on.</td></tr>
</table>

![Open parlays mid-game](docs/my-bets.png)

<p align="center"><sub>Open parlays mid-game (sample bets), each leg colored by how it's going.</sub></p>

## Setup

You need a Mac and a Kalshi account. The site runs on your Mac, with your own API key.

**1. Get a Kalshi API key.** Go to [kalshi.com/account/profile](https://kalshi.com/account/profile),
scroll to API Keys and create one. Copy the Key ID and keep the .txt file it downloads.

**2. Install.**

```sh
git clone https://github.com/cl519/parlay-builder.git ~/parlay-builder
cd ~/parlay-builder
./parlay setup
```

Paste your Key ID, then drag the .txt file into the window. If macOS asks to install developer
tools, click Install and run `./parlay setup` again.

**3. Start it.**

```sh
./parlay
```

The site opens at http://127.0.0.1:8787.

## Commands

| Command | What it does |
|---|---|
| `./parlay` | Start and open the site |
| `./parlay stop` | Stop it |
| `./parlay update` | Get the latest version |
| `./parlay setup` | Change your API key |
| `./parlay phone` | Let the iPhone app in `ios/` see your bets and place new ones |
| `./parlay lab` | Score the lab's models (see [Lab mode](#lab-mode)) |

## iPhone app

`ios/` is a SwiftUI client for the same server, reached over [Tailscale](https://tailscale.com). Run
`./parlay phone` and `ios/configure`, then open `ios/Parlay.xcodeproj` and set your own signing team.
Push notifications need a paid developer account.

## What runs in the background

While the server is up, it does a few things on its own. Nothing runs when it's stopped.

| | When | What for |
|---|---|---|
| Hit-rate sync | Once a night at 11 PM (or on start, if it missed one) | Your record on each line, under the tiles on Build |
| Phone access | Off until you run `./parlay phone`, then whenever the server is up | Listens for the iPhone app over Tailscale. No API calls; keeps the Mac awake while on the charger |
| Lab jobs | Only with lab mode on | See below |

Prices and live box scores only refresh while the site is open in a visible tab.

## Lab mode

Mostly me playing around with modeling. With lab mode on, the server also:

- saves Kalshi's price on every player prop 30 minutes before each tip, plus who's injured
- pulls every player's box scores each night
- builds a suggested parlay before each group of games (the Suggested tab)

It all lands in one SQLite file, `~/.parlay/data.sqlite`, so it's easy to dig into with your own
queries, or to point Claude at and ask questions. `./parlay lab` scores a few simple stat models
against Kalshi's prices.

It's off by default. To turn it on, add `"lab": true` to `~/.parlay/config.json`, then
`./parlay stop` and `./parlay`.

<sub>`app/kalshi.py` started from [yakub268/kalshi-mcp](https://github.com/yakub268/kalshi-mcp) (MIT). Not affiliated with Kalshi or ESPN.</sub>
