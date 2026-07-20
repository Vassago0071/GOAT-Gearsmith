#!/usr/bin/env python3
"""
dj_segmenter.py
---------------
Offline tool that takes a long DJ mix (1-2h, 15+ blended tracks) and cuts it
into approximate, listenable segments. Because tracks in a mix overlap, cuts
are never perfectly clean -- so each exported segment gets:

  * a fade-IN over the first N bars (starting on a downbeat), and
  * a manufactured OUTRO: the last M bars are looped a few times and faded out,
    so the segment ends on a resolved musical phrase instead of mid-blend.

Everything is quantized to the DETECTED DOWNBEAT GRID. That is the whole point:
a loop or a cut that isn't a whole number of bars, snapped to a downbeat, will
audibly stutter. Seconds are only ever used as a fallback.

This is a PROTOTYPE core engine + CLI. Run it on a real set, listen to the
output, and tune the parameters. A GUI with drag-to-adjust boundaries is the
sensible next step once these splits sound right to you.

Dependencies:
    pip install librosa soundfile numpy
Use Python 3.11 (not 3.14) -- some audio deps still lag on the newest builds.

Basic use:
    python dj_segmenter.py mymix.wav -o out/ --tracks 18

Upgrade path for better downbeats: madmom's DBNDownBeatTrackingProcessor or the
`allin1` structure analyzer. Both are heavier installs; librosa's estimate here
is "good enough to listen to" but not sample-accurate on every genre.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

import numpy as np

try:
    import librosa
    import soundfile as sf
except ImportError:
    print("Missing deps. Run:  pip install librosa soundfile numpy", file=sys.stderr)
    raise


# --------------------------------------------------------------------------- #
# Analysis
# --------------------------------------------------------------------------- #

def load_audio(path, sr=44100):
    """Load stereo audio. Returns (stereo [n,2], mono [n], sr)."""
    y, sr = librosa.load(path, sr=sr, mono=False)
    if y.ndim == 1:                       # already mono
        stereo = np.stack([y, y], axis=1)
        mono = y
    else:                                 # shape (channels, n) -> (n, channels)
        stereo = y.T
        if stereo.shape[1] == 1:
            stereo = np.repeat(stereo, 2, axis=1)
        mono = librosa.to_mono(y)
    return stereo.astype(np.float32), mono.astype(np.float32), sr


def run_mixxx_analyzer(audio_path, analyzer_bin):
    """
    Optional, better beatgrid via the mixxx-analyzer binary (bundled by the
    DjManager project: github.com/Radexito/mixxx-analyzer). Mixxx's DSP is a
    real, tested DJ beat-tracker -- worth preferring over librosa's guess.

    KNOWN UNKNOWN: I've only seen the *caller* code in DjManager
    (src/audio/analysisWorker.js), which tells me the top-level JSON keys
    (bpm, key, camelot, lufs, introSecs, outroSecs, beatgrid) but NOT the
    exact shape of `beatgrid`. This function defensively handles a few
    plausible shapes and returns None if none match -- caller falls back to
    librosa. Run once, inspect the printed raw JSON, and tell me the actual
    shape so this can be tightened.

    Returns (tempo_bpm, downbeat_times_list) or None.
    """
    if not analyzer_bin or not os.path.exists(analyzer_bin):
        return None
    try:
        proc = subprocess.run([analyzer_bin, "--json", audio_path],
                               capture_output=True, text=True, timeout=300)
    except Exception as e:
        print(f"[mixxx] failed to run analyzer: {e}", file=sys.stderr)
        return None

    raw = proc.stdout.strip() or proc.stderr.strip()
    if not raw:
        return None
    start, end = raw.find("["), raw.rfind("]")
    payload = raw[start:end + 1] if start >= 0 and end > start else raw
    try:
        data = json.loads(payload)
        result = data[0] if isinstance(data, list) and data else data
    except Exception as e:
        print(f"[mixxx] could not parse JSON ({e}); raw output was:\n{raw[:500]}",
              file=sys.stderr)
        return None

    bpm = result.get("bpm")
    grid = result.get("beatgrid")
    if bpm is None or grid is None:
        print(f"[mixxx] JSON missing bpm/beatgrid, keys were: {list(result.keys())}",
              file=sys.stderr)
        return None

    downbeats = None
    if isinstance(grid, list) and grid and isinstance(grid[0], (int, float)):
        # Shape A: flat list of beat times in seconds -- assume every 4th is a downbeat
        downbeats = grid[0::4]
    elif isinstance(grid, list) and grid and isinstance(grid[0], dict):
        # Shape B: list of {time, isDownbeat} or {time, beatInBar} objects
        first = grid[0]
        if "isDownbeat" in first:
            downbeats = [b["time"] for b in grid if b.get("isDownbeat")]
        elif "beatInBar" in first:
            downbeats = [b["time"] for b in grid if b.get("beatInBar") in (0, 1)]
        elif "time" in first:
            downbeats = [b["time"] for b in grid][0::4]
    elif isinstance(grid, dict) and "firstBeat" in grid and "bpm" in grid:
        # Shape C: anchor + bpm -- synthesize a grid across the track duration
        first_beat = grid["firstBeat"]
        beat_len = 60.0 / grid["bpm"]
        duration = grid.get("durationSecs", 3600)
        n = int(duration / (beat_len * 4))
        downbeats = [first_beat + i * beat_len * 4 for i in range(n)]

    if downbeats is None:
        print(f"[mixxx] unrecognized beatgrid shape, got: {str(grid)[:300]}",
              file=sys.stderr)
        return None

    print(f"[mixxx] used real analyzer: bpm={bpm}, {len(downbeats)} downbeats")
    return float(bpm), [float(t) for t in downbeats]


def find_default_analyzer():
    """Look for a mixxx-analyzer binary on PATH under common names."""
    for name in ("mixxx-analyzer", "analysis", "analysis.exe", "mixxx-analyzer.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


def estimate_downbeats(mono, sr, beats_per_bar=4):
    """
    Track beats, then guess the bar phase (which beat is the '1') by picking
    the phase whose beats carry the most onset energy on average. Returns
    (tempo_bpm, beat_times, downbeat_times).
    """
    tempo, beat_frames = librosa.beat.beat_track(y=mono, sr=sr, units="frames")
    tempo = float(np.atleast_1d(tempo)[0])
    beat_times = librosa.frames_to_time(beat_frames, sr=sr)
    if len(beat_times) < beats_per_bar:
        return tempo, beat_times, beat_times.copy()

    onset_env = librosa.onset.onset_strength(y=mono, sr=sr)
    onset_times = librosa.times_like(onset_env, sr=sr)
    beat_strength = np.interp(beat_times, onset_times, onset_env)

    best_phase, best_score = 0, -np.inf
    for phase in range(beats_per_bar):
        vals = beat_strength[phase::beats_per_bar]
        if len(vals) and vals.mean() > best_score:
            best_score, best_phase = vals.mean(), phase

    downbeat_times = beat_times[best_phase::beats_per_bar]
    return tempo, beat_times, downbeat_times


def detect_boundaries(mono, sr, n_segments, hop=512):
    """
    Structural segmentation. Stacks chroma (harmonic/key changes -> new track)
    and MFCC (timbre changes) and runs librosa's agglomerative clustering to
    split the timeline into ~n_segments contiguous chunks. Returns boundary
    times in seconds (excluding 0 and end).
    """
    chroma = librosa.feature.chroma_cqt(y=mono, sr=sr, hop_length=hop)
    mfcc = librosa.feature.mfcc(y=mono, sr=sr, hop_length=hop, n_mfcc=13)
    feat = np.vstack([
        librosa.util.normalize(chroma, axis=0),
        librosa.util.normalize(mfcc, axis=0),
    ])
    # agglomerative wants number of SEGMENTS; guard against silly values
    k = max(2, int(n_segments))
    bound_frames = librosa.segment.agglomerative(feat, k)
    bound_times = librosa.frames_to_time(bound_frames, sr=sr, hop_length=hop)
    # drop the leading 0 boundary; we add real start/end later
    bound_times = [float(t) for t in bound_times if t > 1.0]
    return bound_times


def snap_to_downbeats(times, downbeat_times):
    """Snap each boundary to the nearest downbeat so cuts land on a bar '1'."""
    if len(downbeat_times) == 0:
        return sorted(set(times))
    db = np.asarray(downbeat_times)
    snapped = [float(db[np.argmin(np.abs(db - t))]) for t in times]
    return sorted(set(snapped))


def merge_close(times, min_gap_s):
    """Drop boundaries that sit closer than min_gap_s (kills intra-track splits)."""
    out = []
    for t in sorted(times):
        if not out or (t - out[-1]) >= min_gap_s:
            out.append(t)
    return out


def build_segments(duration_s, boundaries):
    """Turn interior boundaries into [(start, end), ...] covering the whole set."""
    pts = [0.0] + list(boundaries) + [duration_s]
    pts = sorted(set(pts))
    return [(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]


# --------------------------------------------------------------------------- #
# Export helpers  (all bar-quantized)
# --------------------------------------------------------------------------- #

def cosine_ramp(n, rising):
    """Smooth 0->1 (rising) or 1->0 fade of length n samples."""
    if n <= 0:
        return np.ones(0, dtype=np.float32)
    x = np.linspace(0, np.pi / 2, n, dtype=np.float32)
    curve = np.sin(x) if rising else np.cos(x)
    return curve.astype(np.float32)


def bar_edges_in(start_t, end_t, downbeat_times, tempo, beats_per_bar):
    """
    Return downbeat times that fall inside [start_t, end_t]. Falls back to a
    synthetic grid from the tempo if we don't have enough real downbeats.
    """
    db = np.asarray(downbeat_times)
    inside = db[(db >= start_t) & (db <= end_t)]
    if len(inside) >= 2:
        return inside.tolist()
    bar = beats_per_bar * 60.0 / max(tempo, 1e-6)
    n = int((end_t - start_t) / bar)
    return [start_t + i * bar for i in range(n + 1)]


def t2s(t, sr):
    return int(round(t * sr))


def apply_fade(chunk, n, rising):
    """Fade the first (rising) or last (falling) n samples of a stereo chunk."""
    n = min(n, len(chunk))
    if n <= 0:
        return chunk
    ramp = cosine_ramp(n, rising)[:, None]  # (n,1) broadcast over channels
    out = chunk.copy()
    if rising:
        out[:n] *= ramp
    else:
        out[-n:] *= ramp
    return out


def make_segment_audio(stereo, sr, start_t, end_t, downbeat_times, tempo,
                       fade_in_bars, outro_loop_bars, outro_loop_reps,
                       fade_out_bars, beats_per_bar):
    """
    Build one exported segment:
        [ body, faded in over first `fade_in_bars` ]
        + [ last `outro_loop_bars` looped `outro_loop_reps`x, whole thing faded out ]
    All lengths come from the real bar grid inside the segment.
    """
    edges = bar_edges_in(start_t, end_t, downbeat_times, tempo, beats_per_bar)
    if len(edges) < 2:
        # too short to bar-align: just return a plain faded slice
        body = stereo[t2s(start_t, sr):t2s(end_t, sr)].copy()
        edge = min(len(body), int(0.5 * sr))
        body = apply_fade(apply_fade(body, edge, rising=True), edge, rising=False)
        return body

    body = stereo[t2s(edges[0], sr):t2s(edges[-1], sr)].copy()

    # fade IN over first N bars
    if fade_in_bars > 0 and len(edges) > fade_in_bars:
        fi_end = t2s(edges[fade_in_bars], sr) - t2s(edges[0], sr)
        body = apply_fade(body, fi_end, rising=True)

    # build OUTRO from the last `outro_loop_bars` bars
    outro = np.zeros((0, stereo.shape[1]), dtype=np.float32)
    if outro_loop_bars > 0 and outro_loop_reps > 0 and len(edges) > outro_loop_bars:
        loop_start_t = edges[-1 - outro_loop_bars]
        loop = stereo[t2s(loop_start_t, sr):t2s(edges[-1], sr)].copy()
        xf = min(int(0.010 * sr), len(loop) // 4)   # 10ms declick crossfade
        pieces = []
        for i in range(outro_loop_reps):
            seg = loop.copy()
            if xf > 0 and i > 0:
                # equal-power crossfade join with previous tail
                a = pieces[-1][-xf:]
                b = seg[:xf]
                fade = cosine_ramp(xf, rising=True)[:, None]
                joined = a * (1 - fade) + b * fade
                pieces[-1][-xf:] = joined
                seg = seg[xf:]
            pieces.append(seg)
        outro = np.concatenate(pieces, axis=0)
        # fade the WHOLE outro out over its length (approx fade_out_bars worth)
        fo = len(outro) if fade_out_bars <= 0 else min(len(outro),
             int((fade_out_bars / max(outro_loop_bars, 1)) * len(loop) * outro_loop_reps))
        outro = apply_fade(outro, len(outro), rising=False)

    return np.concatenate([body, outro], axis=0)


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #

def process(path, out_dir, n_tracks=None, min_gap_s=45.0, beats_per_bar=4,
            fade_in_bars=2, outro_loop_bars=2, outro_loop_reps=2,
            fade_out_bars=4, sr=44100, dry_run=False, analyzer_bin=None):
    os.makedirs(out_dir, exist_ok=True)
    print(f"[load] {path}")
    stereo, mono, sr = load_audio(path, sr=sr)
    duration_s = len(mono) / sr
    print(f"[load] {duration_s/60:.1f} min @ {sr} Hz")

    # Prefer the real mixxx-analyzer beatgrid over librosa's guess, if available.
    analyzer_bin = analyzer_bin or find_default_analyzer()
    mixxx_result = run_mixxx_analyzer(path, analyzer_bin) if analyzer_bin else None
    if mixxx_result:
        tempo, downbeats = mixxx_result
        beats = downbeats  # beats list only used for a print count below
        print(f"[grid] source=mixxx-analyzer  tempo~{tempo:.1f} BPM, {len(downbeats)} bars")
    else:
        if analyzer_bin:
            print("[grid] mixxx-analyzer present but output unusable, falling back to librosa")
        tempo, beats, downbeats = estimate_downbeats(mono, sr, beats_per_bar)
        print(f"[grid] source=librosa  tempo~{tempo:.1f} BPM, {len(beats)} beats, {len(downbeats)} bars")

    if n_tracks is None:
        n_tracks = max(2, int(round(duration_s / 300)))  # ~5 min/track guess
        print(f"[seg ] no --tracks given, guessing {n_tracks}")

    raw = detect_boundaries(mono, sr, n_tracks)
    snapped = snap_to_downbeats(raw, downbeats)
    merged = merge_close(snapped, min_gap_s)
    segments = build_segments(duration_s, merged)
    print(f"[seg ] {len(segments)} segments after snap+merge:")
    for i, (a, b) in enumerate(segments, 1):
        print(f"        {i:02d}: {a/60:6.2f}m -> {b/60:6.2f}m  ({(b-a):5.1f}s)")

    if dry_run:
        print("[dry ] --dry-run set, no audio written.")
        return segments

    for i, (a, b) in enumerate(segments, 1):
        audio = make_segment_audio(
            stereo, sr, a, b, downbeats, tempo,
            fade_in_bars, outro_loop_bars, outro_loop_reps,
            fade_out_bars, beats_per_bar)
        out_path = os.path.join(out_dir, f"segment_{i:02d}.wav")
        sf.write(out_path, audio, sr)
        print(f"[write] {out_path}  ({len(audio)/sr:.1f}s)")
    return segments


def main():
    p = argparse.ArgumentParser(description="Split a DJ mix into looped/faded segments.")
    p.add_argument("input", help="path to the mix (wav/mp3/flac/...)")
    p.add_argument("-o", "--out", default="segments", help="output folder")
    p.add_argument("--tracks", type=int, default=None,
                   help="expected number of tracks (better than the auto guess)")
    p.add_argument("--min-gap", type=float, default=45.0,
                   help="min seconds between cuts (kills false intra-track splits)")
    p.add_argument("--beats-per-bar", type=int, default=4)
    p.add_argument("--fade-in-bars", type=int, default=2)
    p.add_argument("--outro-loop-bars", type=int, default=2)
    p.add_argument("--outro-loop-reps", type=int, default=2)
    p.add_argument("--fade-out-bars", type=int, default=4)
    p.add_argument("--dry-run", action="store_true",
                   help="print the split plan without writing audio")
    p.add_argument("--analyzer-bin", default=None,
                   help="path to mixxx-analyzer binary for a better beatgrid "
                        "(auto-detected on PATH if not given; falls back to "
                        "librosa if missing or output is unusable)")
    args = p.parse_args()

    process(args.input, args.out, n_tracks=args.tracks, min_gap_s=args.min_gap,
            beats_per_bar=args.beats_per_bar, fade_in_bars=args.fade_in_bars,
            outro_loop_bars=args.outro_loop_bars, outro_loop_reps=args.outro_loop_reps,
            fade_out_bars=args.fade_out_bars, dry_run=args.dry_run,
            analyzer_bin=args.analyzer_bin)


if __name__ == "__main__":
    main()
