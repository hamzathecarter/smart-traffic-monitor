"""Every box of every frame, saved once while the AI runs.

trajectories.csv.gz lets the app recount with new lines, zones and settings in seconds,
without running the AI again (virtual recount). It is also the crash-recovery checkpoint:
it is flushed every few seconds together with checkpoint.json.
"""

import csv
import gzip
import json
import os
import time
from collections import defaultdict

import numpy as np

FILE = "trajectories.csv.gz"
CHECKPOINT = "checkpoint.json"
COLS = ["frame", "t", "id", "type", "conf", "x1", "y1", "x2", "y2"]


class TrajectoryWriter:
    def __init__(self, folder, analyzer, append=False):
        self.path = os.path.join(folder, FILE)
        self.ck = os.path.join(folder, CHECKPOINT)
        self.an = analyzer
        self.rows = []
        self.last_flush = time.time()
        if not append or not os.path.exists(self.path):
            with gzip.open(self.path, "wt", newline="") as f:
                csv.writer(f).writerow(COLS)
        self._meta(done=False, last_frame=analyzer.start_frame)

    def add(self, frame, t, tid, kind, conf, x1, y1, x2, y2):
        self.rows.append((frame, round(t, 3), tid, kind, round(conf, 3), x1, y1, x2, y2))
        if len(self.rows) > 4000 or time.time() - self.last_flush > 5:
            self.flush(frame)

    def flush(self, frame=None):
        if self.rows:
            with gzip.open(self.path, "at", newline="") as f:
                csv.writer(f).writerows(self.rows)
            self.rows = []
        self.last_flush = time.time()
        if frame is not None:
            self._meta(done=False, last_frame=frame)

    def _meta(self, done, last_frame):
        an = self.an
        meta = {"source": str(an.source), "live": an.live, "fps": an.fps, "w": an.w, "h": an.h,
                "frame_count": an.frame_count, "last_frame": int(last_frame), "done": done,
                "stride": max(1, int(an.s.frame_stride)), "line_pos": an.s.line_position,
                "horizontal": an.s.orientation == "Horizontal",
                "calibration": an.s.calibration or {}, "updated": time.time(),
                "max_id": max([0] + list(an.tracks) + list(an.others))}
        tmp = self.ck + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(meta, f)
        os.replace(tmp, self.ck)

    def close(self, last_frame):
        self.flush()
        self._meta(done=True, last_frame=last_frame)


def unfinished(folder):
    """Checkpoint of an analysis that stopped before the end (crash / power cut), or None."""
    try:
        with open(os.path.join(folder, CHECKPOINT), encoding="utf-8") as f:
            ck = json.load(f)
        return None if ck.get("done") or ck.get("live") else ck
    except Exception:
        return None


def load(folder):
    """{track_id: dict of numpy arrays: frame, t, conf, x1..y2, cx, cy + 'type' (majority)}"""
    path = os.path.join(folder, FILE)
    by = defaultdict(list)
    with gzip.open(path, "rt", newline="") as f:
        r = csv.reader(f)
        next(r, None)
        for row in r:
            if len(row) == 9:
                by[int(row[2])].append(row)
    tracks = {}
    for tid, rows in by.items():
        a = np.array([[float(x[0]), float(x[1]), float(x[4]), float(x[5]), float(x[6]),
                       float(x[7]), float(x[8])] for x in rows], np.float64)
        votes = defaultdict(int)
        for x in rows:
            votes[x[3]] += 1
        kind = max(votes, key=votes.get)
        tracks[tid] = {"id": tid, "type": kind, "votes": dict(votes),
                       "frame": a[:, 0], "t": a[:, 1], "conf": a[:, 2],
                       "x1": a[:, 3], "y1": a[:, 4], "x2": a[:, 5], "y2": a[:, 6],
                       "cx": (a[:, 3] + a[:, 5]) / 2, "cy": a[:, 6]}
    return tracks


def meta(folder):
    with open(os.path.join(folder, CHECKPOINT), encoding="utf-8") as f:
        return json.load(f)
