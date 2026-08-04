
<img width="2347" height="1373" alt="Screenshot 2026-08-04 203113" src="https://github.com/user-attachments/assets/148e8d7d-8af4-4d26-aa89-64547ddba88a" />
# DJ Set Segmenter (prototype)

Cuts a long DJ mix into approximate, listenable segments. Overlap between tracks
is accepted; the tool doesn't try to un-mix. Instead each segment is made to
*sound finished*:

- fade **in** over the first couple of bars,
- a manufactured **outro**: the last 2 bars are looped a few times and faded out,
- every cut and loop is snapped to the **detected downbeat grid**.

## Why bar-quantized loops matter
A loop only sounds musical if it's a whole number of bars aligned to a bar "1".
Loop an arbitrary time-slice and it stutters — worse than a plain fade. So loops
and cuts are locked to detected downbeats, never to raw seconds.

## Install
Use **Python 3.11** (some audio deps still lag on 3.14):
```
pip install librosa soundfile numpy
```

## Run
```
# see the split plan without writing any audio:
python dj_segmenter.py mymix.wav --tracks 18 --dry-run

# actually export:
python dj_segmenter.py mymix.wav -o out/ --tracks 18
```
Telling it `--tracks` (roughly how many songs are in the set) gives much better
boundaries than the auto guess.

### Useful knobs
| flag | default | what it does |
|------|---------|--------------|
| `--tracks` | auto (~5min each) | expected song count |
| `--min-gap` | 45 | min seconds between cuts (kills false intra-track splits) |
| `--fade-in-bars` | 2 | fade-in length |
| `--outro-loop-bars` | 2 | how many end bars to loop |
| `--outro-loop-reps` | 2 | how many times to repeat the loop |
| `--fade-out-bars` | 4 | outro fade length |

## What this is NOT
It does not recover the original studio tracks. At a transition the audio is
already summed (and often EQ'd), so the outgoing track's tail is gone. If you
want the *original files*, that's fingerprint-and-download, not splitting.

## About the two repos you shared
Neither `DjManager` nor `djsongmatch` splits mixed audio — that's not a
correction on you, it's just what they actually do:

- **djsongmatch** is key/BPM/FAISS song *recommendation* from a tagged library
  (no raw-audio analysis in it at all) — useful later for suggesting what to
  play next, not for this splitting problem.
- **DjManager** is a library manager, but it bundles a real DJ-grade beat
  analyzer (`mixxx-analyzer`, from Mixxx's own DSP) that outputs BPM, key, and
  a beatgrid via a `--json` CLI. That's a genuinely better tempo/downbeat
  source than librosa's guess, so this tool will use it automatically if
  found on your PATH (or point at it with `--analyzer-bin`), and silently
  fall back to librosa if it's not there or its JSON doesn't parse as
  expected — check the console output either way, it says which one ran.

  Grab the binary for your OS: see `DjManager-master/scripts/download-analyzer.sh`
  or the releases at `github.com/Radexito/mixxx-analyzer`.

  **Caveat**: I've only seen DjManager's *calling* code, not the analyzer's
  source, so I don't know the exact JSON shape of its `beatgrid` field. The
  parser tries a few plausible shapes and logs a warning + the raw keys if
  none match — if that happens, paste me the printed JSON and I'll fix the
  parser to match reality.

## Roadmap
1. **Validate** the split plan on a real set (`--dry-run`), then tune params.
2. If you have `mixxx-analyzer` installed, confirm the console says
   `source=mixxx-analyzer` — if it falls back to librosa, send me the logged
   JSON so the parser can be corrected.
3. **GUI**: waveform view with drag-to-move boundaries + per-segment preview.
   Worth building only once the auto-splits are close.
4. **Name the segments**: djsongmatch's Camelot/BPM matching could eventually
   suggest what to play next in a curated set — separate feature, not part of
   splitting an existing mix.
