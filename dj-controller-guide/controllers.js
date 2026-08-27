/* DJ Controller Guide — control descriptions + layout builders.
 * Diagrams are schematic (not photo-accurate) so the app has no dependency
 * on copyrighted product photography — every clickable shape maps to a
 * real control found on the named gear, positioned in roughly the right
 * place (jog wheels outside, pads/transport in the middle, mixer center).
 */

const SVG_NS = "http://www.w3.org/2000/svg";

// ---------------------------------------------------------------------
// Generic descriptions, keyed by control "type". A description can be a
// plain string, or a function(brand) -> string when the explanation
// differs meaningfully between Pioneer and Denon gear.
// ---------------------------------------------------------------------
const DESCRIPTIONS = {
  screen: "Track display / touchscreen. Shows the waveform, BPM, key, elapsed/remaining time and track info. On touchscreen models (Prime series, SC6000, XDJ-RX3) you can also tap to browse and load tracks, switch views, and adjust settings directly on the unit.",

  jogWheel: "Jog Wheel. In Vinyl mode, touching the top surface and turning it scratches the track like a record. In CDJ/Internal mode, touching the top just nudges the tempo forward/back for beatmatching while turning the outer edge bends pitch without touching the platter. Spinning it fast also scrubs through the track.",

  play: "Play / Pause. Starts or pauses playback of the loaded track.",

  cue: "Cue. While paused, sets a cue point at the current position and jumps there on play. While playing, tapping it jumps back to the last cue point; pressing and holding previews from that point and releasing jumps back to where you started listening from.",

  sync: "Sync. Instantly matches this deck's tempo (and on most modern players, beat phase) to another playing/synced deck, so the two tracks lock into beatmatch without manual pitch riding.",

  tempoFader: "Tempo Fader / Pitch Slider. Physically speeds up or slows down playback. How much a full slide changes the tempo is set by the Tempo Range control.",

  tempoRange: (brand) => brand === "denon"
    ? "Tempo Range. Cycles the pitch fader's sensitivity (commonly ±6% / ±10% / ±16% / ±100% \"Wide\"), trading fine control for a wider tempo swing."
    : "Tempo Range. Cycles the tempo fader's range (e.g. ±6, ±10, ±16, or WIDE), trading fine control for a bigger possible tempo change.",

  masterTempo: "Master Tempo / Key Lock. Locks the musical key of the track while the tempo fader changes speed, avoiding the classic pitched-up \"chipmunk\" or slowed-down growl effect.",

  hotCuePad: "Performance Pad. What it does depends on the active pad mode shown on-screen: Hot Cue (jump to / set a saved cue point), Pad FX / Roll (trigger an effect or a beat-synced loop roll while held), Beat Jump / Beat Loop (jump or loop a fixed number of beats), Slicer (re-trigger 1/8-beat slices), or Sampler (fire a loaded one-shot sample). Use the mode buttons to switch what the pad grid does.",

  padModeHotCue: "Hot Cue Mode. Press an unlit pad to save a cue point at the current playback position; press a lit pad to jump straight there. Shift+press usually deletes the saved cue.",

  padModeFx: "Pad FX / Roll Mode. Holding a pad triggers an assigned filter/effect (Pad FX) or a beat-locked loop roll that snaps back to the original playback position the instant you let go (Roll).",

  padModeBeatJump: "Beat Jump / Beat Loop Mode. Each pad jumps forward/back or loops a fixed number of beats (1, 2, 4, 8...), always locked to the track's beatgrid so it stays musical.",

  padModeSampler: "Sampler / Slicer Mode. Sampler pads fire short one-shot or looping samples you've loaded into sample slots; Slicer re-triggers 1/8-beat slices of whatever is currently playing for glitchy, stutter-style effects.",

  loopIn: (brand) => brand === "denon"
    ? "Loop Encoder — In / Length. Denon decks combine loop in/out into one push-turn-push encoder: press to set the loop-in point, turn to size the loop in beats, press again to set loop-out and start looping."
    : "Loop In. Sets the starting point of a manual loop at the current playback position.",

  loopOut: (brand) => brand === "denon"
    ? "Loop Encoder — Out. Press the loop encoder again after setting the in-point to mark the out-point; the deck immediately starts looping between the two."
    : "Loop Out. Sets the end point of a manual loop and starts looping immediately between the in and out points.",

  reloopExit: "Reloop / Exit. Exits an active loop and returns to normal playback, or jumps back into (re-engages) the last loop if pressed while not currently looping.",

  autoLoop: "Auto Loop. Instantly creates a beat-locked loop of a preset length (e.g. 4 beats) starting from the current playback position — no manual in/out point needed.",

  beatJump: "Beat Jump. Instantly moves playback forward or backward by a fixed number of beats without changing tempo, snapped to the beatgrid so timing stays perfect.",

  slip: "Slip Mode. Hot cues, loops and scratching all happen \"on top of\" the track while the original playback silently keeps running underneath — release, and the track resumes exactly where it would have been anyway. Great for glitchy tricks that don't throw off your mix timing.",

  quantize: "Quantize. Snaps hot cues, loop points and loop actions to the nearest beat on the beatgrid, so they always land musically even if your button press was a little early or late.",

  browse: "Browse Rotary. Turn to scroll through folders, playlists and tracks in the connected library; press to open the highlighted folder or select a track.",

  load: "Load. Loads the highlighted track from the browser onto this deck.",

  back: "Back. Steps up one level in the library browser (out of a folder/playlist).",

  search: "Search Forward / Back. Fast-forwards or rewinds through the track at high speed to quickly find a section, intro, or drop.",

  channelFader: "Channel Fader. Controls how much of this channel reaches the master/booth output. Many mixers let you change the fader's response curve (smooth vs. sharp cut-in) in a utility menu.",

  eqHigh: "EQ High (Treble). Boosts or cuts the high frequencies of this channel. Turned all the way down on most club mixers it fully kills the highs — handy for quick, dramatic transitions.",
  eqMid: "EQ Mid. Boosts or cuts the midrange frequencies of this channel — usually where vocals and lead melodies live.",
  eqLow: "EQ Low (Bass). Boosts or cuts the bass frequencies of this channel. Cutting the incoming track's bass to zero while the outgoing track keeps its bass is the classic bass-swap mixing move.",

  filter: "Filter Knob. A resonant sweep filter on the channel: turn left for a low-pass sweep (progressively muffles the track), right for a high-pass sweep (progressively thins it out). Center is off/unfiltered.",

  gainTrim: "Gain / Trim Knob. Sets the input level of the channel before the fader and EQ, used to match perceived loudness between tracks so the channel fader and EQ behave predictably from song to song.",

  headphoneCue: "Headphone Cue (PFL). Sends this channel to your headphones pre-fader so you can listen and beatmatch it privately before bringing it into the live mix.",

  crossfader: "Crossfader. Blends audio between whatever channels are assigned to its left and right side. Its curve (smooth blend vs. sharp instant cut) is usually adjustable, and most mixers let you disable/bypass it per channel for fader-only mixing.",

  masterLevel: "Master Level. Sets the overall output volume sent to the main speakers / PA system.",

  boothLevel: "Booth Level. Sets the volume of the separate booth monitor output, independent of the main master output.",

  micLevel: "Mic Level. Sets the volume of a connected microphone input.",
  micTone: "Mic Tone / EQ. Shapes the tone (typically high/low, sometimes echo/talkover) of a connected microphone input.",

  fxSelect: "FX Select. Chooses which onboard effect (echo, reverb, flanger, filter, transform, etc.) is active in the effects unit.",

  fxLevel: "FX Level / Depth / Time. Controls how strong the selected effect is (wet/dry mix), and on beat-synced effects, often its time division (1/2, 1/4, 1/8 beat, etc.).",

  fxOnOff: "FX On/Off. Turns the selected effect on or off for its assigned channel(s) — some units apply it as a momentary tap, others latch it on until pressed again.",

  headphoneMix: "Headphone Mix / Split Cue. Blends between the channel(s) you're cueing and the master mix inside your headphones, so you can find the next track's beat while still hearing the room.",

  headphoneLevel: "Headphone Level. Sets the overall volume of the headphone output.",

  starSuggest: "Suggested Track / Star Button. Highlights tracks the unit's engine suggests would mix well next (by key, BPM and history), based on the currently playing track.",
};

