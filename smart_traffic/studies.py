"""Traffic studies computed from saved trajectories (no AI needed): virtual recount,
turning movements, queues and spillback, headways, pedestrian crossings, heatmaps,
confidence scores and manual verification.

Geometry is stored as fractions of the frame (0..1) so it works at any resolution.
Methods (see docs in each function):
  * Turning movement counts: origin/destination zone of each track (standard TMC).
  * Movement type from the angle between the entry and exit heading.
  * Queue: vehicles in an approach zone slower than 5 km/h, sampled every second
    (queue length = distance from the stop line to the last queued vehicle).
  * Spillback: the queue reaches the far end of the approach zone.
  * Headway: time between successive vehicles crossing a line, per direction.
"""

import json
import math
import os
import statistics
from collections import defaultdict

import cv2
import numpy as np

from .config import DEFAULT_PCU, REAL_WIDTH_M

VEHICLES = {"car", "motorcycle", "bus", "truck", "bicycle", "rickshaw", "qingqi"}
ANIMALS = {"cat", "dog", "horse", "sheep", "cow"}
PCU = {**DEFAULT_PCU, "rickshaw": 1.0, "qingqi": 1.0}
STOPPED_KMH = 5.0
GEOMETRY = "study_geometry.json"
VERIFY = "verification.json"


# ------------------------------------------------------------- storage --
def load_geometry(folder):
    try:
        with open(os.path.join(folder, GEOMETRY), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"lines": [], "zones": [], "crossings": [], "settings": {}}


def save_geometry(folder, geo):
    with open(os.path.join(folder, GEOMETRY), "w", encoding="utf-8") as f:
        json.dump(geo, f, indent=1)


def load_verification(folder):
    try:
        with open(os.path.join(folder, VERIFY), encoding="utf-8") as f:
            return {int(k): v for k, v in json.load(f).items()}
    except Exception:
        return {}


