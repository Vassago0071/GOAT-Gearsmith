#!/usr/bin/env python3
"""
music_organizer.py
------------------
Scans one or more folders of audio files, analyzes each (BPM, key, Camelot
code via mixxx-analyzer; falls back to librosa BPM-only), reads ID3 tags for
genre/artist/title (skipped silently when missing), and produces a sortable
index -- CSV + JSON -- WITHOUT touching your files.

Optional renaming (--rename) is opt-in, previewed first, never overwrites,
and requires --apply to actually do anything.

Design decisions baked in (from Eugene's spec):
  * Non-destructive by default: index/report only.
  * Genre from ID3 tags only; missing tag => blank, no guessing.
  * Sort keys: bpm | key (Camelot alphanumeric: 1A,1B,2A...12B) | genre.
  * Analysis results are cached (per path+mtime) so re-runs are fast --
    a full library scan with mixxx-analyzer is slow the first time only.

Dependencies:
    pip install mutagen            (ID3 tags)
    pip install librosa soundfile  (only needed for the BPM fallback)
mixxx-analyzer binary: same one used by dj_segmenter.py; pass --analyzer-bin
or have it on PATH.

Usage:
    # index your library + the split-mix output folder, sorted by Camelot key
    python music_organizer.py "F:\\Music" "F:\\Downloads\\DJsplit\\out" --sort key

    # sort by bpm, write reports somewhere specific
    python music_organizer.py "F:\\Music" --sort bpm -o reports/

    # preview renames like "8A - 124 - trackname.mp3" (no changes yet)
    python music_organizer.py "F:\\Music" --rename "{camelot} - {bpm} - {name}"

    # actually apply them
    python music_organizer.py "F:\\Music" --rename "{camelot} - {bpm} - {name}" --apply
"""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".aiff", ".aif", ".wma"}

# --------------------------------------------------------------------------- #
# Analysis (mixxx-analyzer preferred, librosa BPM fallback)
# --------------------------------------------------------------------------- #

def find_default_analyzer():
    for name in ("mixxx-analyzer", "mixxx-analyzer.exe", "analysis", "analysis.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


def run_mixxx_analyzer(audio_path, analyzer_bin):
    """Returns dict with bpm/key/camelot/lufs or None. Same defensive parsing
    approach as dj_segmenter.py -- we know the top-level keys from DjManager's
    caller code, shapes verified working on Eugene's machine."""
    if not analyzer_bin or not os.path.exists(analyzer_bin):
        return None
    try:
        proc = subprocess.run([analyzer_bin, "--json", audio_path],
                              capture_output=True, text=True, timeout=300)
    except Exception as e:
        print(f"[mixxx] {os.path.basename(audio_path)}: analyzer failed: {e}",
              file=sys.stderr)
        return None
    raw = proc.stdout.strip() or proc.stderr.strip()
    if not raw:
        return None
    start, end = raw.find("["), raw.rfind("]")
    payload = raw[start:end + 1] if start >= 0 and end > start else raw
    try:
        data = json.loads(payload)
        result = data[0] if isinstance(data, list) and data else data
    except Exception:
        return None
    if not isinstance(result, dict):
        return None
    out = {}
    for k in ("bpm", "key", "camelot", "lufs"):
        if k in result and result[k] is not None:
            out[k] = result[k]
    return out or None


def librosa_bpm(audio_path):
    """BPM-only fallback. Key detection deliberately NOT attempted here --
    librosa has no reliable key estimator and a wrong key in a DJ index is
    worse than a blank one."""
    try:
        import librosa
        import numpy as np
        y, sr = librosa.load(audio_path, sr=22050, mono=True, duration=120)
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        return float(np.atleast_1d(tempo)[0])
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# ID3 / metadata tags
# --------------------------------------------------------------------------- #

def read_tags(audio_path):
    """Genre/artist/title from tags via mutagen. Missing => blanks, no guessing."""
    out = {"genre": "", "artist": "", "title": ""}
    try:
        from mutagen import File as MutagenFile
    except ImportError:
        return out  # mutagen not installed; tags silently unavailable
    try:
        mf = MutagenFile(audio_path, easy=True)
        if mf is None or not mf.tags:
            return out
        for field in out:
            vals = mf.tags.get(field)
            if vals:
                out[field] = str(vals[0]).strip()
    except Exception:
        pass
    return out


# --------------------------------------------------------------------------- #
# Cache
# --------------------------------------------------------------------------- #

def cache_key(path):
    st = os.stat(path)
    return hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}"
                        .encode()).hexdigest()


