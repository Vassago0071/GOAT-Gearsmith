# DJ Controller Guide

A standalone, static web app — separate from the DJ Set Segmenter tool in the
rest of this repo. It's an interactive reference for club DJ gear: pick a
setup, then click any button, knob, jog wheel, fader or pad on the diagram to
read what it actually does.

## Layouts included
- **2× Pioneer CDJ-3000 + DJM-900NXS2** (two standalone players + mixer)
- **Pioneer XDJ-RX3** (all-in-one, 2-channel)
- **Denon DJ Prime 2** (all-in-one, 2-channel)
- **Denon DJ Prime 4** (all-in-one, 4-deck flagship)
- **2× Denon SC6000 + X1850 Prime Mixer** (two standalone players + mixer)

## Run it
No build step or dependencies — it's plain HTML/CSS/JS.

```
cd dj-controller-guide
python3 -m http.server 8080
```

Then open http://localhost:8080 in a browser. (Opening `index.html` directly
via `file://` also works in most browsers.)

## Notes on the diagrams
Each controller is drawn as a schematic (not a photo) so every clickable
shape maps to a real control — jog wheel, transport, tempo fader, loop
controls, beat jump, performance pads with mode buttons, EQ/filter/gain per
channel, crossfader, mic/FX/master/booth section — positioned roughly where
it sits on the real hardware. Using schematics instead of product photos
keeps the app dependency-free and avoids using anyone else's copyrighted
images.

Descriptions are brand-aware in a couple of places where Pioneer and Denon
genuinely work differently (e.g. Denon's push-turn-push loop encoder vs.
Pioneer's separate Loop In/Out buttons).

## Extending
All layout + control data lives in `controllers.js`:
- `DESCRIPTIONS` — the text shown in the info panel, keyed by control type
  (or a `(brand) => string` function when Pioneer/Denon differ).
- `buildDeck`, `buildChannelStrip`, `buildMixerCenter` — reusable SVG builders.
- `LAYOUTS` — one entry per selectable setup; each `build(svg)` composes the
  deck/mixer builders into that unit's arrangement.

To add a new controller layout, add an entry to `LAYOUTS` that arranges
`buildDeck`/`buildChannelStrip`/`buildMixerCenter` calls, and add any new
control types to `DESCRIPTIONS`.