def save_verification(folder, ver):
    with open(os.path.join(folder, VERIFY), "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in ver.items()}, f, indent=1)


# ------------------------------------------------------------ geometry --
def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def seg_intersect(p1, p2, q1, q2):
    """True if segment p1-p2 crosses q1-q2; also returns the side change sign."""
    d1, d2 = _cross(q1, q2, p1), _cross(q1, q2, p2)
    d3, d4 = _cross(p1, p2, q1), _cross(p1, p2, q2)
    if (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0):
        return True, (1 if d2 > 0 else -1)
    return False, 0


def in_poly(pt, poly):
    return cv2.pointPolygonTest(np.float32(poly).reshape(-1, 1, 2), (float(pt[0]), float(pt[1])),
                                False) >= 0


class Scene:
    """Trajectories + frame size + optional calibration -> metres and speeds."""

    def __init__(self, tracks, meta, verification=None, min_box_frac=0.012):
        self.meta = meta
        min_box_px = min_box_frac * meta["w"]
        self.w, self.h = meta["w"], meta["h"]
        self.H = None
        cal = meta.get("calibration") or {}
        if cal.get("enabled") and len(cal.get("points") or []) == 4:
            from .calibration import homography
            try:
                self.H, _ = homography(cal, self.w, self.h)
            except Exception:
                self.H = None
        ver = verification or {}
        self.tracks = {}
        for tid, tr in tracks.items():
            v = ver.get(tid)
            if v == "ignore":
                continue
            tr = dict(tr)
            if v and v not in ("ok",):
                tr["type"] = v
            tr["verified"] = v is not None
            keep = (tr["x2"] - tr["x1"]) >= min_box_px      # same small-box filter as live counting
            if tr["type"] in VEHICLES and keep.sum() >= 2 and not keep.all():
                for k2 in ("frame", "t", "conf", "x1", "y1", "x2", "y2", "cx", "cy"):
                    tr[k2] = tr[k2][keep]
            if len(tr["t"]) < 2:
                continue
            tr["pts"] = np.stack([tr["cx"], tr["cy"]], 1)
            tr["speed"] = self._speeds(tr)
            tr["confidence"] = confidence(tr)
            self.tracks[tid] = tr

    def px(self, frac_pt):
        return (frac_pt[0] * self.w, frac_pt[1] * self.h)

    def to_m(self, pts):
        if self.H is None:
            return None
        p = cv2.perspectiveTransform(np.float32(pts).reshape(-1, 1, 2), self.H)
        return p.reshape(-1, 2)

    def _speeds(self, tr):
        """km/h per point, smoothed over ~1 s. Calibrated: real metres; else from box width."""
        t = tr["t"]
        if self.H is not None:
            m = self.to_m(tr["pts"])
        else:
            width_m = REAL_WIDTH_M.get(tr["type"], 1.8)
            mpp = width_m / np.maximum(tr["x2"] - tr["x1"], 1)
            m = tr["pts"] * np.median(mpp)
        sp = np.zeros(len(t))
        for i in range(len(t)):
            j = np.searchsorted(t, t[i] - 0.5)
            k = min(len(t) - 1, np.searchsorted(t, t[i] + 0.5))
            dt = t[k] - t[j]
            if dt > 0.2:
                sp[i] = float(np.hypot(*(m[k] - m[j]))) / dt * 3.6
        return np.clip(sp, 0, 160)

    def vehicles(self, min_s=0.5):
        return [tr for tr in self.tracks.values() if tr["type"] in VEHICLES and
                tr["t"][-1] - tr["t"][0] >= min_s]

    def people(self):
        return [tr for tr in self.tracks.values() if tr["type"] == "person"]


def confidence(tr):
    """0..1 score: detector confidence, class agreement and track length."""
    det = float(np.mean(tr["conf"])) if len(tr["conf"]) else 0.0
    votes = tr.get("votes") or {}
    purity = max(votes.values()) / max(1, sum(votes.values())) if votes else 1.0
    length = min(1.0, len(tr["t"]) / 30)
    return round(0.5 * min(1.0, det / 0.6) + 0.3 * purity + 0.2 * length, 2)


# -------------------------------------------------------- line counts --
def count_lines(scene, lines):
    """Virtual recount. lines: [{"name", "p1": [x, y], "p2": [x, y]}] (fractions).
    Returns {name: {"total", "by_type", "by_dir", "crossings": [(t, id, type, dir)],
    "headway": {...}, "pcu"}}."""
    out = {}
    for ln in lines:
        a, b = scene.px(ln["p1"]), scene.px(ln["p2"])
        cr = []
        for tr in scene.vehicles(0.0):
            p = tr["pts"]
            for i in range(1, len(p)):
                hit, side = seg_intersect(p[i - 1], p[i], a, b)
                if hit:
                    cr.append((float(tr["t"][i]), tr["id"], tr["type"],
                               "A to B" if side > 0 else "B to A", float(tr["speed"][i])))
                    break
        cr.sort()
        by_type, by_dir = defaultdict(int), defaultdict(int)
        for c in cr:
            by_type[c[2]] += 1
            by_dir[c[3]] += 1
        out[ln["name"]] = {"total": len(cr), "by_type": dict(by_type), "by_dir": dict(by_dir),
                           "crossings": cr, "pcu": round(sum(PCU.get(c[2], 1.0) for c in cr), 1),
                           "headway": headways(cr)}
    return out


def headways(crossings):
    """Time headway (s) between successive vehicles in the same direction; space headway =
    time headway x speed of the following vehicle (h_s = h_t * v)."""
    res = {}
    for d in ("A to B", "B to A"):
        c = [x for x in crossings if x[3] == d]
        ht, hs = [], []
        for i in range(1, len(c)):
            dt = c[i][0] - c[i - 1][0]
            if dt <= 0:
                continue
            ht.append(dt)
            if c[i][4] > 1:
                hs.append(dt * c[i][4] / 3.6)
        if ht:
            res[d] = {"n": len(ht), "mean_s": round(statistics.mean(ht), 2),
                      "median_s": round(statistics.median(ht), 2), "min_s": round(min(ht), 2),
                      "under_2s_pct": round(100 * sum(h < 2 for h in ht) / len(ht), 1),
                      "space_mean_m": round(statistics.mean(hs), 1) if hs else None}
    return res


# --------------------------------------------------- turning movements --
def movement(entry_vec, exit_vec):
    """'Through', 'Left', 'Right' or 'U-turn' from entry and exit headings (image coords,
    y down, so a clockwise turn on screen is a right turn on the road)."""
    a = math.atan2(entry_vec[1], entry_vec[0])
    b = math.atan2(exit_vec[1], exit_vec[0])
    d = math.degrees((b - a + math.pi) % (2 * math.pi) - math.pi)
    if abs(d) <= 35:
        return "Through"
    if abs(d) >= 145:
        return "U-turn"
    return "Right" if d > 0 else "Left"


def turning_movements(scene, zones):
    """zones: [{"name", "poly": [[x, y], ...]}] (fractions), one per approach arm.
    A vehicle's origin is the first zone it is seen in, destination the last different one."""
    polys = [(z["name"], [scene.px(p) for p in z["poly"]]) for z in zones]
    names = [z["name"] for z in zones]
    matrix = {o: {d: 0 for d in names} for o in names}
    moves = defaultdict(lambda: defaultdict(int))
    detail = []
    for tr in scene.vehicles():
        p = tr["pts"]
        seq = []
        for i in range(0, len(p), 2):
            for name, poly in polys:
                if in_poly(p[i], poly):
                    if not seq or seq[-1][0] != name:
                        seq.append((name, i))
                    break
        if len(seq) < 2:
            continue
        o, oi = seq[0]
        d, di = seq[-1]
        if o == d:
            continue
        j = min(len(p) - 1, oi + max(3, (di - oi) // 4))
        k = max(0, di - max(3, (di - oi) // 4))
        mv = movement(p[j] - p[oi], p[di] - p[k]) if j > oi and di > k else "Through"
        matrix[o][d] += 1
        moves[o][mv] += 1
        detail.append((tr["id"], tr["type"], o, d, mv, round(float(tr["t"][oi]), 1)))
    return {"matrix": matrix, "movements": {k: dict(v) for k, v in moves.items()},
            "detail": detail, "total": len(detail)}


def tmc_diagram(result, path, title="Turning movement counts"):
    """Simple turning movement diagram (arrows with counts per approach)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    names = list(result["matrix"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), gridspec_kw={"width_ratios": [1.1, 1]})
    ax = axes[0]
    ax.set_title(title, fontsize=12, loc="left")
    mat = np.array([[result["matrix"][o][d] for d in names] for o in names])
    ax.imshow(mat, cmap="Blues")
    ax.set_xticks(range(len(names)), names)
    ax.set_yticks(range(len(names)), names)
    ax.set_xlabel("To (destination)")
    ax.set_ylabel("From (origin)")
    for i in range(len(names)):
        for j in range(len(names)):
            ax.text(j, i, int(mat[i, j]), ha="center", va="center",
                    color="white" if mat[i, j] > mat.max() / 2 else "black", fontsize=11)
    ax2 = axes[1]
    ax2.set_title("Movements by approach", fontsize=12, loc="left")
    kinds = ["Left", "Through", "Right", "U-turn"]
    colors = ["#30d158", "#0a84ff", "#ff9f0a", "#ff453a"]
    x = np.arange(len(names))
    bottom = np.zeros(len(names))
    for kind, col in zip(kinds, colors):
        v = np.array([result["movements"].get(n, {}).get(kind, 0) for n in names])
        ax2.bar(x, v, bottom=bottom, color=col, label=kind)
        bottom += v
    ax2.set_xticks(x, names)
    ax2.set_ylabel("Vehicles")
    ax2.legend(frameon=False, fontsize=9)
    for a in axes:
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


# ------------------------------------------------------ queues & spillback --
def queues(scene, approaches):
    """approaches: [{"name", "poly": [...], "stop": [[x, y], [x, y]]}] (fractions).
    Sampled every second: number of stopped vehicles, queue length (m if calibrated, else
    vehicles x 6.5 m assumed spacing), spillback when the last queued vehicle reaches the
    far 15 % of the approach zone."""
    out = {}
    if not scene.tracks:
        return out
    t_end = max(float(tr["t"][-1]) for tr in scene.tracks.values())
    times = np.arange(0, t_end + 0.01, 1.0)
    for ap in approaches:
        poly = [scene.px(p) for p in ap["poly"]]
        stop = [scene.px(p) for p in ap["stop"]] if ap.get("stop") else None
        far_ref = _far_distance(poly, stop)
        series, lengths, spill = [], [], []
        stopped_time = defaultdict(float)
        for ts in times:
            q = []
            for tr in scene.vehicles():
                t = tr["t"]
                if t[0] > ts or t[-1] < ts:
                    continue
                i = min(len(t) - 1, int(np.searchsorted(t, ts)))
                if tr["speed"][i] < STOPPED_KMH and in_poly(tr["pts"][i], poly):
                    q.append(tr["pts"][i])
                    stopped_time[tr["id"]] += 1.0
            n = len(q)
            series.append(n)
            if n and stop is not None:
                d_px = max(_dist_to_line(p, stop) for p in q)
                if scene.H is not None:
                    mid = np.array([(stop[0][0] + stop[1][0]) / 2, (stop[0][1] + stop[1][1]) / 2])
                    far = max(q, key=lambda p: _dist_to_line(p, stop))
                    mm = scene.to_m([mid, far])
                    lengths.append(float(np.hypot(*(mm[1] - mm[0]))))
                else:
                    lengths.append(n * 6.5)
                spill.append(far_ref > 0 and d_px >= 0.85 * far_ref)
            else:
                lengths.append(0.0)
                spill.append(False)
        delays = [v for v in stopped_time.values() if v >= 1]
        spill_s = sum(spill)
        out[ap["name"]] = {
            "max_queue_veh": max(series) if series else 0,
            "avg_queue_veh": round(statistics.mean(series), 1) if series else 0,
            "max_queue_m": round(max(lengths), 1) if lengths else 0,
            "avg_queue_m": round(statistics.mean(lengths), 1) if lengths else 0,
            "measured_m": scene.H is not None,
            "spillback_s": int(spill_s),
            "spillback_events": _events(spill, times),
            "stopped_vehicles": len(delays),
            "avg_stop_delay_s": round(statistics.mean(delays), 1) if delays else 0.0,
            "series": series}
    return out


def _dist_to_line(p, line):
    (x1, y1), (x2, y2) = line
    num = abs((y2 - y1) * p[0] - (x2 - x1) * p[1] + x2 * y1 - y2 * x1)
    return num / max(1e-6, math.hypot(x2 - x1, y2 - y1))


def _far_distance(poly, stop):
    if stop is None:
        return 0
    return max(_dist_to_line(p, stop) for p in poly)


def _events(flags, times):
    ev, start = [], None
    for f, t in zip(flags, times):
        if f and start is None:
            start = t
        if not f and start is not None:
            ev.append((round(float(start), 1), round(float(t - start), 1)))
            start = None
    if start is not None:
        ev.append((round(float(start), 1), round(float(times[-1] - start + 1), 1)))
    return ev


# --------------------------------------------------------- pedestrians --
def pedestrian_crossings(scene, crossings, near_m=2.0):
    """crossings: [{"name", "poly": [...]}] crosswalk zones (fractions).
    Crossing time = time inside the zone; walking speed needs calibration.
    Near-pass event = a vehicle faster than 10 km/h comes within near_m metres (calibrated)
    or within one vehicle width (uncalibrated) of a pedestrian in the zone."""
    out = {}
    vehicles = scene.vehicles()
    for cz in crossings:
        poly = [scene.px(p) for p in cz["poly"]]
        peds = []
        events = []
        for pd in scene.people():
            inside = [i for i in range(len(pd["t"])) if in_poly(pd["pts"][i], poly)]
            if len(inside) < 3:
                continue
            t0, t1 = float(pd["t"][inside[0]]), float(pd["t"][inside[-1]])
            spd = None
            if scene.H is not None:
                m = scene.to_m(pd["pts"][[inside[0], inside[-1]]])
                dist = float(np.hypot(*(m[1] - m[0])))
                spd = round(dist / max(0.1, t1 - t0), 2)
            peds.append({"id": pd["id"], "start_s": round(t0, 1), "time_s": round(t1 - t0, 1),
                         "speed_ms": spd})
            for v in vehicles:
                close = _closest(pd, inside, v, scene)
                if close is not None:
                    events.append({"ped": pd["id"], "vehicle": v["id"], "type": v["type"],
                                   "t": close[0], "gap": close[1], "speed_kmh": close[2]})
        times = [p["time_s"] for p in peds]
        speeds = [p["speed_ms"] for p in peds if p["speed_ms"]]
        out[cz["name"]] = {
            "pedestrians": len(peds), "avg_time_s": round(statistics.mean(times), 1) if times else 0,
            "p15_speed_ms": round(float(np.percentile(speeds, 15)), 2) if speeds else None,
            "avg_speed_ms": round(statistics.mean(speeds), 2) if speeds else None,
            "near_pass_events": events, "list": peds}
    return out


def _closest(pd, inside, v, scene):
    best = None
    for i in inside:
        t = pd["t"][i]
        if v["t"][0] > t or v["t"][-1] < t:
            continue
        j = min(len(v["t"]) - 1, int(np.searchsorted(v["t"], t)))
        if v["speed"][j] < 10:
            continue
        if scene.H is not None:
            m = scene.to_m([pd["pts"][i], v["pts"][j]])
            gap = float(np.hypot(*(m[1] - m[0])))
            limit = 2.0
        else:
            gap_px = float(np.hypot(*(pd["pts"][i] - v["pts"][j])))
            wpx = float(v["x2"][j] - v["x1"][j])
            gap = gap_px / max(1, wpx) * REAL_WIDTH_M.get(v["type"], 1.8)
            limit = REAL_WIDTH_M.get(v["type"], 1.8)
        if gap < limit and (best is None or gap < best[1]):
            best = (round(float(t), 1), round(gap, 1), round(float(v["speed"][j]), 0))
    return best


# ----------------------------------------------------------- heatmaps --
def heatmaps(scene, background, folder):
    """Two pictures: where vehicles drive (paths) and where they are slow (congestion)."""
    h, w = scene.h, scene.w
    k = 4
    use = np.zeros((h // k + 1, w // k + 1), np.float32)
    slow = np.zeros_like(use)
    for tr in scene.vehicles():
        for (x, y), sp in zip(tr["pts"], tr["speed"]):
            xi, yi = int(x) // k, int(y) // k
            if 0 <= yi < use.shape[0] and 0 <= xi < use.shape[1]:
                use[yi, xi] += 1
                if sp < 10:
                    slow[yi, xi] += 1
    paths = {}
    for name, grid, cmap in (("paths", use, cv2.COLORMAP_TURBO), ("congestion", slow, cv2.COLORMAP_INFERNO)):
        g = cv2.GaussianBlur(grid, (0, 0), 6)
        if g.max() > 0:
            g = g / g.max()
        col = cv2.applyColorMap((g * 255).astype(np.uint8), cmap)
        col = cv2.resize(col, (w, h))
        mask = cv2.resize((g > 0.03).astype(np.float32), (w, h))[..., None]
        base = background if background is not None else np.zeros((h, w, 3), np.uint8)
        img = (base * (1 - 0.6 * mask) + col * 0.6 * mask).astype(np.uint8)
        scale = 1280 / max(w, h)
        if scale < 1:
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        p = os.path.join(folder, f"heatmap_{name}.jpg")
        cv2.imwrite(p, img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        paths[name] = p
    return paths


# ------------------------------------------------- before / after compare --
KEYS = [("Vehicles counted", ("traffic_study", "volume_counted"), "higher"),
        ("Flow (veh/h)", ("traffic_study", "flow_vph"), "info"),
        ("PCU/h", ("traffic_study", "pcu_per_hour"), "info"),
        ("Mean speed (km/h)", ("traffic_study", "space_mean_speed_kmh"), "higher"),
        ("85th percentile speed (km/h)", ("traffic_study", "speed_85th_kmh"), "info"),
        ("V/C ratio", ("traffic_study", "vc_ratio"), "lower"),
        ("Density (veh/km)", ("traffic_study", "density_veh_per_km"), "lower"),
        ("Occupancy (%)", ("traffic_study", "occupancy_pct"), "lower"),
        ("Peak hour factor", ("traffic_study", "phf"), "higher")]


def compare(before, after):
    """Rows (measure, before, after, change %, better?) from two summary.json dicts."""
    rows = []
    for label, path, good in KEYS:
        a, b = before, after
        for k in path:
            a = (a or {}).get(k)
            b = (b or {}).get(k)
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            continue
        ch = (b - a) / a * 100 if a else None
        better = None
        if ch is not None and good != "info" and abs(ch) >= 2:
            better = (ch > 0) == (good == "higher")
        rows.append((label, a, b, None if ch is None else round(ch, 1), better))
    la, lb = (before.get("traffic_study") or {}).get("los"), (after.get("traffic_study") or {}).get("los")
    if la and lb:
        rows.append(("Level of Service", la, lb, None, (lb < la) if la != lb else None))
    return rows


# ---------------------------------------------------------------- all --
def run_all(folder, geo=None, signal_inputs=None, compare_with=None):
    """Run every study that has geometry. Returns the study dict used by the UI and report."""
    import cv2 as _cv
    from . import trajectories
    geo = geo or load_geometry(folder)
    scene = Scene(trajectories.load(folder), trajectories.meta(folder), load_verification(folder))
    st = {}
    if geo.get("lines"):
        st["lines"] = count_lines(scene, geo["lines"])
    if len(geo.get("zones") or []) >= 2:
        st["turning"] = turning_movements(scene, geo["zones"])
        tmc_diagram(st["turning"], os.path.join(folder, "tmc.png"))
    aps = [z for z in geo.get("zones") or [] if z.get("stop")]
    if aps:
        st["queues"] = queues(scene, aps)
    if geo.get("crossings"):
        st["pedestrians"] = pedestrian_crossings(scene, geo["crossings"])
    if signal_inputs:
        from .signal_timing import analyse
        st["signal"] = analyse(**signal_inputs)
    bg = _cv.imread(os.path.join(folder, "background.jpg"))
    st["heatmaps"] = heatmaps(scene, bg, folder)
    confs = [tr["confidence"] for tr in scene.vehicles()]
    st["confidence"] = {"n": len(confs), "avg": round(float(np.mean(confs)), 2) if confs else 0,
                        "low": sum(c < 0.6 for c in confs),
                        "verified": sum(1 for tr in scene.vehicles() if tr["verified"])}
    if compare_with:
        with open(os.path.join(folder, "summary.json"), encoding="utf-8") as f:
            after = json.load(f)
        with open(os.path.join(compare_with, "summary.json"), encoding="utf-8") as f:
            before = json.load(f)
        st["compare"] = compare(before, after)
    st["_scene"] = scene
    return st