def load_cache(cache_path):
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache(cache_path, cache):
    try:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(cache, f)
    except Exception as e:
        print(f"[cache] could not save: {e}", file=sys.stderr)


# --------------------------------------------------------------------------- #
# Sorting
# --------------------------------------------------------------------------- #

CAMELOT_RE = re.compile(r"^\s*(\d{1,2})\s*([ABab])\s*$")

def camelot_sort_key(cam):
    """'8A' -> (8, 0); '8B' -> (8, 1); unparseable/blank -> sorts last."""
    m = CAMELOT_RE.match(str(cam or ""))
    if not m:
        return (99, 9, str(cam))
    return (int(m.group(1)), 0 if m.group(2).upper() == "A" else 1, "")


def fold_bpm(records, fold_range, fold_down=False, fold_all=False):
    """
    Range-based tempo folding, LOW SIDE ONLY by default. fold_range =
    (low, high), e.g. (100, 150). BPMs below `low` are multiplied by x2,
    x1.5, or x3; a fold applies only if EXACTLY ONE candidate lands in
    range. BPMs ABOVE `high` are left untouched unless fold_down=True,
    because fast readings in a real library are usually genuine (psytrance:
    150-170+) while slow readings are usually tracker errors -- symmetric
    folding demonstrably corrupted correct psy tempos.

    Ambiguous cases are flagged in 'fold_note' for --overrides resolution.
    Raw value is ALWAYS preserved in bpm_raw. Folding is a lens, never a
    rewrite.
    """
    CANDIDATES_UP = (2.0, 1.5, 3.0)
    CANDIDATES_DOWN = (0.5, 2.0 / 3.0)
    low, high = fold_range
    folded = ambiguous = trusted = 0
    for r in records:
        r["bpm_raw"] = r["bpm"]
        r["fold_note"] = ""
        bpm = r["bpm"]
        if not bpm or low <= bpm <= high:
            continue
        if bpm > high and not fold_down:
            # Above range: left alone by default. Fast readings are usually
            # REAL music (psytrance runs 150-170+), while slow readings are
            # usually tracker errors. Symmetric folding corrupted genuine
            # psy tempos in practice -- hence this asymmetry.
            continue
        # THE KEY RULE (learned from a real 469-track scan): a working
        # mixxx-analyzer reading outside the range is usually REAL music
        # (lounge at 86-95 BPM); only the librosa FALLBACK produces the
        # half/two-thirds-tempo garbage worth folding. So by default we
        # only fold values the fallback produced. fold_all overrides this.
        source = r.get("bpm_source", "")
        if source == "mixxx" and not fold_all:
            r["fold_note"] = "out of range but analyzer-verified; trusted"
            trusted += 1
            continue
        cands = CANDIDATES_UP if bpm < low else CANDIDATES_DOWN
        hits = [round(bpm * m, 2) for m in cands if low <= bpm * m <= high]
        if len(hits) == 1:
            r["bpm"] = hits[0]
            r["fold_note"] = f"folded x{hits[0]/bpm:.3g} ({source or 'unknown source'})"
            folded += 1
        elif len(hits) > 1:
            r["fold_note"] = f"AMBIGUOUS: could be {', '.join(str(h) for h in hits)}"
            ambiguous += 1
        else:
            r["fold_note"] = "outside range, no fold fits"
    if folded or ambiguous or trusted:
        print(f"[fold] {folded} folded into {low}-{high}; {trusted} out-of-range "
              f"but analyzer-verified (kept); {ambiguous} ambiguous "
              f"(see fold_note column -- resolve via --overrides)")
    return records


def load_overrides(path):
    """
    Manual corrections file: a CSV with a 'filename' column (basename, e.g.
    segment_14.wav) plus any of: bpm, camelot, key, genre, artist, title.
    Only non-empty cells override. Exists because some tracks (no-kick, sparse)
    are genuinely ambiguous to ANY analyzer -- half/double tempo can't be
    resolved algorithmically, only by ear.
    """
    if not path:
        return {}
    overrides = {}
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                name = (row.get("filename") or "").strip()
                if not name:
                    continue
                fields = {}
                for k in ("bpm", "camelot", "key", "genre", "artist", "title"):
                    v = (row.get(k) or "").strip()
                    if v:
                        fields[k] = float(v) if k == "bpm" else v
                if fields:
                    overrides[name.lower()] = fields
    except FileNotFoundError:
        print(f"[override] file not found: {path}", file=sys.stderr)
    return overrides


