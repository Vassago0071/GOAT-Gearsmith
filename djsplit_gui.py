#!/usr/bin/env python3
"""
djsplit_gui.py — v4

New in v4 (per Eugene's 13-point list):
  1  Help overlay top-right of waveform; Help button toggles it
  2  Round DJ-style Play/Stop buttons directly above the waveform
  3  RGB waveform: red = bass, blue = mids, yellow = highs
  4  Save dialogs auto-populate with the mix's name (editable)
  5  Analysis panel shows key, BPM, and length as m:ss
  6  "Build Set…" opens a music FOLDER (see 9)
  7  Boundary markers are numbered
  8  Double-click a segment row to ZOOM the waveform to it; Full View resets
     (per-segment fade overrides come with the segment editor in v5)
  9  Set builder: pick a folder + track count -> orders tracks by Camelot
     key compatibility + tempo proximity (greedy chain) into a set folder
 10  Export asks for a name pattern ({mix}, {n}) — editable, generic possible
 11  Fade/loop controls are rotary knobs (QDial) with labels above; transport
     and action buttons are round, centered, DJ-controller styled
 12  boundaries CSV carries the mix name
 13  Loaded mix name lives in a box at the bottom-right under the waveform

Run:  python djsplit_gui.py     (needs dj_segmenter.py beside it)
Deps: pip install PySide6 librosa soundfile numpy imageio-ffmpeg
"""

import csv
import os
import shutil
import sys

import numpy as np
from PySide6.QtCore import QPoint, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygon
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QApplication, QDial, QDialog, QFileDialog, QHBoxLayout, QInputDialog,
    QLabel, QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QSplitter, QStatusBar, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
import datetime

_engine = None
def engine():
    global _engine
    if _engine is None:
        import dj_segmenter as _e
        _engine = _e
    return _engine


def fmt_time(t):
    m, s = divmod(max(0.0, t), 60)
    return f"{int(m)}:{s:05.2f}"


# --------------------------------------------------------------------------- #
# Workers
# --------------------------------------------------------------------------- #

class AnalyzeWorker(QThread):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, path, analyzer_bin, n_tracks):
        super().__init__()
        self.path, self.analyzer_bin, self.n_tracks = path, analyzer_bin, n_tracks

    @staticmethod
    def _find_ffmpeg():
        ff = shutil.which("ffmpeg")
        if ff:
            return ff
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None

    def _robust_load(self, e):
        """soundfile-native -> librosa direct; otherwise ffmpeg to temp wav
        (fast path for AAC/MP4 files renamed .mp3, common in YouTube rips)."""
        native = True
        try:
            import soundfile as _sf
            _sf.info(self.path)
        except Exception:
            native = False
        if native:
            return e.load_audio(self.path)
        self.progress.emit("Container isn't what the extension claims — "
                           "decoding via ffmpeg…")
        ff = self._find_ffmpeg()
        if not ff:
            try:
                return e.load_audio(self.path)
            except Exception as first_err:
                raise RuntimeError(
                    f"Could not decode:\n{self.path}\n\n"
                    f"({type(first_err).__name__}: {first_err})\n\n"
                    f"Fix: pip install imageio-ffmpeg in the venv, retry."
                ) from first_err
        import subprocess, tempfile
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        try:
            proc = subprocess.run(
                [ff, "-y", "-v", "error", "-i", self.path,
                 "-ar", "44100", "-ac", "2", tmp.name],
                capture_output=True, text=True, timeout=1800)
            if proc.returncode != 0:
                raise RuntimeError(f"ffmpeg could not decode:\n{self.path}\n\n"
                                   f"{proc.stderr.strip()[:400]}")
            return e.load_audio(tmp.name)
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass

    @staticmethod
    def band_envelopes(mono, sr, cols=2000):
        """Per-band peak envelopes via STFT bin sums.
        bass < 150 Hz, mids 150–2000 Hz, highs > 2000 Hz."""
        import librosa as _lr
        n_fft, hop = 2048, max(512, len(mono) // (cols * 2))
        S = np.abs(_lr.stft(mono, n_fft=n_fft, hop_length=hop))
        freqs = _lr.fft_frequencies(sr=sr, n_fft=n_fft)
        bands = []
        for lo, hi in ((20, 150), (150, 2000), (2000, sr / 2)):
            idx = (freqs >= lo) & (freqs < hi)
            env = S[idx].sum(axis=0)
            bands.append(env)
        out = []
        for env in bands:
            if len(env) > cols:                     # downsample to cols
                k = len(env) // cols
                env = env[: k * cols].reshape(cols, k).max(axis=1)
            env = env / (env.max() or 1.0)
            out.append(env.astype(np.float32))
        return out  # [bass, mid, high]

    def run(self):
        try:
            e = engine()
            self.progress.emit("Loading audio…")
            stereo, mono, sr = self._robust_load(e)
            duration = len(mono) / sr

            self.progress.emit("Preparing analysis copy…")
            import librosa as _lr
            mono_lo = _lr.resample(mono, orig_sr=sr, target_sr=22050)
            sr_lo = 22050

            self.progress.emit("Tracking beats… (a long mix takes a few minutes)")
            analyzer = self.analyzer_bin or e.find_default_analyzer()
            mixxx, info = None, {}
            if analyzer:
                self.progress.emit(f"Beatgrid via {analyzer} …")
                try:
                    mixxx = e.run_mixxx_analyzer(self.path, analyzer,
                                                 mono=mono_lo, sr=sr_lo)
                except Exception as aex:
                    self.progress.emit(
                        f"Analyzer failed ({type(aex).__name__}) — using librosa")
                    mixxx = None
            if mixxx:
                tempo, downbeats = mixxx[0], mixxx[1]
                info = mixxx[2] if len(mixxx) > 2 else {}
                grid_src = f"mixxx-analyzer ({os.path.basename(analyzer)})"
            else:
                tempo, _b, downbeats = e.estimate_downbeats(mono_lo, sr_lo)
                grid_src = "librosa"

            self.progress.emit("Detecting boundaries… (first draft)")
            n = self.n_tracks or max(2, int(round(duration / 300)))
            raw = e.detect_boundaries(mono_lo, sr_lo, n)
            snapped = e.snap_to_downbeats(raw, downbeats)
            merged = e.merge_close(snapped, 90.0)

            self.progress.emit("Painting waveform bands…")
            bands = self.band_envelopes(mono_lo, sr_lo)

            self.done.emit(dict(
                stereo=stereo, sr=sr, duration=duration, tempo=tempo,
                downbeats=np.asarray(downbeats, dtype=np.float64),
                boundaries=list(merged), bands=bands, grid_src=grid_src,
                info=info, path=self.path,
            ))
        except Exception as ex:
            self.failed.emit(f"{type(ex).__name__}: {ex}")


class ExportWorker(QThread):
    done = Signal(int, str)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, data, boundaries, out_dir, fades, pattern, mixname):
        super().__init__()
        self.data, self.boundaries = data, boundaries
        self.out_dir, self.fades = out_dir, fades
        self.pattern, self.mixname = pattern, mixname

    def run(self):
        try:
            import soundfile as sf
            e = engine()
            d = self.data
            segs = e.build_segments(d["duration"], sorted(self.boundaries))
            os.makedirs(self.out_dir, exist_ok=True)
            f = self.fades
            bad = '<>:"/\\|?*'
            for i, (a, b) in enumerate(segs, 1):
                self.progress.emit(f"Exporting segment {i}/{len(segs)}…")
                audio = e.make_segment_audio(
                    d["stereo"], d["sr"], a, b, d["downbeats"], d["tempo"],
                    f["fade_in_bars"], f["loop_bars"], f["loop_reps"],
                    f["fade_out_bars"], 4)
                name = self.pattern.replace("{mix}", self.mixname)\
                                   .replace("{n}", f"{i:02d}")
                name = "".join("_" if c in bad else c for c in name).strip()
                sf.write(os.path.join(self.out_dir, name + ".wav"),
                         audio, d["sr"])
            self.done.emit(len(segs), self.out_dir)
        except Exception as ex:
            self.failed.emit(f"{type(ex).__name__}: {ex}")