function desc(type, brand) {
  const d = DESCRIPTIONS[type];
  if (typeof d === "function") return d(brand);
  return d || "No description yet for this control.";
}

// ---------------------------------------------------------------------
// SVG helpers
// ---------------------------------------------------------------------
function el(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  return node;
}

function control(parent, tag, attrs, { type, name, cls = "ctrl", brand }) {
  const attrsCopy = { ...attrs, class: cls };
  const node = el(tag, attrsCopy);
  node.dataset.controlType = type;
  node.dataset.controlName = name;
  if (brand) node.dataset.brand = brand;
  parent.appendChild(node);
  return node;
}

function label(parent, x, y, text, small) {
  const t = el("text", { x, y, class: small ? "ctrl-label small" : "ctrl-label" });
  t.textContent = text;
  parent.appendChild(t);
  return t;
}

function unitBox(parent, x, y, w, h, title, dashed) {
  parent.appendChild(el("rect", {
    x, y, width: w, height: h, rx: 14,
    class: "unit-outline" + (dashed ? " dashed" : ""),
  }));
  const t = el("text", { x: x + 14, y: y + 22, class: "unit-label" });
  t.textContent = title;
  parent.appendChild(t);
}

// ---------------------------------------------------------------------
// Deck (player) builder — used for CDJ-3000, SC6000, XDJ-RX3 decks,
// Prime 2/4 decks. ox/oy = top-left of the deck's content area.
// ---------------------------------------------------------------------
function buildDeck(svg, { ox, oy, deckNum, brand, bigScreen = false, compact = false }) {
  const g = el("g");
  svg.appendChild(g);

  const screenW = bigScreen ? 210 : 170;
  const screenH = bigScreen ? 130 : 95;
  const jogR = compact ? 55 : 68;

  // Screen
  control(g, "rect", { x: ox, y: oy, width: screenW, height: screenH, rx: 6 },
    { type: "screen", name: `Deck ${deckNum} Display`, cls: "ctrl ctrl-screen" });
  label(g, ox + screenW / 2, oy + screenH + 14, `Deck ${deckNum} Screen`);

  // Browse + Load, top corner above screen
  const browseCx = ox + screenW + 34;
  const browseCy = oy + 16;
  control(g, "circle", { cx: browseCx, cy: browseCy, r: 14 },
    { type: "browse", name: "Browse Rotary" });
  label(g, browseCx, browseCy + 26, "Browse");

  control(g, "rect", { x: browseCx - 22, y: browseCy + 30, width: 44, height: 18, rx: 4 },
    { type: "load", name: `Load to Deck ${deckNum}` });
  label(g, browseCx, browseCy + 43, "Load", true);

  // Jog wheel, centered under the screen
  const jogCx = ox + screenW / 2;
  const jogCy = oy + screenH + 40 + jogR;
  control(g, "circle", { cx: jogCx, cy: jogCy, r: jogR },
    { type: "jogWheel", name: `Deck ${deckNum} Jog Wheel`, cls: "ctrl ctrl-jog" });
  control(g, "circle", { cx: jogCx, cy: jogCy, r: jogR * 0.32 },
    { type: "jogWheel", name: `Deck ${deckNum} Jog Wheel`, cls: "ctrl ctrl-jog" });
  label(g, jogCx, jogCy + jogR + 16, "Jog Wheel");

  // Tempo fader, to the right of the jog wheel
  const tfX = jogCx + jogR + 26;
  const tfY = jogCy - jogR + 6;
  const tfH = jogR * 2 - 12;
  control(g, "rect", { x: tfX, y: tfY, width: 16, height: tfH, rx: 4 },
    { type: "tempoFader", name: `Deck ${deckNum} Tempo Fader`, cls: "ctrl ctrl-fader-slot" });
  control(g, "rect", { x: tfX - 3, y: tfY + tfH / 2 - 6, width: 22, height: 12, rx: 3 },
    { type: "tempoFader", name: `Deck ${deckNum} Tempo Fader`, cls: "ctrl ctrl-fader-slot" });
  label(g, tfX + 8, tfY + tfH + 14, "Tempo", true);

  control(g, "rect", { x: tfX - 6, y: tfY + tfH + 20, width: 28, height: 16, rx: 3 },
    { type: "tempoRange", name: "Tempo Range", brand });
  label(g, tfX + 8, tfY + tfH + 46, "Range", true);

  control(g, "circle", { cx: tfX + 8, cy: tfY - 18, r: 9 },
    { type: "masterTempo", name: "Master Tempo (Key Lock)" });
  label(g, tfX + 8, tfY - 30, "Key", true);

  // Transport: Cue / Play, under jog wheel
  const transY = jogCy + jogR + 30;
  control(g, "rect", { x: jogCx - 60, y: transY, width: 50, height: 30, rx: 6 },
    { type: "cue", name: `Deck ${deckNum} Cue` });
  label(g, jogCx - 35, transY + 44, "Cue", true);

  control(g, "rect", { x: jogCx + 10, y: transY, width: 50, height: 30, rx: 6 },
    { type: "play", name: `Deck ${deckNum} Play / Pause` });
  label(g, jogCx + 35, transY + 44, "Play", true);

  // Sync, Slip, Quantize row
  const utilY = transY + 54;
  control(g, "rect", { x: jogCx - 60, y: utilY, width: 34, height: 20, rx: 4 },
    { type: "sync", name: `Deck ${deckNum} Sync` });
  label(g, jogCx - 43, utilY + 34, "Sync", true);

  control(g, "rect", { x: jogCx - 17, y: utilY, width: 34, height: 20, rx: 4 },
    { type: "slip", name: "Slip Mode" });
  label(g, jogCx, utilY + 34, "Slip", true);

  control(g, "rect", { x: jogCx + 26, y: utilY, width: 34, height: 20, rx: 4 },
    { type: "quantize", name: "Quantize" });
  label(g, jogCx + 43, utilY + 34, "Quant", true);

  // Loop row: In / Out / Reloop / Auto
  const loopY = utilY + 44;
  const loopLabels = brand === "denon"
    ? [["loopIn", "In"], ["loopOut", "Out"], ["reloopExit", "Reloop"], ["autoLoop", "Auto"]]
    : [["loopIn", "In"], ["loopOut", "Out"], ["reloopExit", "Reloop"], ["autoLoop", "Auto"]];
  loopLabels.forEach(([type, txt], i) => {
    const bx = jogCx - 76 + i * 40;
    control(g, "rect", { x: bx, y: loopY, width: 32, height: 20, rx: 4 },
      { type, name: `${type === "loopIn" ? "Loop In" : type === "loopOut" ? "Loop Out" : type === "reloopExit" ? "Reloop/Exit" : "Auto Loop"}`, brand });
    label(g, bx + 16, loopY + 34, txt, true);
  });

  // Beat jump back/fwd
  const bjY = loopY + 44;
  control(g, "rect", { x: jogCx - 44, y: bjY, width: 38, height: 20, rx: 4 },
    { type: "beatJump", name: "Beat Jump Back" });
  label(g, jogCx - 25, bjY + 34, "Jump «", true);
  control(g, "rect", { x: jogCx + 6, y: bjY, width: 38, height: 20, rx: 4 },
    { type: "beatJump", name: "Beat Jump Forward" });
  label(g, jogCx + 25, bjY + 34, "Jump »", true);

  // Pad mode buttons row
  const padModeY = bjY + 46;
  const modes = [
    ["padModeHotCue", "Hot Cue"],
    ["padModeFx", "Pad FX"],
    ["padModeBeatJump", "Beat Loop"],
    ["padModeSampler", "Sampler"],
  ];
  const modeW = 44;
  modes.forEach(([type, txt], i) => {
    const bx = jogCx - (modeW * modes.length) / 2 + i * modeW;
    control(g, "rect", { x: bx + 2, y: padModeY, width: modeW - 4, height: 16, rx: 3 },
      { type, name: txt + " Mode" });
    label(g, bx + modeW / 2, padModeY + 27, txt, true);
  });

  // Performance pads, 2x4 grid
  const padTop = padModeY + 32;
  const padSize = 26;
  const padGap = 6;
  const gridW = padSize * 4 + padGap * 3;
  const gridX = jogCx - gridW / 2;
  let padNum = 1;
  for (let row = 0; row < 2; row++) {
    for (let col = 0; col < 4; col++) {
      const px = gridX + col * (padSize + padGap);
      const py = padTop + row * (padSize + padGap);
      control(g, "rect", { x: px, y: py, width: padSize, height: padSize, rx: 4 },
        { type: "hotCuePad", name: `Deck ${deckNum} Performance Pad ${padNum}` });
      padNum++;
    }
  }
  label(g, jogCx, padTop + (padSize * 2 + padGap) + 16, "Performance Pads", true);

  return { jogCx, jogCy, bottom: padTop + padSize * 2 + padGap + 20, right: tfX + 30 };
}