def _basename_any(path):
    """Basename that handles both / and \\ regardless of host OS."""
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def apply_overrides(records, overrides):
    if not overrides:
        return records
    hit = 0
    for r in records:
        name = _basename_any(r["path"]).lower()
        if name in overrides:
            if "bpm" in overrides[name] and "bpm_raw" not in r:
                r["bpm_raw"] = r["bpm"]
            r.update(overrides[name])
            r["overridden"] = True
            hit += 1
    print(f"[override] applied to {hit} file(s)")
    return records


# --------------------------------------------------------------------------- #
# Duplicate detection (report-only; never touches files)
# --------------------------------------------------------------------------- #

TRACKNUM_RE = re.compile(r"^\s*\d{1,3}\s*[\.\-_)\s]\s*")
WS_RE = re.compile(r"\s+")

def normalize_name(record):
    """
    Canonical name for duplicate grouping. Prefers artist+title tags; falls
    back to the filename stem with leading track numbers stripped ('01. ',
    '24 - '). Parenthetical content (remix names) is deliberately KEPT --
    different remixes of one song are different tracks, not duplicates.
    """
    artist = (record.get("artist") or "").strip()
    title = (record.get("title") or "").strip()
    if artist and title:
        base = f"{artist} - {title}"
    else:
        base = os.path.splitext(_basename_any(record["path"]))[0]
        base = TRACKNUM_RE.sub("", base)
    base = base.lower().replace("_", " ")
    base = WS_RE.sub(" ", base).strip()
    return base


def get_duration(path):
    """Duration in seconds from the file header via mutagen -- no decode."""
    try:
        from mutagen import File as MutagenFile
        mf = MutagenFile(path)
        if mf is not None and mf.info is not None:
            return float(mf.info.length)
    except Exception:
        pass
    return None


def find_duplicates(records):
    """
    Two tiers:
      'name'  -- identical normalized artist-title/filename: near-certain dupes.
      'audio' -- same camelot + bpm within 0.5 + duration within 2s but
                 DIFFERENT names: possible dupes only (distinct tracks can
                 legitimately share key and tempo), listed for human review.
    Returns list of (match_type, [records...]) groups.
    """
    groups = []

    by_name = {}
    for r in records:
        by_name.setdefault(normalize_name(r), []).append(r)
    named_dupe_paths = set()
    for name, members in sorted(by_name.items()):
        if len(members) > 1:
            groups.append(("name", members))
            named_dupe_paths.update(m["path"] for m in members)

    # audio tier: only among records NOT already caught by name, with usable data
    candidates = [r for r in records
                  if r["path"] not in named_dupe_paths
                  and r.get("bpm") and r.get("camelot")]
    for r in candidates:
        r["_dur"] = get_duration(r["path"])
    candidates = [r for r in candidates if r["_dur"]]
    candidates.sort(key=lambda r: (r["camelot"], r["bpm"]))
    used = set()
    for i, a in enumerate(candidates):
        if id(a) in used:
            continue
        cluster = [a]
        for b in candidates[i + 1:]:
            if id(b) in used:
                continue
            if (b["camelot"] == a["camelot"]
                    and abs(b["bpm"] - a["bpm"]) <= 0.5
                    and abs(b["_dur"] - a["_dur"]) <= 2.0):
                cluster.append(b)
        if len(cluster) > 1:
            for m in cluster:
                used.add(id(m))
            groups.append(("audio", cluster))
    return groups


