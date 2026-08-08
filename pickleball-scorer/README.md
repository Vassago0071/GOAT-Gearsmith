# Dink Master — Pickleball Scorer

A phone-friendly web app for running a pickup pickleball session with a group of 8+ players:
add everyone (by typing or snapping a photo), shuffle into random teams, keep score with big
buttons, and see who's winning the tournament.

## Features

- **Add players fast** — type a name, or tap **📷 Snap a Face Instead** to use your phone
  camera and skip typing entirely.
- **Random teams** — one tap shuffles everyone into doubles teams and assigns them to courts.
  With an odd number of players, one person sits out each round; extra teams wait for a
  court to open up.
- **Big-button scoring** — large **+ / −** buttons per team on every active court. Tap the
  score number to type in a final score directly instead of tapping repeatedly.
- **Auto win detection** — games end automatically at your point target (11/15/21), with
  optional win-by-2.
- **Tournament standings** — a running leaderboard (🏆) tracks each player's wins/losses and
  point differential across every round, so you always know who's leading.
- **Settings** — points to win, win-by-2, and number of courts (1–4).
- Everything is saved to the browser's local storage, so a refresh won't lose your session.

## Running it

No build step or install required — it's plain HTML/CSS/JS.

```bash
cd pickleball-scorer
python3 -m http.server 8080
```

Then open `http://localhost:8080` on your phone/computer (same Wi-Fi network — use your
computer's LAN IP instead of `localhost` to open it from a phone).

**Camera note:** browsers only allow camera access on `localhost` or over **HTTPS**. If you
host this on a server for your group to use over the network, serve it with HTTPS (e.g. via
GitHub Pages, Netlify, Vercel, or a tunnel like `ngrok`) or the photo capture button won't work
(typing names still will).

## How to run a session

1. Add all your players (name or photo) on the **Who's Playing?** screen.
2. Tap **🔀 Shuffle Random Teams** once you have 4+ players.
3. Review the teams, then tap **🏓 Start Scoring**.
4. Score each court live with the **+ / −** buttons (or tap the score to type it in).
5. When you're ready for the next round, tap **🔀 New Round (Reshuffle)** — teams are
   re-randomized and stats keep accumulating.
6. Tap **🏆** anytime to see the tournament standings and current leader.

Use the **⚙️ Settings** menu to change points-to-win, win-by-2, court count, reset the
tournament (keep players, wipe scores), or clear everyone and start fresh.