class SetAnalyzeWorker(QThread):
    """Order a folder of tracks into a harmonically compatible set.
    Greedy chain on Camelot compatibility + tempo proximity. A draft order,
    not a finished DJ brain — tracks the analyzer can't read are excluded.
    ANALYSIS ONLY — does not copy anything; the result goes to a review
    dialog where tracks can be added/removed before any file is touched."""
    done = Signal(list, list, list)   # chain, pool, skipped
    failed = Signal(str)
    progress = Signal(str)

    AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".aiff"}

    def __init__(self, folder, n_tracks, analyzer_bin):
        super().__init__()
        self.folder, self.n_tracks = folder, n_tracks
        self.analyzer_bin = analyzer_bin

    @staticmethod
    def parse_camelot(cam):
        import re
        m = re.match(r"^\s*(\d{1,2})\s*([ABab])\s*$", str(cam or ""))
        if not m:
            return None
        return int(m.group(1)), m.group(2).upper()

    @classmethod
    def key_score(cls, a, b):
        ca, cb = cls.parse_camelot(a), cls.parse_camelot(b)
        if not ca or not cb:
            return 0.0
        (na, la), (nb, lb) = ca, cb
        if na == nb and la == lb:
            return 3.0                       # same key
        if na == nb:
            return 2.0                       # relative major/minor
        dist = min(abs(na - nb), 12 - abs(na - nb))
        if dist == 1 and la == lb:
            return 2.0                       # neighbor on the wheel
        return 0.0

    @staticmethod
    def bpm_score(a, b):
        if not a or not b:
            return 0.0
        ratio = abs(a - b) / max(a, b)
        return max(0.0, 1.5 * (1 - ratio / 0.08))   # 0 beyond ~8% apart

    def run(self):
        try:
            e = engine()
            files = sorted(
                os.path.join(self.folder, f) for f in os.listdir(self.folder)
                if os.path.splitext(f)[1].lower() in self.AUDIO_EXTS)
            if len(files) < 2:
                raise RuntimeError("Fewer than 2 audio files in that folder.")
            tracks, skipped = [], []
            for i, p in enumerate(files, 1):
                self.progress.emit(
                    f"Analyzing {i}/{len(files)}: {os.path.basename(p)}")
                try:
                    r = e.run_mixxx_analyzer(p, self.analyzer_bin)
                except Exception:
                    r = None
                if r:
                    info = r[2] if len(r) > 2 else {}
                    tracks.append(dict(path=p, bpm=r[0],
                                       camelot=info.get("camelot", "")))
                else:
                    skipped.append(os.path.basename(p))
            if len(tracks) < 2:
                raise RuntimeError(
                    "Analyzer could not read enough tracks "
                    f"({len(skipped)} skipped).")

            n = min(self.n_tracks, len(tracks))
            # start near the median tempo, then greedy best-next
            bpms = sorted(t["bpm"] for t in tracks)
            median = bpms[len(bpms) // 2]
            current = min(tracks, key=lambda t: abs(t["bpm"] - median))
            chain, pool = [current], [t for t in tracks if t is not current]
            while len(chain) < n and pool:
                nxt = max(pool, key=lambda t:
                          self.key_score(chain[-1]["camelot"], t["camelot"])
                          + self.bpm_score(chain[-1]["bpm"], t["bpm"]))
                chain.append(nxt)
                pool.remove(nxt)

            self.done.emit(chain, pool, skipped)
        except Exception as ex:
            self.failed.emit(f"{type(ex).__name__}: {ex}")


def copy_set(chain, out_dir):
    """Writes the set to disk: numbered copies + setlist.txt. Called only
    after the user confirms in the review dialog (or immediately, for the
    fully-automatic path)."""
    os.makedirs(out_dir, exist_ok=True)
    listing = []
    for i, t in enumerate(chain, 1):
        dst = os.path.join(out_dir, f"{i:02d} - {os.path.basename(t['path'])}")
        shutil.copy2(t["path"], dst)
        listing.append(f"{i:02d}  {t['camelot'] or '??':>4s}  "
                       f"{t['bpm']:6.1f}  {os.path.basename(t['path'])}")
    with open(os.path.join(out_dir, "setlist.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(listing))


class OrganizeWorker(QThread):
    """Item 2: analyze a whole music folder using the validated
    music_organizer.py engine (scan -> analyze -> sort -> CSV/JSON report).
    Report-only; never renames or moves anything from here."""
    done = Signal(list)
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, folder, out_dir, sort_mode, analyzer_bin):
        super().__init__()
        self.folder, self.out_dir = folder, out_dir
        self.sort_mode, self.analyzer_bin = sort_mode, analyzer_bin

    def run(self):
        try:
            import music_organizer as mo
        except ImportError:
            self.failed.emit(
                "music_organizer.py not found next to this app — copy it "
                "into the same folder as djsplit_gui.py.")
            return
        try:
            analyzer = self.analyzer_bin or mo.find_default_analyzer()
            files = mo.scan_files([self.folder])
            if not files:
                raise RuntimeError("No audio files found in that folder.")
            os.makedirs(self.out_dir, exist_ok=True)
            self.progress.emit(f"Found {len(files)} files — analyzing "
                               f"(cached results are instant on re-runs)…")
            cache = os.path.join(self.out_dir, ".music_organizer_cache.json")
            records = mo.analyze_all(files, analyzer, cache)
            for r in records:
                r.setdefault("bpm_raw", r.get("bpm"))
                r.setdefault("fold_note", "")
                try:
                    r["mtime"] = datetime.datetime.fromtimestamp(
                        os.path.getmtime(r["path"]))
                except OSError:
                    r["mtime"] = None
                r["length"] = mo.get_duration(r["path"])
            # No auto-write here (item 2): results go back to the GUI for
            # an in-app sortable view; saving to disk is the user's choice.
            self.done.emit(records)
        except Exception as ex:
            self.failed.emit(f"{type(ex).__name__}: {ex}")


class NumericTableItem(QTableWidgetItem):
    """Sorts numerically even though the displayed text is formatted
    (e.g. '124.0' or '3:45') -- stores the real number for comparison."""
    def __init__(self, display_text, sort_value):
        super().__init__(display_text)
        self.sort_value = sort_value

    def __lt__(self, other):
        try:
            return self.sort_value < other.sort_value
        except (AttributeError, TypeError):
            return super().__lt__(other)


class LibraryTableDialog(QDialog):
    """Item 2: folder-analysis results shown IN the app, sortable by any
    column (click a header), with an explicit Save button -- writing to
    disk is optional, not automatic. Useful alongside Rekordbox etc. while
    building a set by hand."""
    COLS = ["File", "Date Modified", "Length", "BPM", "Key", "Genre", "Artist"]

    def __init__(self, records, parent=None):
        super().__init__(parent)
        self.records = records
        self.setWindowTitle("Folder analysis")
        self.resize(920, 520)
        v = QVBoxLayout(self)

        self.table = QTableWidget(len(records), len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setSortingEnabled(False)   # fill first, enable after
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        for row, r in enumerate(records):
            name = os.path.basename(r["path"])
            mtime = r.get("mtime")
            date_s = mtime.strftime("%Y-%m-%d") if mtime else ""
            length_s = fmt_time(r["length"]) if r.get("length") else ""
            bpm_s = f"{r['bpm']:.1f}" if r.get("bpm") else ""

            self.table.setItem(row, 0, QTableWidgetItem(name))
            self.table.setItem(row, 1, NumericTableItem(
                date_s, mtime.timestamp() if mtime else 0))
            self.table.setItem(row, 2, NumericTableItem(
                length_s, r.get("length") or 0))
            self.table.setItem(row, 3, NumericTableItem(
                bpm_s, r.get("bpm") or 0))
            self.table.setItem(row, 4, QTableWidgetItem(r.get("camelot") or r.get("key") or ""))
            self.table.setItem(row, 5, QTableWidgetItem(r.get("genre") or ""))
            self.table.setItem(row, 6, QTableWidgetItem(r.get("artist") or ""))

        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        v.addWidget(QLabel(f"{len(records)} tracks — click a column header to sort"))
        v.addWidget(self.table)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        save_btn = QPushButton("Save report…")
        save_btn.clicked.connect(self.save_report)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(close_btn)
        v.addLayout(btn_row)

    def save_report(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save report", "library_report.csv", "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["path"] + self.COLS[1:])
            for r in self.records:
                mtime = r.get("mtime")
                w.writerow([
                    r["path"],
                    mtime.strftime("%Y-%m-%d") if mtime else "",
                    fmt_time(r["length"]) if r.get("length") else "",
                    f"{r['bpm']:.1f}" if r.get("bpm") else "",
                    r.get("camelot") or r.get("key") or "",
                    r.get("genre") or "",
                    r.get("artist") or "",
                ])
        QMessageBox.information(self, "Saved", f"Report saved to {path}")


class SetReviewDialog(QDialog):
    """Review the draft set before anything is copied: remove tracks,
    add others back from the pool, reorder. Confirm triggers the actual
    file copy via copy_set()."""

    def __init__(self, chain, pool, skipped, parent=None):
        super().__init__(parent)
        self.chain = list(chain)
        self.pool = list(pool)
        self.setWindowTitle("Review set before export")
        self.resize(760, 460)
        self.confirmed = False

        v = QVBoxLayout(self)
        if skipped:
            v.addWidget(QLabel(f"{len(skipped)} file(s) skipped "
                               f"(analyzer couldn't read them)."))

        lists = QHBoxLayout()

        left = QVBoxLayout()
        left.addWidget(QLabel("IN THE SET (drag order doesn't matter here — "
                              "use the arrows)"))
        self.chain_list = QListWidget()
        left.addWidget(self.chain_list)
        row = QHBoxLayout()
        self.btn_up = QPushButton("▲ Move up")
        self.btn_down = QPushButton("▼ Move down")
        self.btn_remove = QPushButton("Remove →")
        row.addWidget(self.btn_up); row.addWidget(self.btn_down)
        row.addWidget(self.btn_remove)
        left.addLayout(row)

        right = QVBoxLayout()
        right.addWidget(QLabel("AVAILABLE (not in the set)"))
        self.pool_list = QListWidget()
        right.addWidget(self.pool_list)
        self.btn_add = QPushButton("← Add to set")
        right.addWidget(self.btn_add)

        lists.addLayout(left, 2)
        lists.addLayout(right, 1)
        v.addLayout(lists)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_confirm = QPushButton("Confirm & Export")
        self.btn_cancel = QPushButton("Cancel")
        btns.addWidget(self.btn_confirm)
        btns.addWidget(self.btn_cancel)
        v.addLayout(btns)

        self.btn_up.clicked.connect(self._move_up)
        self.btn_down.clicked.connect(self._move_down)
        self.btn_remove.clicked.connect(self._remove)
        self.btn_add.clicked.connect(self._add)
        self.btn_confirm.clicked.connect(self._confirm)
        self.btn_cancel.clicked.connect(self.reject)

        self._refresh()

    @staticmethod
    def _label(t):
        return f"{t['camelot'] or '??':>4s}  {t['bpm']:6.1f}  {os.path.basename(t['path'])}"

    def _refresh(self):
        self.chain_list.clear()
        for t in self.chain:
            self.chain_list.addItem(self._label(t))
        self.pool_list.clear()
        for t in self.pool:
            self.pool_list.addItem(self._label(t))

    def _move_up(self):
        i = self.chain_list.currentRow()
        if i > 0:
            self.chain[i - 1], self.chain[i] = self.chain[i], self.chain[i - 1]
            self._refresh()
            self.chain_list.setCurrentRow(i - 1)

    def _move_down(self):
        i = self.chain_list.currentRow()
        if 0 <= i < len(self.chain) - 1:
            self.chain[i + 1], self.chain[i] = self.chain[i], self.chain[i + 1]
            self._refresh()
            self.chain_list.setCurrentRow(i + 1)

    def _remove(self):
        i = self.chain_list.currentRow()
        if 0 <= i < len(self.chain):
            self.pool.append(self.chain.pop(i))
            self._refresh()

    def _add(self):
        i = self.pool_list.currentRow()
        if 0 <= i < len(self.pool):
            self.chain.append(self.pool.pop(i))
            self._refresh()

    def _confirm(self):
        if not self.chain:
            QMessageBox.information(self, "Empty set", "Add at least one track.")
            return
        self.confirmed = True
        self.accept()







HELP_LINES = (
    "Drag a marker line -- moves it (snaps to nearest downbeat)",
    "Double-click empty waveform -- adds a new boundary there",
    "Right-click a marker line -- deletes that boundary",
    "Click empty waveform -- seeks playback to that point",
    "Click a segment in the list -- selects it (does not play)",
    "Double-click a segment in the list -- zooms the waveform to it",
)


# --------------------------------------------------------------------------- #
# Waveform
# --------------------------------------------------------------------------- #


class Waveform(QWidget):
    boundariesChanged = Signal()
    seekRequested = Signal(float)
    GRAB_PX = 6

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(180)
        self.setMouseTracking(True)
        self.bands = None                 # [bass, mid, high] envelopes
        self.placeholder = "Open a mix, then press ANALYZE"
        self.duration = 0.0
        self.downbeats = np.zeros(0)
        self.boundaries = []
        self.playhead = 0.0
        self.view = (0.0, 1.0)            # visible fraction of the mix (zoom)
        self._drag_idx = None
        self._press_x = None
        self._moved = False

    # view / coordinates -----------------------------------------------------
    def view_span(self):
        a, b = self.view
        return a * self.duration, b * self.duration

    def zoom_to(self, t0, t1):
        if self.duration <= 0:
            return
        pad = (t1 - t0) * 0.05
        a = max(0.0, (t0 - pad) / self.duration)
        b = min(1.0, (t1 + pad) / self.duration)
        self.view = (a, b)
        self.update()

    def zoom_full(self):
        self.view = (0.0, 1.0)
        self.update()

    def t2x(self, t):
        va, vb = self.view_span()
        span = max(1e-9, vb - va)
        return (t - va) / span * self.width()

    def x2t(self, x):
        va, vb = self.view_span()
        span = vb - va
        return va + x / max(1, self.width()) * span

    def _marker_at(self, x):
        for i, b in enumerate(self.boundaries):
            if abs(self.t2x(b) - x) <= self.GRAB_PX:
                return i
        return None

    def snap(self, t):
        if len(self.downbeats):
            return float(self.downbeats[np.argmin(np.abs(self.downbeats - t))])
        return t

    # painting ---------------------------------------------------------------
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(8, 8, 12))
        w, h = self.width(), self.height()
        if not self.bands:
            f = p.font()
            f.setFamily("Copperplate Gothic Bold")
            f.setPointSize(11)
            p.setFont(f)
            p.setPen(QPen(QColor(150, 150, 160)))
            p.drawText(self.rect(), Qt.AlignCenter, self.placeholder)
            return
        mid_y = h / 2
        n = len(self.bands[0])
        va, vb = self.view
        colors = (QColor(255, 45, 45, 235),    # bass  red
                  QColor(60, 120, 255, 190),   # mids  blue
                  QColor(255, 210, 40, 160))   # highs yellow
        for env, col in zip(self.bands, colors):
            p.setPen(QPen(col, 1))
            for x in range(w):
                frac = va + (x / max(1, w)) * (vb - va)
                v = env[min(n - 1, int(frac * n))]
                p.drawLine(x, int(mid_y - v * mid_y * 0.95),
                           x, int(mid_y + v * mid_y * 0.95))
        # numbered boundary markers (item 7)
        for i, b in enumerate(sorted(self.boundaries), 1):
            x = int(self.t2x(b))
            if x < -20 or x > w + 20:
                continue
            p.setPen(QPen(QColor(255, 45, 149), 2))
            p.drawLine(x, 0, x, h)
            p.setPen(QPen(QColor(255, 45, 149)))
            p.drawText(x + 4, 14, str(i))
        # playhead
        x = int(self.t2x(self.playhead))
        p.setPen(QPen(QColor(255, 196, 0), 2))
        p.drawLine(x, 0, x, h)
        p.setBrush(QColor(255, 196, 0))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygon([QPoint(x - 7, 0), QPoint(x + 7, 0),
                                QPoint(x, 12)]))

    # interaction ------------------------------------------------------------
    def mousePressEvent(self, ev):
        x = ev.position().x()
        if ev.button() == Qt.RightButton:
            idx = self._marker_at(x)
            if idx is not None:
                del self.boundaries[idx]
                self.boundariesChanged.emit()
                self.update()
            return
        self._press_x = x
        self._moved = False
        idx = self._marker_at(x)
        if idx is not None:
            self._drag_idx = idx      # CANDIDATE only; confirmed in move
        else:
            self._drag_idx = None
            self.seekRequested.emit(self.x2t(x))

    MOVE_THRESHOLD_PX = 4

    def mouseMoveEvent(self, ev):
        if self._drag_idx is not None:
            x = ev.position().x()
            if self._press_x is not None and abs(x - self._press_x) >= self.MOVE_THRESHOLD_PX:
                self._moved = True
            if self._moved:
                t = min(max(0.0, self.x2t(x)), self.duration)
                self.boundaries[self._drag_idx] = t
                self.update()
        else:
            self.setCursor(Qt.SizeHorCursor
                           if self._marker_at(ev.position().x()) is not None
                           else Qt.ArrowCursor)

    def mouseReleaseEvent(self, ev):
        if self._drag_idx is not None:
            if self._moved:
                self.boundaries[self._drag_idx] = self.snap(
                    self.boundaries[self._drag_idx])
                self.boundaries.sort()
                self.boundariesChanged.emit()
                self.update()
            else:
                # plain click that landed on a marker: seek, don't drag
                self.seekRequested.emit(self.x2t(ev.position().x()))
        self._drag_idx = None
        self._press_x = None
        self._moved = False

    def mouseDoubleClickEvent(self, ev):
        t = self.snap(self.x2t(ev.position().x()))
        if all(abs(t - b) > 1.0 for b in self.boundaries):
            self.boundaries.append(t)
            self.boundaries.sort()
            self.boundariesChanged.emit()
            self.update()

    def set_playhead(self, t):
        self.playhead = t
        self.update()


# --------------------------------------------------------------------------- #
# Small DJ-styled widgets
# --------------------------------------------------------------------------- #

def dj_button(text, diameter=64, accent="#00e5ff"):
    b = QPushButton(text)
    b.setFixedSize(diameter, diameter)
    b.setStyleSheet(f"""
        QPushButton {{
            color: {accent}; font-weight: 700; font-size: 11px;
            background: qradialgradient(cx:0.5, cy:0.4, radius:0.9,
                stop:0 #2a2a32, stop:0.8 #17171d, stop:1 #0c0c10);
            border: 2px solid #6d5324;
            border-radius: {diameter // 2}px;
        }}
        QPushButton:hover {{ border-color: {accent}; }}
        QPushButton:pressed {{ background: #101016; border-color: #ff2d95; }}
        QPushButton:disabled {{ color: #55565e; border-color: #33342c; }}
    """)
    return b


def knob(label, lo, hi, val):
    """Rotary control with its caption ABOVE and live value BELOW (item 11)."""
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(4, 0, 4, 0)
    v.setSpacing(2)
    cap = QLabel(label)
    cap.setAlignment(Qt.AlignHCenter)
    d = QDial()
    d.setRange(lo, hi)
    d.setValue(val)
    d.setNotchesVisible(True)
    d.setFixedSize(58, 58)
    num = QLabel(str(val))
    num.setAlignment(Qt.AlignHCenter)
    num.setObjectName("knobValue")
    d.valueChanged.connect(lambda x: num.setText(str(x)))
    v.addWidget(cap)
    v.addWidget(d, alignment=Qt.AlignHCenter)
    v.addWidget(num)
    return box, d


# --------------------------------------------------------------------------- #
# Main window
# --------------------------------------------------------------------------- #

class DecoFrame(QWidget):
    """
    Original steampunk-radio-inspired chrome: aged wood + brass corner
    filigree, rivets along the border, and a warm vignette glow -- drawn
    entirely in code (not a reproduction of any reference image).
    Sits BEHIND the real controls as the window's background panel.
    """
    def paintEvent(self, _ev):
        from PySide6.QtGui import QRadialGradient, QLinearGradient, QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()

        # aged wood backdrop
        wood = QLinearGradient(0, 0, w, h)
        wood.setColorAt(0.0, QColor(26, 20, 16))
        wood.setColorAt(0.5, QColor(20, 15, 13))
        wood.setColorAt(1.0, QColor(14, 11, 10))
        p.fillRect(self.rect(), wood)

        # warm vignette glow, upper area (echoes a glowing filament)
        glow = QRadialGradient(w * 0.5, h * 0.06, w * 0.5)
        glow.setColorAt(0.0, QColor(255, 196, 90, 46))
        glow.setColorAt(1.0, QColor(255, 196, 90, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawRect(self.rect())

        # brass border frame
        margin = 10
        brass = QLinearGradient(0, 0, w, 0)
        brass.setColorAt(0.0, QColor(120, 88, 40))
        brass.setColorAt(0.5, QColor(184, 145, 78))
        brass.setColorAt(1.0, QColor(120, 88, 40))
        pen = QPen(brass, 4)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(margin, margin, w - 2 * margin, h - 2 * margin, 10, 10)

        # rivets along the border
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(200, 165, 100))
        step = 46
        for x in range(margin + 14, w - margin, step):
            p.drawEllipse(x, margin + 2, 5, 5)
            p.drawEllipse(x, h - margin - 7, 5, 5)
        for y in range(margin + 14, h - margin, step):
            p.drawEllipse(margin + 2, y, 5, 5)
            p.drawEllipse(w - margin - 7, y, 5, 5)

        # 007-APPS wordmark badge, top-left -- original code-drawn mark;
        # swap for a real logo file later by loading a QPixmap here instead.
        bx, by, bw, bh = margin + 16, margin + 6, 74, 20
        badge = QLinearGradient(bx, by, bx + bw, by + bh)
        badge.setColorAt(0.0, QColor(120, 88, 40))
        badge.setColorAt(1.0, QColor(60, 44, 20))
        p.setPen(QPen(QColor(184, 145, 78), 1.2))
        p.setBrush(badge)
        p.drawRoundedRect(bx, by, bw, bh, 4, 4)
        p.setPen(QColor(255, 223, 155))
        f = p.font()
        f.setPointSize(9)
        f.setBold(True)
        p.setFont(f)
        p.drawText(bx, by, bw, bh, Qt.AlignCenter, "007-APPS")

        # corner filigree (simple scrollwork swirls, each corner)
        def swirl(cx, cy, flip_x, flip_y):
            path = QPainterPath()
            sx = -1 if flip_x else 1
            sy = -1 if flip_y else 1
            path.moveTo(cx, cy)
            path.cubicTo(cx + sx * 26, cy, cx + sx * 30, cy + sy * 18,
                        cx + sx * 10, cy + sy * 22)
            path.cubicTo(cx - sx * 6, cy + sy * 26, cx + sx * 14, cy + sy * 34,
                        cx + sx * 30, cy + sy * 30)
            p.setPen(QPen(QColor(184, 145, 78), 2.4))
            p.drawPath(path)
        swirl(margin + 6, margin + 6, False, False)
        swirl(w - margin - 6, margin + 6, True, False)
        swirl(margin + 6, h - margin - 6, False, True)
        swirl(w - margin - 6, h - margin - 6, True, True)


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GOAT Gearsmith")
        self.resize(1180, 660)
        self.data = None
        self.path = None
        self.worker = None

        try:
            self.player = QMediaPlayer()
            self.audio_out = QAudioOutput()
            self.player.setAudioOutput(self.audio_out)
            self.player.positionChanged.connect(self._on_position)
        except Exception:
            self.player = None

        # ---- nameplate strip: mix name + key/bpm/length, top of window
        # (item 1: moved up per the marked position) ----
        self.lbl_nameplate = QLabel("NO MIX LOADED")
        self.lbl_nameplate.setObjectName("nameplate")
        self.lbl_nameplate.setAlignment(Qt.AlignCenter)

        # ---- help box, docked NEXT TO the HELP button (not a banner) ----
        self.help_lbl = QLabel("\n".join(HELP_LINES))
        self.help_lbl.setObjectName("helpStrip")
        self.help_lbl.setWordWrap(True)
        self.help_lbl.setFixedWidth(260)
        self.help_lbl.setVisible(False)   # closed by default; HELP toggles it

        # ---- top action row: round DJ buttons, centered (items 2, 11) ----
        actions = QWidget()
        al = QHBoxLayout(actions)
        al.setContentsMargins(10, 12, 10, 4)
        al.addStretch(1)
        self.btns = {}
        for name, accent in (("OPEN\nMIX", "#00e5ff"), ("ANALYZE", "#00e5ff"),
                             ("ANALYZE\nFOLDER", "#39ff6a"),
                             ("BUILD\nSET", "#b0813f"), ("EXPORT", "#ff2d95"),
                             ("SAVE\nGRID", "#b0813f"), ("LOAD\nGRID", "#b0813f"),
                             ("HELP", "#8f9aa5")):
            b = dj_button(name, 64, accent)
            self.btns[name] = b
            al.addWidget(b)
            al.addSpacing(10)
        al.addWidget(self.help_lbl)
        al.addStretch(1)
        self.btns["OPEN\nMIX"].clicked.connect(self.open_mix)
        self.btns["ANALYZE"].clicked.connect(self.analyze)
        self.btns["ANALYZE\nFOLDER"].clicked.connect(self.analyze_folder)
        self.btns["BUILD\nSET"].clicked.connect(self.build_set)
        self.btns["EXPORT"].clicked.connect(self.export_all)
        self.btns["SAVE\nGRID"].clicked.connect(self.save_boundaries)
        self.btns["LOAD\nGRID"].clicked.connect(self.load_boundaries)
        self.btns["HELP"].clicked.connect(self.toggle_help)  # toggles help_lbl

        # ---- knobs row (item 11) ----
        knobs = QWidget()
        kl = QHBoxLayout(knobs)
        kl.setContentsMargins(10, 0, 10, 0)
        kl.addStretch(1)
        w1, self.kn_fade_in = knob("FADE IN (bars)", 0, 16, 0)
        w2, self.kn_loop = knob("LOOP (bars)", 0, 16, 4)
        w3, self.kn_reps = knob("LOOP REPS", 0, 8, 2)
        w4, self.kn_fade_out = knob("FADE OUT (bars)", 0, 16, 2)
        for w in (w1, w2, w3, w4):
            kl.addWidget(w)
            kl.addSpacing(16)
        kl.addStretch(1)

        # ---- transport row above the waveform (item 2) ----
        transport = QWidget()
        tl = QHBoxLayout(transport)
        tl.setContentsMargins(10, 0, 10, 2)
        self.btn_play = dj_button("PLAY", 56, "#39ff6a")
        self.btn_stop = dj_button("STOP", 56, "#ff4545")
        self.btn_zoom = dj_button("ZOOM\nSEG", 56, "#ffc400")
        self.btn_full = dj_button("FULL\nVIEW", 56, "#00e5ff")
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_stop.clicked.connect(self.stop_play)
        self.btn_zoom.clicked.connect(self.zoom_to_selected)
        self.btn_full.clicked.connect(self.reset_zoom)
        tl.addStretch(1)
        tl.addWidget(self.btn_play)
        tl.addSpacing(8)
        tl.addWidget(self.btn_stop)
        tl.addSpacing(24)
        tl.addWidget(self.btn_zoom)
        tl.addSpacing(8)
        tl.addWidget(self.btn_full)
        tl.addStretch(1)

        # ---- waveform + info strip below it (item 5) ----
        self.wave = Waveform()
        self.wave.boundariesChanged.connect(self.refresh_segments)
        self.wave.seekRequested.connect(self.on_wave_seek)

        self.seg_list = QListWidget()
        self.seg_list.itemClicked.connect(self.jump_to_segment)
        self.seg_list.itemDoubleClicked.connect(self.zoom_to_segment)

        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(2)
        for wdg in (self.lbl_nameplate, actions, knobs, transport, self.wave):
            tv.addWidget(wdg)

        split = QSplitter(Qt.Vertical)
        split.addWidget(top)
        split.addWidget(self.seg_list)
        split.setStretchFactor(0, 4)
        split.setStretchFactor(1, 1)

        footer = QLabel("007-APPS  •  Designed by Eugene J. Von Brandis — CEO")
        footer.setObjectName("footer")
        footer.setAlignment(Qt.AlignCenter)

        deco = DecoFrame()
        deco_layout = QVBoxLayout(deco)
        deco_layout.setContentsMargins(16, 16, 16, 16)   # clears the brass frame
        deco_layout.setSpacing(4)
        deco_layout.addWidget(split)
        deco_layout.addWidget(footer)
        self.setCentralWidget(deco)

        sbar = QStatusBar()
        self.setStatusBar(sbar)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setMaximumWidth(160)
        self.busy.hide()
        self.time_lbl = QLabel("0:00.00")
        self.time_lbl.setObjectName("timeReadout")
        sbar.addPermanentWidget(self.time_lbl)
        sbar.addPermanentWidget(self.busy)

        self.analyzer_bin = self._auto_find_analyzer()
        self.status(f"Found analyzer: {self.analyzer_bin} — open a mix to begin."
                    if self.analyzer_bin else
                    "mixxx-analyzer not found (librosa fallback). Open a mix to begin.")

    # helpers ----------------------------------------------------------------
    def _auto_find_analyzer(self):
        """Search for mixxx-analyzer. Two very different environments:
        - dev run (python djsplit_gui.py): search relative to this .py file.
        - frozen PyInstaller build: __file__ does NOT reliably point at the
          app's real folder here -- sys._MEIPASS (onedir/onefile's actual
          bundle dir, where --add-data lands) and the exe's own folder are
          the correct roots to search instead."""
        roots = []
        if getattr(sys, "frozen", False):
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                roots.append(meipass)
            roots.append(os.path.dirname(sys.executable))
        else:
            roots.append(os.path.dirname(os.path.abspath(__file__)))

        names = ("mixxx-analyzer.exe", "analysis.exe", "mixxx-analyzer", "analysis")
        for here in roots:
            for root, dirs, files in os.walk(here):
                if root.replace(here, "").count(os.sep) > 2:
                    dirs[:] = []
                    continue
                for n in names:
                    if n in files:
                        return os.path.join(root, n)
        for n in names:
            found = shutil.which(n)
            if found:
                return found
        return None

    def status(self, msg):
        self.statusBar().showMessage(msg)

    def set_busy(self, on):
        self.busy.setVisible(on)
        for b in self.btns.values():
            b.setEnabled(not on)

    def mixname(self):
        return os.path.splitext(os.path.basename(self.path))[0] if self.path else "mix"

    def _on_position(self, ms):
        t = ms / 1000.0
        self.wave.set_playhead(t)
        self.time_lbl.setText(fmt_time(t))

    # actions ----------------------------------------------------------------
    def open_mix(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open mix", "", "Audio (*.mp3 *.wav *.flac *.m4a *.ogg *.aiff)")
        if not path:
            return
        self.path = path
        self.data = None
        self.wave.bands = None
        self.wave.boundaries = []
        self.wave.zoom_full()
        self.seg_list.clear()
        self.lbl_nameplate.setText(os.path.basename(path))
        if self.player:
            self.player.setSource(QUrl.fromLocalFile(path))
        self.wave.placeholder = (f"Loaded: {os.path.basename(path)}\n\n"
                                 f"Press ANALYZE (a long mix takes a few minutes)")
        self.wave.update()
        self.status(f"Loaded {os.path.basename(path)} — press ANALYZE.")

    def toggle_help(self):
        self.help_lbl.setVisible(not self.help_lbl.isVisible())

    def zoom_to_selected(self):
        if not self.data:
            self.status("Analyze first.")
            return
        row = self.seg_list.currentRow()
        if row < 0:
            self.status("Click a segment in the list first, then ZOOM SEG.")
            return
        segs = self._segments()
        if 0 <= row < len(segs):
            self.wave.zoom_to(*segs[row])
            self.status(f"Zoomed to segment {row + 1} "
                        f"({fmt_time(segs[row][0])} to {fmt_time(segs[row][1])}).")

    def reset_zoom(self):
        self.wave.zoom_full()
        self.status("View: full mix.")

    def analyze(self):
        if not self.path:
            QMessageBox.information(self, "DJsplit", "Open a mix first.")
            return
        if self.worker and self.worker.isRunning():
            return
        self.set_busy(True)
        self.wave.placeholder = "Analyzing… watch the status bar"
        self.wave.update()
        self.worker = AnalyzeWorker(self.path, self.analyzer_bin, None)
        self.worker.progress.connect(self.status)
        self.worker.failed.connect(self._analyze_failed)
        self.worker.done.connect(self.on_analyzed)
        self.worker.start()

    def _analyze_failed(self, m):
        self.set_busy(False)
        self.wave.placeholder = "Analysis failed — see error dialog"
        self.wave.update()
        QMessageBox.critical(self, "Analysis failed", m)

    def on_analyzed(self, d):
        self.set_busy(False)
        self.data = d
        self.wave.bands = d["bands"]
        self.wave.duration = d["duration"]
        self.wave.downbeats = d["downbeats"]
        self.wave.boundaries = list(d["boundaries"])
        self.wave.zoom_full()
        self.refresh_segments()
        info = d.get("info") or {}
        key = info.get("camelot") or info.get("key") or "?"
        self.lbl_nameplate.setText(
            f"{os.path.basename(d['path'])}   —   KEY {key}   •   "
            f"{d['tempo']:.1f} BPM   •   LENGTH {fmt_time(d['duration'])}")
        self.status(f"Grid: {d['grid_src']}. Boundaries are a draft — "
                    f"drag to correct, then EXPORT.")

    def refresh_segments(self):
        self.seg_list.clear()
        if not self.data:
            return
        e = engine()
        segs = e.build_segments(self.data["duration"], sorted(self.wave.boundaries))
        for i, (a, b) in enumerate(segs, 1):
            self.seg_list.addItem(
                f"{i:02d}   {fmt_time(a)} → {fmt_time(b)}   ({fmt_time(b - a)})")

    def _segments(self):
        e = engine()
        return e.build_segments(self.data["duration"], sorted(self.wave.boundaries))

    def jump_to_segment(self, item):
        if not self.data:
            return
        i = self.seg_list.row(item)
        segs = self._segments()
        if 0 <= i < len(segs):
            self.seek(segs[i][0])          # select + seek only -- no autoplay

    def zoom_to_segment(self, item):                          # item 8 (zoom)
        self.seg_list.setCurrentItem(item)
        self.zoom_to_selected()

    def seek(self, t):
        self.wave.set_playhead(t)
        self.time_lbl.setText(fmt_time(t))
        if self.player:
            self.player.setPosition(int(t * 1000))

    def on_wave_seek(self, t):
        """Clicking the waveform (item 3): seek AND select the containing
        segment in the list, so ZOOM SEG works without touching the list.
        Never autoplays (item 6)."""
        self.seek(t)
        if self.data:
            for i, (a, b) in enumerate(self._segments()):
                if a <= t < b:
                    self.seg_list.setCurrentRow(i)
                    break

    def toggle_play(self):
        if not self.player:
            self.status("No audio output available on this system.")
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
            self.btn_play.setText("PLAY")
        else:
            self.player.play()
            self.btn_play.setText("PAUSE")

    def stop_play(self):
        if self.player:
            self.player.pause()
            self.player.setPosition(0)
        self.btn_play.setText("PLAY")
        self.wave.set_playhead(0.0)

    def export_all(self):
        if not self.data:
            QMessageBox.information(self, "DJsplit", "Analyze first.")
            return
        pattern, ok = QInputDialog.getText(                    # item 10
            self, "Export name pattern",
            "Filename pattern ({mix} = mix name, {n} = number).\n"
            "Delete {mix} for generic names:",
            text="{mix} - {n}")
        if not ok or not pattern.strip():
            return
        out = QFileDialog.getExistingDirectory(self, "Export segments to…")
        if not out:
            return
        fades = dict(fade_in_bars=self.kn_fade_in.value(),
                     loop_bars=self.kn_loop.value(),
                     loop_reps=self.kn_reps.value(),
                     fade_out_bars=self.kn_fade_out.value())
        self.set_busy(True)
        self.exporter = ExportWorker(self.data, self.wave.boundaries, out,
                                     fades, pattern.strip(), self.mixname())
        self.exporter.progress.connect(self.status)
        self.exporter.failed.connect(self._export_failed)
        self.exporter.done.connect(
            lambda n, o: (self.set_busy(False),
                          self.status(f"Exported {n} segments to {o}")))
        self.exporter.start()

    def _export_failed(self, m):
        self.set_busy(False)
        QMessageBox.critical(self, "Export failed", m)

    def analyze_folder(self):                                   # item 2
        folder = QFileDialog.getExistingDirectory(self, "Pick a music folder to analyze")
        if not folder:
            return
        # working dir for the analysis cache; saving a report is a separate,
        # later choice made inside the results window
        cache_dir = os.path.join(folder, ".djsplit_cache")
        self.set_busy(True)
        self.organizer = OrganizeWorker(folder, cache_dir, None, self.analyzer_bin)
        self.organizer.progress.connect(self.status)
        self.organizer.failed.connect(self._export_failed)
        self.organizer.done.connect(self._show_library_table)
        self.organizer.start()

    def _show_library_table(self, records):
        self.set_busy(False)
        self.status(f"Analyzed {len(records)} tracks.")
        dlg = LibraryTableDialog(records, self)
        dlg.exec()

    def build_set(self):                                       # items 6 + 9
        folder = QFileDialog.getExistingDirectory(self, "Pick a music folder")
        if not folder:
            return
        n, ok = QInputDialog.getInt(self, "Build set",
                                    "How many tracks in the set?", 20, 2, 200)
        if not ok:
            return
        if not self.analyzer_bin:
            QMessageBox.warning(self, "DJsplit",
                "Set building needs mixxx-analyzer for key detection — "
                "place it next to the app or use a folder containing it.")
            return
        mode = QMessageBox.question(
            self, "Review before export?",
            "Review the picked tracks first (add/remove/reorder), "
            "or build the set fully automatically?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        self._set_fully_auto = (mode == QMessageBox.No)
        self.set_busy(True)
        self.set_folder = folder
        self.set_analyzer = SetAnalyzeWorker(folder, n, self.analyzer_bin)
        self.set_analyzer.progress.connect(self.status)
        self.set_analyzer.failed.connect(self._export_failed)
        self.set_analyzer.done.connect(self._on_set_analyzed)
        self.set_analyzer.start()

    def _on_set_analyzed(self, chain, pool, skipped):
        self.set_busy(False)
        if self._set_fully_auto:
            out = QFileDialog.getExistingDirectory(self, "Output folder for the set")
            if not out:
                return
            self.set_busy(True)
            self.status(f"Copying {len(chain)} tracks…")
            try:
                copy_set(chain, out)
                self._set_done(len(chain), out, skipped)
            except Exception as ex:
                self._export_failed(f"{type(ex).__name__}: {ex}")
            return
        dlg = SetReviewDialog(chain, pool, skipped, self)
        if dlg.exec() and dlg.confirmed:
            out = QFileDialog.getExistingDirectory(self, "Output folder for the set")
            if not out:
                return
            self.set_busy(True)
            self.status(f"Copying {len(dlg.chain)} tracks…")
            try:
                copy_set(dlg.chain, out)
                self._set_done(len(dlg.chain), out, skipped)
            except Exception as ex:
                self._export_failed(f"{type(ex).__name__}: {ex}")

    def _set_done(self, n, out, skipped):
        self.set_busy(False)
        msg = f"Set of {n} tracks written to {out} (see setlist.txt)."
        if skipped:
            msg += f"  {len(skipped)} unreadable track(s) skipped."
        self.status(msg)
        QMessageBox.information(self, "Set built", msg)

    def save_boundaries(self):
        if not self.wave.boundaries:
            QMessageBox.information(self, "DJsplit",
                "No boundaries yet — run ANALYZE first (or LOAD BNDS).")
            return
        default = f"{self.mixname()}_boundaries.csv"           # item 4
        path, _ = QFileDialog.getSaveFileName(self, "Save boundaries",
                                              default, "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["# mix", self.path or ""])             # item 12
            w.writerow(["seconds", "mm:ss"])
            for b in sorted(self.wave.boundaries):
                w.writerow([f"{b:.3f}", fmt_time(b)])
        self.status(f"Saved {len(self.wave.boundaries)} boundaries.")

    def load_boundaries(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load boundaries", "",
                                              "CSV (*.csv)")
        if not path:
            return
        vals = []
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.reader(f):
                if row and str(row[0]).startswith("#"):
                    continue
                try:
                    vals.append(float(row[0]))
                except (ValueError, IndexError):
                    continue
        self.wave.boundaries = sorted(vals)
        self.wave.update()
        self.refresh_segments()
        self.status(f"Loaded {len(vals)} boundaries.")


STYLE = """
QMainWindow { background: #0e0b0a; }
QWidget { background: transparent; color: #cfd6dd;
    font-family: 'Segoe UI', sans-serif; }
QSplitter, QSplitter > QWidget { background: transparent; }
QLabel { color: #b0813f; font-weight: 600; letter-spacing: 0.5px;
    font-size: 11px; }
QLabel#helpStrip { color: #9aa5b0; font-weight: 400; font-size: 10px;
    background: #16161c; border: 1px solid #6d5324; border-radius: 5px;
    padding: 6px 10px; }
QLabel#timeReadout { color: #ffc400; font-family: Consolas, monospace;
    font-size: 13px; font-weight: 700; }
QLabel#knobValue { color: #00e5ff; font-family: Consolas, monospace;
    font-weight: 700; }
QLabel#nameplate { color: #ffdf9b; background: transparent;
    font-family: 'Copperplate Gothic Bold', 'Copperplate', 'Cambria', serif;
    font-size: 16px; letter-spacing: 1.5px; padding: 4px 0 8px 0; }
QTableWidget { background: #0c0c10; color: #cfd6dd; gridline-color: #3a2f18;
    font-family: 'Copperplate Gothic Bold', 'Copperplate', 'Cambria', serif;
    font-size: 11px; border: 1px solid #3a2f18; }
QHeaderView::section { background: #1a1710; color: #b0813f;
    font-family: 'Copperplate Gothic Bold', 'Copperplate', 'Cambria', serif;
    font-size: 11px; padding: 4px; border: 1px solid #3a2f18; }
QTableWidget::item:selected { background: #1d1030; color: #ff2d95; }
QDial { background: #17171d; }
QListWidget { background: #0c0c10; color: #cfd6dd;
    font-family: 'Segoe UI', sans-serif; font-size: 13px;
    border: 1px solid #3a2f18; border-top: 2px solid #b0813f; }
QListWidget::item { padding: 4px 8px; }
QListWidget::item:selected { background: #1d1030; color: #ff2d95;
    border-left: 3px solid #ff2d95; }
QListWidget::item:hover { color: #00e5ff; }
QStatusBar { background: #121114; color: #8f9aa5;
    border-top: 1px solid #6d5324; }
QProgressBar { background: #16161c; border: 1px solid #6d5324;
    border-radius: 3px; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 #00e5ff, stop:1 #ff2d95); }
QMessageBox, QInputDialog { background: #16161c; }
QSplitter::handle { background: #6d5324; height: 3px; }
QLabel#footer { color: #7a6644; font-size: 10px; font-weight: 400;
    letter-spacing: 0.5px; padding-top: 2px; }
"""


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    win = Main()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()