def write_dupes_report(groups, out_dir):
    path = os.path.join(out_dir, "duplicates.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["group", "match_type", "path", "bpm", "camelot", "duration_s"])
        for gi, (mtype, members) in enumerate(groups, 1):
            for m in members:
                w.writerow([gi, mtype, m["path"], m.get("bpm"),
                            m.get("camelot"), round(m.get("_dur") or 0, 1) or ""])
    n_name = sum(1 for t, _ in groups if t == "name")
    n_audio = sum(1 for t, _ in groups if t == "audio")
    n_files = sum(len(m) for _, m in groups)
    print(f"[dupes] {n_name} name-match group(s) (near-certain), "
          f"{n_audio} audio-match group(s) (review by ear), "
          f"{n_files} files involved")
    print(f"[write] {path}")


def sort_records(records, mode):
    if mode == "bpm":
        return sorted(records, key=lambda r: (r["bpm"] is None, r["bpm"] or 0))
    if mode == "key":
        return sorted(records, key=lambda r: camelot_sort_key(r["camelot"]))
    if mode == "genre":
        return sorted(records, key=lambda r: (r["genre"] == "", r["genre"].lower(),
                                              r["bpm"] or 0))
    return records


# --------------------------------------------------------------------------- #
# Rename (opt-in, previewed, never overwrites)
# --------------------------------------------------------------------------- #

INVALID_FS = re.compile(r'[<>:"/\\|?*]')

def build_new_name(record, template):
    fields = {
        "bpm": int(round(record["bpm"])) if record["bpm"] else "xxx",
        "key": record["key"] or "xx",
        "camelot": record["camelot"] or "xx",
        "genre": record["genre"] or "unknown",
        "artist": record["artist"] or "",
        "title": record["title"] or "",
        "name": os.path.splitext(os.path.basename(record["path"]))[0],
    }
    try:
        stem = template.format(**fields)
    except KeyError as e:
        raise SystemExit(f"Unknown placeholder in --rename template: {e}. "
                         f"Valid: {', '.join(fields)}")
    stem = INVALID_FS.sub("_", stem).strip().rstrip(".")
    ext = os.path.splitext(record["path"])[1]
    return stem + ext


def do_renames(records, template, apply):
    planned, skipped = [], []
    for r in records:
        new_name = build_new_name(r, template)
        new_path = os.path.join(os.path.dirname(r["path"]), new_name)
        if os.path.abspath(new_path) == os.path.abspath(r["path"]):
            continue
        if os.path.exists(new_path):
            skipped.append((r["path"], new_path, "target exists"))
            continue
        planned.append((r["path"], new_path))

    print(f"\n[rename] {len(planned)} planned, {len(skipped)} skipped")
    for old, new in planned:
        print(f"  {os.path.basename(old)}\n    -> {os.path.basename(new)}")
    for old, new, why in skipped:
        print(f"  SKIP ({why}): {os.path.basename(old)}")

    if not apply:
        print("\n[rename] PREVIEW ONLY. Re-run with --apply to perform these renames.")
        return
    done = 0
    for old, new in planned:
        try:
            os.rename(old, new)
            done += 1
        except Exception as e:
            print(f"  FAILED {os.path.basename(old)}: {e}", file=sys.stderr)
    print(f"[rename] applied {done}/{len(planned)}")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def scan_files(folders):
    files = []
    for folder in folders:
        if os.path.isfile(folder):
            files.append(folder)
            continue
        for root, _dirs, names in os.walk(folder):
            for n in names:
                if os.path.splitext(n)[1].lower() in AUDIO_EXTS:
                    files.append(os.path.join(root, n))
    return sorted(set(files))


def analyze_all(files, analyzer_bin, cache_path):
    cache = load_cache(cache_path)
    records, dirty = [], False
    for i, path in enumerate(files, 1):
        try:
            ck = cache_key(path)
        except OSError:
            continue
        if ck in cache:
            rec = cache[ck]
        else:
            print(f"[scan] ({i}/{len(files)}) {os.path.basename(path)}")
            analysis = run_mixxx_analyzer(path, analyzer_bin) or {}
            bpm_source = "mixxx" if "bpm" in analysis else ""
            if "bpm" not in analysis:
                bpm = librosa_bpm(path)
                if bpm:
                    analysis["bpm"] = bpm
                    bpm_source = "librosa"
            tags = read_tags(path)
            rec = {
                "bpm": analysis.get("bpm"),
                "bpm_source": bpm_source,
                "key": analysis.get("key", ""),
                "camelot": analysis.get("camelot", ""),
                "lufs": analysis.get("lufs"),
                **tags,
            }
            cache[ck] = rec
            dirty = True
        records.append({**rec, "path": path})
    if dirty:
        save_cache(cache_path, cache)
    return records


def write_reports(records, out_dir, sort_mode):
    os.makedirs(out_dir, exist_ok=True)
    cols = ["path", "bpm", "bpm_raw", "bpm_source", "fold_note", "camelot", "key", "genre", "artist", "title", "lufs"]
    csv_path = os.path.join(out_dir, f"library_by_{sort_mode}.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in records:
            w.writerow(r)
    json_path = os.path.join(out_dir, f"library_by_{sort_mode}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=1)
    print(f"[write] {csv_path}")
    print(f"[write] {json_path}")


def main():
    p = argparse.ArgumentParser(description="Index and sort a music library by "
                                            "bpm/key/genre. Non-destructive by "
                                            "default; renaming is opt-in.")
    p.add_argument("folders", nargs="+", help="folders (or files) to scan")
    p.add_argument("--sort", choices=["bpm", "key", "genre"], default="bpm")
    p.add_argument("-o", "--out", default="library_reports")
    p.add_argument("--analyzer-bin", default=None,
                   help="path to mixxx-analyzer (auto-detected on PATH if omitted)")
    p.add_argument("--cache", default=".music_organizer_cache.json",
                   help="analysis cache file (delete it to force re-analysis)")
    p.add_argument("--rename", default=None, metavar="TEMPLATE",
                   help="rename template, e.g. \"{camelot} - {bpm} - {name}\". "
                        "Placeholders: bpm, key, camelot, genre, artist, title, "
                        "name. PREVIEW ONLY unless --apply is also given.")
    p.add_argument("--fold-into", default=None, metavar="LOW-HIGH",
                   help="opt-in tempo folding into a plausible range, e.g. "
                        "'100-150'. Folds SLOW outliers upward (x2/x1.5/x3) "
                        "only when exactly one factor lands in range. Fast "
                        "outliers are left alone unless --fold-down is also "
                        "given (fast readings are usually real: psytrance). "
                        "Raw value always kept in bpm_raw. OFF by default.")
    p.add_argument("--fold-down", action="store_true",
                   help="also fold too-FAST readings downward into range. "
                        "Dangerous on libraries containing genuinely fast "
                        "genres; off by default.")
    p.add_argument("--fold-all", action="store_true",
                   help="fold analyzer-verified out-of-range values too. By "
                        "default only fallback (librosa) readings are folded, "
                        "because a working analyzer reading outside the range "
                        "is usually genuinely slow/fast music (e.g. lounge at "
                        "86-95 BPM), while fallback readings are usually "
                        "half/two-thirds-tempo errors.")
    p.add_argument("--overrides", default=None, metavar="CSV",
                   help="manual corrections CSV: 'filename' column (basename) "
                        "plus any of bpm,camelot,key,genre,artist,title. "
                        "Applied AFTER folding, so hand values always win.")
    p.add_argument("--dupes", action="store_true",
                   help="detect duplicate tracks (report-only): exact "
                        "name matches = near-certain; same key+bpm+duration "
                        "with different names = possible, review by ear. "
                        "Writes duplicates.csv next to the other reports.")
    p.add_argument("--apply", action="store_true",
                   help="actually perform renames (otherwise preview)")
    args = p.parse_args()

    analyzer_bin = args.analyzer_bin or find_default_analyzer()
    if analyzer_bin:
        print(f"[init] analyzer: {analyzer_bin}")
    else:
        print("[init] no mixxx-analyzer found; BPM via librosa fallback, no key data")

    files = scan_files(args.folders)
    print(f"[init] {len(files)} audio files found")
    if not files:
        return

    records = analyze_all(files, analyzer_bin, args.cache)
    if args.fold_into:
        try:
            lo, hi = (float(x) for x in args.fold_into.replace(":", "-").split("-", 1))
        except ValueError:
            raise SystemExit(f"--fold-into expects LOW-HIGH, e.g. 100-150, "
                             f"got: {args.fold_into}")
        records = fold_bpm(records, (lo, hi), fold_down=args.fold_down, fold_all=args.fold_all)
    else:
        for r in records:
            r["bpm_raw"] = r["bpm"]
            r["fold_note"] = ""
    records = apply_overrides(records, load_overrides(args.overrides))
    records = sort_records(records, args.sort)
    write_reports(records, args.out, args.sort)

    missing_genre = sum(1 for r in records if not r["genre"])
    if missing_genre:
        print(f"[note] {missing_genre}/{len(records)} files have no genre tag "
              f"(expected for rips/exported segments; not guessed)")

    if args.dupes:
        write_dupes_report(find_duplicates(records), args.out)

    if args.rename:
        do_renames(records, args.rename, args.apply)


if __name__ == "__main__":
    main()