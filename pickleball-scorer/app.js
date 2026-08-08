(() => {
  "use strict";

  const STORAGE_KEY = "dinkmaster_state_v1";

  /** @typedef {{id:string, name:string, photo:string|null}} Player */

  const defaultState = () => ({
    players: [],
    settings: { pointsToWin: 11, winBy2: true, courts: 2 },
    teams: [],       // [{id, playerIds:[...]}]
    sittingOutIds: [], // players not on a team this round
    matches: [],     // [{courtIndex, teamAId, teamBId, scoreA, scoreB, finished}]
    waitingTeamIds: [],
    playerStats: {}, // { [playerId]: { wins, losses, pointsFor, pointsAgainst, gamesPlayed } }
  });

  function statsFor(playerId) {
    if (!state.playerStats[playerId]) {
      state.playerStats[playerId] = { wins: 0, losses: 0, pointsFor: 0, pointsAgainst: 0, gamesPlayed: 0 };
    }
    return state.playerStats[playerId];
  }

  let state = loadState();

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return defaultState();
      const parsed = JSON.parse(raw);
      return { ...defaultState(), ...parsed, settings: { ...defaultState().settings, ...(parsed.settings || {}) } };
    } catch {
      return defaultState();
    }
  }

  function saveState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (e) {
      console.warn("Could not save state (storage full?)", e);
    }
  }

  function uid() {
    return Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
  }

  function initials(name) {
    if (!name) return "?";
    return name
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((w) => w[0]?.toUpperCase() || "")
      .join("");
  }

  function playerById(id) {
    return state.players.find((p) => p.id === id);
  }

  function teamById(id) {
    return state.teams.find((t) => t.id === id);
  }

  function teamLabel(team) {
    if (!team) return "TBD";
    return team.playerIds.map((id) => playerById(id)?.name || "?").join(" & ");
  }

  // ---------------- Toast ----------------
  let toastTimer = null;
  function toast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 2200);
  }

  // ---------------- View switching ----------------
  function showView(name) {
    document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
    document.getElementById(`view-${name}`).classList.add("active");
  }

  // ---------------- Roster ----------------
  function addPlayer(name, photo) {
    const player = { id: uid(), name: name && name.trim() ? name.trim() : `Player ${state.players.length + 1}`, photo: photo || null };
    state.players.push(player);
    saveState();
    renderRoster();
    return player;
  }

  function removePlayer(id) {
    state.players = state.players.filter((p) => p.id !== id);
    saveState();
    renderRoster();
  }

  function renderRoster() {
    const list = document.getElementById("player-list");
    list.innerHTML = "";
    state.players.forEach((p) => {
      const li = document.createElement("li");
      li.className = "player-row";
      li.innerHTML = `
        <div class="avatar">${p.photo ? `<img src="${p.photo}" alt="${escapeHtml(p.name)}">` : escapeHtml(initials(p.name))}</div>
        <div class="name">${escapeHtml(p.name)}</div>
        <button class="remove-btn" aria-label="Remove ${escapeHtml(p.name)}" data-id="${p.id}">✕</button>
      `;
      list.appendChild(li);
    });
    const count = state.players.length;
    document.getElementById("player-count").textContent = String(count);
    document.getElementById("player-count-s").textContent = count === 1 ? "" : "s";
    document.getElementById("shuffle-btn").disabled = count < 4;
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  // ---------------- Shuffle / Teams ----------------
  function shuffleArray(arr) {
    const a = arr.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }

  function shuffleTeams() {
    const shuffled = shuffleArray(state.players);
    const sitOut = [];
    const pool = shuffled.slice();

    // odd number of players -> one sits out this round
    if (pool.length % 2 !== 0) {
      sitOut.push(pool.pop());
    }

    const teams = [];
    for (let i = 0; i < pool.length; i += 2) {
      teams.push({ id: uid(), playerIds: [pool[i].id, pool[i + 1].id] });
    }

    const teamsShuffled = shuffleArray(teams);
    const courts = state.settings.courts;
    const matches = [];
    const waitingTeamIds = [];

    let courtIndex = 0;
    for (let i = 0; i < teamsShuffled.length; i += 2) {
      const teamA = teamsShuffled[i];
      const teamB = teamsShuffled[i + 1];
      if (!teamB) {
        // odd team left with no opponent -> also waits
        waitingTeamIds.push(teamA.id);
        break;
      }
      if (courtIndex < courts) {
        matches.push({
          courtIndex,
          teamAId: teamA.id,
          teamBId: teamB.id,
          scoreA: 0,
          scoreB: 0,
          finished: false,
        });
        courtIndex++;
      } else {
        waitingTeamIds.push(teamA.id, teamB.id);
      }
    }

    state.teams = teams;
    state.sittingOutIds = sitOut.map((p) => p.id);
    state.matches = matches;
    state.waitingTeamIds = waitingTeamIds;
    saveState();
  }

  function renderTeams() {
    const wrap = document.getElementById("teams-list");
    wrap.innerHTML = "";
    state.teams.forEach((team, idx) => {
      const card = document.createElement("div");
      card.className = "team-card";
      card.innerHTML = `
        <div class="team-card-title">Team ${idx + 1}</div>
        <div class="team-card-players">
          ${team.playerIds
            .map((id) => {
              const p = playerById(id);
              if (!p) return "";
              return `<div class="team-player">
                <div class="avatar">${p.photo ? `<img src="${p.photo}" alt="${escapeHtml(p.name)}">` : escapeHtml(initials(p.name))}</div>
                <span>${escapeHtml(p.name)}</span>
              </div>`;
            })
            .join("")}
        </div>
      `;
      wrap.appendChild(card);
    });

    const sitWrap = document.getElementById("sitting-out-wrap");
    const sitList = document.getElementById("sitting-out-list");
    if (state.sittingOutIds.length) {
      sitList.innerHTML = state.sittingOutIds
        .map((id) => {
          const p = playerById(id);
          if (!p) return "";
          return `<div class="sitting-chip">
            <div class="avatar">${p.photo ? `<img src="${p.photo}" alt="${escapeHtml(p.name)}">` : escapeHtml(initials(p.name))}</div>
            <span>${escapeHtml(p.name)}</span>
          </div>`;
        })
        .join("");
      sitWrap.classList.remove("hidden");
    } else {
      sitWrap.classList.add("hidden");
    }
  }

  // ---------------- Scoring ----------------
  function renderScoring() {
    const wrap = document.getElementById("courts-wrap");
    wrap.innerHTML = "";

    state.matches.forEach((match, mIdx) => {
      const teamA = teamById(match.teamAId);
      const teamB = teamById(match.teamBId);
      const { pointsToWin, winBy2 } = state.settings;

      const card = document.createElement("div");
      card.className = "court-card" + (match.finished ? " finished" : "");
      card.innerHTML = `
        <div class="court-label">Court ${match.courtIndex + 1}</div>
        <div class="score-row">
          ${scoreTeamHtml(teamA, match.scoreA, mIdx, "A", match.finished)}
          <div class="vs-label">vs</div>
          ${scoreTeamHtml(teamB, match.scoreB, mIdx, "B", match.finished)}
        </div>
        ${match.finished ? `<div class="winner-banner">🏆 ${escapeHtml(teamLabel(match.scoreA > match.scoreB ? teamA : teamB))} wins!</div>` : ""}
      `;
      wrap.appendChild(card);
    });

    const waitWrap = document.getElementById("waiting-wrap");
    const waitList = document.getElementById("waiting-list");
    if (state.waitingTeamIds.length) {
      waitList.innerHTML = state.waitingTeamIds
        .map((id) => `<div class="sitting-chip"><span>${escapeHtml(teamLabel(teamById(id)))}</span></div>`)
        .join("");
      waitWrap.classList.remove("hidden");
    } else {
      waitWrap.classList.add("hidden");
    }

    function scoreTeamHtml(team, score, mIdx, side, finished) {
      return `
        <div class="score-team">
          <div class="score-team-names">${teamNamesHtml(team)}</div>
          <button class="score-value ${finished ? "" : "editable"}" data-match="${mIdx}" data-side="${side}" ${finished ? "disabled" : ""} aria-label="Tap to type a score">${score}</button>
          <div class="score-btn-row">
            <button class="score-btn score-minus" data-match="${mIdx}" data-side="${side}" data-delta="-1" ${finished ? "disabled" : ""}>−</button>
            <button class="score-btn score-plus" data-match="${mIdx}" data-side="${side}" data-delta="1" ${finished ? "disabled" : ""}>+</button>
          </div>
        </div>
      `;
    }

    function teamNamesHtml(team) {
      if (!team) return "TBD";
      return team.playerIds.map((id) => `<span>${escapeHtml(playerById(id)?.name || "?")}</span>`).join("");
    }
  }

  function adjustScore(matchIdx, side, delta) {
    const match = state.matches[matchIdx];
    if (!match || match.finished) return;
    const key = side === "A" ? "scoreA" : "scoreB";
    match[key] = Math.max(0, match[key] + delta);

    checkAndFinishMatch(match);
    saveState();
    renderScoring();
  }

  function promptSetScore(matchIdx, side) {
    const match = state.matches[matchIdx];
    if (!match || match.finished) return;
    const current = side === "A" ? match.scoreA : match.scoreB;
    const val = prompt("Enter final score for this team:", String(current));
    if (val === null) return;
    const num = parseInt(val, 10);
    if (isNaN(num) || num < 0) {
      toast("Enter a valid number");
      return;
    }
    if (side === "A") match.scoreA = num;
    else match.scoreB = num;

    checkAndFinishMatch(match);
    saveState();
    renderScoring();
  }

  // Marks a match finished once the win condition is met, and records the
  // result into cumulative player stats exactly once (on the transition).
  function checkAndFinishMatch(match) {
    if (match.finished) return;
    const { pointsToWin, winBy2 } = state.settings;
    const { scoreA, scoreB } = match;
    const leader = Math.max(scoreA, scoreB);
    const diff = Math.abs(scoreA - scoreB);
    if (leader >= pointsToWin && (!winBy2 || diff >= 2) && diff > 0) {
      match.finished = true;
      recordMatchResult(match);
    }
  }

  function recordMatchResult(match) {
    const teamA = teamById(match.teamAId);
    const teamB = teamById(match.teamBId);
    if (!teamA || !teamB) return;
    const aWon = match.scoreA > match.scoreB;

    teamA.playerIds.forEach((id) => {
      const s = statsFor(id);
      s.gamesPlayed++;
      s.pointsFor += match.scoreA;
      s.pointsAgainst += match.scoreB;
      if (aWon) s.wins++; else s.losses++;
    });
    teamB.playerIds.forEach((id) => {
      const s = statsFor(id);
      s.gamesPlayed++;
      s.pointsFor += match.scoreB;
      s.pointsAgainst += match.scoreA;
      if (!aWon) s.wins++; else s.losses++;
    });
  }

  // ---------------- Standings ----------------
  function renderStandings() {
    const wrap = document.getElementById("standings-list");
    const empty = document.getElementById("standings-empty");
    const banner = document.getElementById("standings-leader-banner");

    const ranked = state.players
      .map((p) => ({ player: p, stats: statsFor(p.id) }))
      .filter((row) => row.stats.gamesPlayed > 0)
      .sort((a, b) => {
        if (b.stats.wins !== a.stats.wins) return b.stats.wins - a.stats.wins;
        const diffA = a.stats.pointsFor - a.stats.pointsAgainst;
        const diffB = b.stats.pointsFor - b.stats.pointsAgainst;
        if (diffB !== diffA) return diffB - diffA;
        return b.stats.pointsFor - a.stats.pointsFor;
      });

    if (!ranked.length) {
      wrap.innerHTML = "";
      empty.classList.remove("hidden");
      banner.classList.add("hidden");
      return;
    }
    empty.classList.add("hidden");

    const topWins = ranked[0].stats.wins;
    const topDiff = ranked[0].stats.pointsFor - ranked[0].stats.pointsAgainst;
    const champs = ranked.filter(
      (r) => r.stats.wins === topWins && r.stats.pointsFor - r.stats.pointsAgainst === topDiff
    );
    banner.textContent = `🏆 ${champs.map((c) => c.player.name).join(" & ")} leading the tournament!`;
    banner.classList.remove("hidden");

    wrap.innerHTML = ranked
      .map((row, idx) => {
        const p = row.player;
        const s = row.stats;
        const diff = s.pointsFor - s.pointsAgainst;
        return `
          <div class="standings-row ${idx === 0 ? "leader" : ""}">
            <div class="standings-rank">${idx === 0 ? "🏆" : idx + 1}</div>
            <div class="avatar">${p.photo ? `<img src="${p.photo}" alt="${escapeHtml(p.name)}">` : escapeHtml(initials(p.name))}</div>
            <div class="standings-name">${escapeHtml(p.name)}</div>
            <div class="standings-record">${s.wins}-${s.losses}</div>
            <div class="standings-diff">${diff > 0 ? "+" : ""}${diff}</div>
          </div>
        `;
      })
      .join("");
  }

  function resetTournament() {
    if (!confirm("Reset all wins/losses and scores? Players stay.")) return;
    state.playerStats = {};
    state.matches = [];
    state.teams = [];
    state.sittingOutIds = [];
    state.waitingTeamIds = [];
    saveState();
    document.getElementById("settings-modal").classList.add("hidden");
    showView("roster");
    toast("Tournament reset");
  }

  // ---------------- Camera ----------------
  let mediaStream = null;
  let capturedPhoto = null;

  async function openCamera() {
    const modal = document.getElementById("camera-modal");
    const video = document.getElementById("camera-video");
    const preview = document.getElementById("camera-preview");
    const errorEl = document.getElementById("camera-error");

    modal.classList.remove("hidden");
    preview.classList.add("hidden");
    video.classList.remove("hidden");
    errorEl.classList.add("hidden");
    document.getElementById("camera-live-actions").classList.remove("hidden");
    document.getElementById("camera-preview-actions").classList.add("hidden");
    document.getElementById("photo-name-input").value = "";
    capturedPhoto = null;

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      errorEl.textContent = "Camera not supported on this browser/device. Try adding the player by name instead.";
      errorEl.classList.remove("hidden");
      document.getElementById("camera-live-actions").classList.add("hidden");
      return;
    }

    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 720 }, height: { ideal: 960 } },
        audio: false,
      });
      video.srcObject = mediaStream;
    } catch (err) {
      errorEl.textContent = "Couldn't access the camera. Check permissions and try again, or add the player by name.";
      errorEl.classList.remove("hidden");
      document.getElementById("camera-live-actions").classList.add("hidden");
    }
  }

  function closeCamera() {
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
    document.getElementById("camera-modal").classList.add("hidden");
  }

  function capturePhoto() {
    const video = document.getElementById("camera-video");
    const canvas = document.getElementById("camera-canvas");
    const preview = document.getElementById("camera-preview");

    const size = 480; // square-ish, compressed for localStorage
    const vw = video.videoWidth || 480;
    const vh = video.videoHeight || 640;
    const targetH = Math.round(size * (vh / vw)) || size;

    canvas.width = size;
    canvas.height = targetH;
    const ctx = canvas.getContext("2d");
    ctx.translate(size, 0);
    ctx.scale(-1, 1); // mirror for a natural selfie view
    ctx.drawImage(video, 0, 0, size, targetH);

    capturedPhoto = canvas.toDataURL("image/jpeg", 0.7);
    preview.src = capturedPhoto;
    preview.classList.remove("hidden");
    video.classList.add("hidden");

    document.getElementById("camera-live-actions").classList.add("hidden");
    document.getElementById("camera-preview-actions").classList.remove("hidden");
  }

  function retakePhoto() {
    capturedPhoto = null;
    document.getElementById("camera-preview").classList.add("hidden");
    document.getElementById("camera-video").classList.remove("hidden");
    document.getElementById("camera-live-actions").classList.remove("hidden");
    document.getElementById("camera-preview-actions").classList.add("hidden");
  }

  function saveCapturedPlayer() {
    if (!capturedPhoto) return;
    const name = document.getElementById("photo-name-input").value.trim();
    addPlayer(name, capturedPhoto);
    toast("Player added 📷");
    closeCamera();
  }

  // ---------------- Settings ----------------
  function openSettings() {
    document.getElementById("points-select").value = String(state.settings.pointsToWin);
    document.getElementById("winby2-checkbox").checked = state.settings.winBy2;
    document.getElementById("courts-select").value = String(state.settings.courts);
    document.getElementById("settings-modal").classList.remove("hidden");
  }

  function closeSettings() {
    state.settings.pointsToWin = parseInt(document.getElementById("points-select").value, 10);
    state.settings.winBy2 = document.getElementById("winby2-checkbox").checked;
    state.settings.courts = parseInt(document.getElementById("courts-select").value, 10);
    saveState();
    document.getElementById("settings-modal").classList.add("hidden");
  }

  function clearAllPlayers() {
    if (!confirm("Remove all players and reset teams/scores?")) return;
    state = defaultState();
    saveState();
    renderRoster();
    document.getElementById("settings-modal").classList.add("hidden");
    showView("roster");
    toast("Cleared");
  }

  // ---------------- Wiring ----------------
  function init() {
    renderRoster();

    document.getElementById("name-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = document.getElementById("name-input");
      const val = input.value.trim();
      if (!val) return;
      addPlayer(val, null);
      input.value = "";
      input.focus();
    });

    document.getElementById("player-list").addEventListener("click", (e) => {
      const btn = e.target.closest(".remove-btn");
      if (btn) removePlayer(btn.dataset.id);
    });

    document.getElementById("shuffle-btn").addEventListener("click", () => {
      shuffleTeams();
      renderTeams();
      showView("teams");
    });

    document.getElementById("reshuffle-btn").addEventListener("click", () => {
      shuffleTeams();
      renderTeams();
    });

    document.getElementById("start-scoring-btn").addEventListener("click", () => {
      renderScoring();
      showView("scoring");
    });

    document.getElementById("back-to-roster-btn").addEventListener("click", () => showView("roster"));
    document.getElementById("back-to-teams-btn").addEventListener("click", () => {
      renderTeams();
      showView("teams");
    });

    document.getElementById("new-round-btn").addEventListener("click", () => {
      shuffleTeams();
      renderScoring();
    });

    document.getElementById("courts-wrap").addEventListener("click", (e) => {
      const scoreBtn = e.target.closest(".score-btn");
      if (scoreBtn) {
        adjustScore(parseInt(scoreBtn.dataset.match, 10), scoreBtn.dataset.side, parseInt(scoreBtn.dataset.delta, 10));
        return;
      }
      const valueBtn = e.target.closest(".score-value.editable");
      if (valueBtn) {
        promptSetScore(parseInt(valueBtn.dataset.match, 10), valueBtn.dataset.side);
      }
    });

    document.getElementById("standings-btn").addEventListener("click", () => {
      renderStandings();
      showView("standings");
    });
    document.getElementById("goto-standings-btn").addEventListener("click", () => {
      renderStandings();
      showView("standings");
    });
    document.getElementById("standings-back-btn").addEventListener("click", () => {
      if (state.matches.length) showView("scoring");
      else if (state.teams.length) showView("teams");
      else showView("roster");
    });

    // Camera
    document.getElementById("camera-btn").addEventListener("click", openCamera);
    document.getElementById("close-camera-btn").addEventListener("click", closeCamera);
    document.getElementById("capture-btn").addEventListener("click", capturePhoto);
    document.getElementById("retake-btn").addEventListener("click", retakePhoto);
    document.getElementById("save-photo-btn").addEventListener("click", saveCapturedPlayer);

    // Settings
    document.getElementById("settings-btn").addEventListener("click", openSettings);
    document.getElementById("close-settings-btn").addEventListener("click", closeSettings);
    document.getElementById("clear-all-btn").addEventListener("click", clearAllPlayers);
    document.getElementById("reset-tournament-btn").addEventListener("click", resetTournament);

    // Resume mid-session state if present
    if (state.matches.length) {
      renderTeams();
      renderScoring();
      showView("scoring");
    } else if (state.teams.length) {
      renderTeams();
      showView("teams");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