// ---------------------------------------------------------------------
// Mixer channel strip — one per deck, sits between decks / in the mixer.
// ---------------------------------------------------------------------
function buildChannelStrip(svg, { ox, oy, deckNum }) {
  const g = el("g");
  svg.appendChild(g);
  const cx = ox + 20;

  control(g, "circle", { cx, cy: oy, r: 12 }, { type: "gainTrim", name: `Ch ${deckNum} Gain / Trim` });
  label(g, cx, oy - 18, "Gain", true);

  const eqY0 = oy + 34;
  control(g, "circle", { cx, cy: eqY0, r: 12 }, { type: "eqHigh", name: `Ch ${deckNum} EQ High` });
  label(g, cx + 22, eqY0 + 4, "Hi", true);
  control(g, "circle", { cx, cy: eqY0 + 34, r: 12 }, { type: "eqMid", name: `Ch ${deckNum} EQ Mid` });
  label(g, cx + 22, eqY0 + 38, "Mid", true);
  control(g, "circle", { cx, cy: eqY0 + 68, r: 12 }, { type: "eqLow", name: `Ch ${deckNum} EQ Low` });
  label(g, cx + 22, eqY0 + 72, "Lo", true);

  const filterY = eqY0 + 100;
  control(g, "circle", { cx, cy: filterY, r: 12 }, { type: "filter", name: `Ch ${deckNum} Filter` });
  label(g, cx + 24, filterY + 4, "Filter", true);

  const cueY = filterY + 30;
  control(g, "rect", { x: cx - 14, y: cueY, width: 28, height: 16, rx: 3 },
    { type: "headphoneCue", name: `Ch ${deckNum} Headphone Cue` });
  label(g, cx, cueY + 28, "Cue", true);

  const faderTop = cueY + 40;
  const faderH = 150;
  control(g, "rect", { x: cx - 10, y: faderTop, width: 20, height: faderH, rx: 4 },
    { type: "channelFader", name: `Ch ${deckNum} Channel Fader`, cls: "ctrl ctrl-fader-slot" });
  control(g, "rect", { x: cx - 15, y: faderTop + faderH / 2 - 7, width: 30, height: 14, rx: 3 },
    { type: "channelFader", name: `Ch ${deckNum} Channel Fader`, cls: "ctrl ctrl-fader-slot" });
  label(g, cx, faderTop + faderH + 16, `Ch ${deckNum} Fader`, true);

  return { bottom: faderTop + faderH + 20 };
}

// ---------------------------------------------------------------------
// Mixer center section — crossfader, master/booth, mic, FX.
// ---------------------------------------------------------------------
function buildMixerCenter(svg, { ox, oy, w, mics = 1, label: mixerLabel }) {
  const g = el("g");
  svg.appendChild(g);
  const cx = ox + w / 2;

  if (mixerLabel) label(g, cx, oy - 10, mixerLabel);

  // FX section
  control(g, "circle", { cx: cx - 30, cy: oy + 10, r: 12 }, { type: "fxSelect", name: "FX Select" });
  label(g, cx - 30, oy - 4, "FX Sel", true);
  control(g, "circle", { cx, cy: oy + 10, r: 12 }, { type: "fxLevel", name: "FX Level / Time" });
  label(g, cx, oy - 4, "FX Lvl", true);
  control(g, "rect", { x: cx + 20, y: oy, width: 30, height: 18, rx: 4 }, { type: "fxOnOff", name: "FX On/Off" });
  label(g, cx + 35, oy - 4, "FX On", true);

  // Mic(s)
  const micY = oy + 46;
  for (let i = 0; i < mics; i++) {
    const mx = cx - 30 + i * 60;
    control(g, "circle", { cx: mx, cy: micY, r: 12 }, { type: "micLevel", name: mics > 1 ? `Mic ${i + 1} Level` : "Mic Level" });
    control(g, "circle", { cx: mx, cy: micY + 30, r: 10 }, { type: "micTone", name: mics > 1 ? `Mic ${i + 1} Tone` : "Mic Tone" });
  }
  label(g, cx, micY + 48, mics > 1 ? "Mic 1/2" : "Mic", true);

  // Master / Booth / Headphone
  const knobY = micY + 76;
  control(g, "circle", { cx: cx - 45, cy: knobY, r: 12 }, { type: "masterLevel", name: "Master Level" });
  label(g, cx - 45, knobY + 26, "Master", true);
  control(g, "circle", { cx: cx - 15, cy: knobY, r: 12 }, { type: "boothLevel", name: "Booth Level" });
  label(g, cx - 15, knobY + 26, "Booth", true);
  control(g, "circle", { cx: cx + 15, cy: knobY, r: 12 }, { type: "headphoneMix", name: "Headphone Mix / Split Cue" });
  label(g, cx + 15, knobY + 26, "Ph Mix", true);
  control(g, "circle", { cx: cx + 45, cy: knobY, r: 12 }, { type: "headphoneLevel", name: "Headphone Level" });
  label(g, cx + 45, knobY + 26, "Ph Lvl", true);

  // Crossfader
  const xfY = knobY + 60;
  control(g, "rect", { x: cx - 70, y: xfY, width: 140, height: 18, rx: 4 },
    { type: "crossfader", name: "Crossfader", cls: "ctrl ctrl-fader-slot" });
  control(g, "rect", { x: cx - 10, y: xfY - 4, width: 20, height: 26, rx: 4 },
    { type: "crossfader", name: "Crossfader", cls: "ctrl ctrl-fader-slot" });
  label(g, cx, xfY + 36, "Crossfader", true);

  return { bottom: xfY + 40 };
}

// ---------------------------------------------------------------------
// Full layout definitions
// ---------------------------------------------------------------------
const LAYOUTS = {
  cdj: {
    title: "2× Pioneer CDJ-3000 + DJM-900NXS2 Mixer",
    note: "Club-standard two-deck setup: two standalone CDJ media players either side of a dedicated 2-channel mixer.",
    brand: "pioneer",
    build(svg) {
      unitBox(svg, 10, 10, 380, 700, "Pioneer CDJ-3000 — Deck 1", true);
      unitBox(svg, 410, 10, 380, 700, "Pioneer CDJ-3000 — Deck 2", true);
      unitBox(svg, 800, 10, 390, 700, "Pioneer DJM-900NXS2 Mixer", true);

      buildDeck(svg, { ox: 40, oy: 50, deckNum: 1, brand: "pioneer" });
      buildDeck(svg, { ox: 440, oy: 50, deckNum: 2, brand: "pioneer" });

      buildChannelStrip(svg, { ox: 820, oy: 70, deckNum: 1 });
      buildChannelStrip(svg, { ox: 950, oy: 70, deckNum: 2 });
      buildMixerCenter(svg, { ox: 800, oy: 330, w: 130, mics: 1 });
    },
  },

  xdjrx3: {
    title: "Pioneer XDJ-RX3",
    note: "All-in-one 2-channel unit: two decks and a full mixer section built into a single box.",
    brand: "pioneer",
    build(svg) {
      unitBox(svg, 10, 10, 1180, 700, "Pioneer XDJ-RX3", false);
      buildDeck(svg, { ox: 40, oy: 50, deckNum: 1, brand: "pioneer", bigScreen: true });
      buildDeck(svg, { ox: 810, oy: 50, deckNum: 2, brand: "pioneer", bigScreen: true });
      buildChannelStrip(svg, { ox: 470, oy: 70, deckNum: 1 });
      buildChannelStrip(svg, { ox: 620, oy: 70, deckNum: 2 });
      buildMixerCenter(svg, { ox: 480, oy: 380, w: 180, mics: 1, label: "Mixer Section" });
    },
  },

  prime2: {
    title: "Denon DJ Prime 2",
    note: "Compact all-in-one standalone system: two decks, a central touchscreen and a 2-channel mixer in one unit.",
    brand: "denon",
    build(svg) {
      unitBox(svg, 10, 10, 1180, 700, "Denon DJ Prime 2", false);
      buildDeck(svg, { ox: 40, oy: 50, deckNum: 1, brand: "denon", bigScreen: true, compact: true });
      buildDeck(svg, { ox: 810, oy: 50, deckNum: 2, brand: "denon", bigScreen: true, compact: true });
      buildChannelStrip(svg, { ox: 470, oy: 70, deckNum: 1 });
      buildChannelStrip(svg, { ox: 620, oy: 70, deckNum: 2 });
      buildMixerCenter(svg, { ox: 480, oy: 380, w: 180, mics: 1, label: "Mixer Section" });
    },
  },

  prime4: {
    title: "Denon DJ Prime 4",
    note: "4-deck standalone flagship: four players with a shared 4-channel mixer, dual mic inputs and a 10\" touchscreen, all built in.",
    brand: "denon",
    viewBox: "0 0 1200 980",
    build(svg) {
      unitBox(svg, 6, 10, 1188, 940, "Denon DJ Prime 4", false);
      const deckW = 280;
      for (let i = 0; i < 4; i++) {
        buildDeck(svg, { ox: 20 + i * (deckW + 10), oy: 40, deckNum: i + 1, brand: "denon", bigScreen: i === 1 || i === 2, compact: true });
      }
      buildMixerCenter(svg, { ox: 20, oy: 700, w: 1160, mics: 2, label: "Shared 4-Channel Mixer" });
    },
  },

  sc6000: {
    title: "2× Denon SC6000 + X1850 Prime Mixer",
    note: "Club-standard two-deck setup, Denon flavor: two standalone SC6000 media players with large touchscreens either side of an X1850 Prime club mixer.",
    brand: "denon",
    build(svg) {
      unitBox(svg, 10, 10, 380, 700, "Denon SC6000 — Deck 1", true);
      unitBox(svg, 410, 10, 380, 700, "Denon SC6000 — Deck 2", true);
      unitBox(svg, 800, 10, 390, 700, "Denon X1850 Prime Mixer", true);

      buildDeck(svg, { ox: 40, oy: 50, deckNum: 1, brand: "denon", bigScreen: true });
      buildDeck(svg, { ox: 440, oy: 50, deckNum: 2, brand: "denon", bigScreen: true });

      buildChannelStrip(svg, { ox: 820, oy: 70, deckNum: 1 });
      buildChannelStrip(svg, { ox: 950, oy: 70, deckNum: 2 });
      buildMixerCenter(svg, { ox: 800, oy: 330, w: 130, mics: 1 });
    },
  },
};
