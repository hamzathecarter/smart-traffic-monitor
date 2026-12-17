"""Traffic engineering statistics (what a civil engineer needs from a traffic count).

Volume  q   = vehicles crossing the count line per hour
PCU/h       = volume converted to Passenger Car Units
V/C         = PCU/h divided by road capacity (lanes x capacity per lane)
LOS         = Level of Service from V/C (simplified planning-level table)
Speeds      = time-mean speed (arithmetic mean) and space-mean speed (harmonic mean)
Density k   = q / space-mean speed   (fundamental relation q = k * v)
PHF         = hourly volume / (4 x peak 15-min volume)   (shorter bins for short videos)
85th %ile   = speed that 85 % of vehicles do not exceed (design / speed-limit studies)
Headway     = time between consecutive vehicles at the line; space headway = time headway x speed
Occupancy   = % of time a vehicle covers the counting line
Travel time = time to cross the calibrated road section (needs camera calibration)
"""

import statistics
from collections import defaultdict


def percentile(values, p):
    if not values:
        return 0.0
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def peak_hour_factor(crossings, duration):
    """PHF with 15-min bins for >= 1 h of data; shorter bins (labelled) for short videos."""
    if duration >= 3600:
        b = 900
    elif duration >= 1200:
        b = 300
    elif duration >= 120:
        b = 60
    else:
        b = max(10, int(duration // 6) or 10)
    n = max(1, int(duration // b))
    counts = [0] * n
    for t, *_ in crossings:
        i = int(t // b)
        if i < n:
            counts[i] += 1
    peak = max(counts) if counts else 0
    total = sum(counts)
    phf = total / (n * peak) if peak else 0.0
    return round(phf, 2), b, n


def headways(crossings, vehicles_by_id):
    """Time and space headways per direction from line crossings."""
    out = {}
    for d in ("Forward", "Backward"):
        times = sorted((t, vid) for t, vid, _, dr in crossings if dr == d)
        ht, hs = [], []
        for (t0, _), (t1, vid) in zip(times, times[1:]):
            dt = t1 - t0
            if dt <= 0:
                continue
            ht.append(dt)
            v = vehicles_by_id.get(vid)
            sp = v.avg_speed() / 3.6 if v is not None and v.avg_speed() > 0 else None
            if sp:
                hs.append(dt * sp)
        out[d] = {"n": len(ht),
                  "mean_s": round(statistics.mean(ht), 2) if ht else 0.0,
                  "min_s": round(min(ht), 2) if ht else 0.0,
                  "median_s": round(statistics.median(ht), 2) if ht else 0.0,
                  "space_mean_m": round(statistics.mean(hs), 1) if hs else 0.0}
    return out

LOS_TABLE = [  # (max V/C, grade, meaning)
    (0.60, "A", "Free flow"),
    (0.70, "B", "Reasonably free flow"),
    (0.80, "C", "Stable flow"),
    (0.90, "D", "Approaching unstable flow"),
    (1.00, "E", "Unstable flow, at capacity"),
    (float("inf"), "F", "Forced / breakdown flow"),
]


def level_of_service(vc):
    for limit, grade, meaning in LOS_TABLE:
        if vc <= limit:
            return grade, meaning
    return "F", LOS_TABLE[-1][2]


def interval_seconds(duration):
    if duration <= 120:
        return 10
    if duration <= 1800:
        return 60
    return 900


def traffic_study(an, vehicles, duration):
    s = an.s
    dur_h = duration / 3600 if duration > 0 else 0
    crossings = an.crossings
    pcu = s.pcu

    def per_hour(x):
        return round(x / dur_h, 0) if dur_h else 0.0

    by_dir = {"Forward": [c for c in crossings if c[3] == "Forward"],
              "Backward": [c for c in crossings if c[3] == "Backward"]}
    total_pcu = sum(pcu.get(c[2], 1.0) for c in crossings)
    pcu_h = per_hour(total_pcu)
    capacity = max(1, int(s.lanes)) * max(1, int(s.lane_capacity))
    vc = pcu_h / capacity if capacity else 0.0
    grade, meaning = level_of_service(vc)

    speeds = [v.avg_speed() for v in vehicles
              if an._dir(v) in ("Forward", "Backward") and v.avg_speed() > 0]
    tms = statistics.mean(speeds) if speeds else 0.0
    sms = statistics.harmonic_mean(speeds) if speeds else 0.0
    flow = per_hour(len(crossings))
    density = flow / sms if sms else 0.0

    # classified count per interval (like a manual traffic count sheet)
    step = interval_seconds(duration)
    bins = defaultdict(lambda: defaultdict(int))
    for t, _, vt, dr in crossings:
        b = int(t // step)
        bins[b][(vt, dr)] += 1
    n_bins = int(duration // step) + 1 if duration > 0 else 0
    intervals = []
    for b in range(n_bins):
        row = {"start_s": b * step, "end_s": min((b + 1) * step, round(duration, 1)),
               "counts": {f"{vt}|{dr}": n for (vt, dr), n in bins[b].items()}}
        row["total"] = sum(bins[b].values())
        row["pcu"] = round(sum(pcu.get(vt, 1.0) * n for (vt, _), n in bins[b].items()), 1)
        intervals.append(row)
    peak = max(intervals, key=lambda r: r["total"]) if intervals else None
    peak_rate = round(peak["total"] * 3600 / step) if peak else 0

    composition = defaultdict(int)
    for c in crossings:
        composition[c[2]] += 1
    total = len(crossings) or 1
    heavy = sum(n for vt, n in composition.items() if vt in ("bus", "truck"))
    two_wheel = sum(n for vt, n in composition.items() if vt in ("motorcycle", "bicycle"))

    # extra traffic-engineering measures
    phf, phf_bin, phf_n = peak_hour_factor(crossings, duration)
    by_id = {v.id: v for v in vehicles}
    hw = headways(crossings, by_id)
    occ = 100.0 * getattr(an, "occupied_frames", 0) / max(1, an.processed)
    tt = []
    cal = getattr(an, "cal", None)
    if cal:
        for v in vehicles:
            g = getattr(v, "gate_t", {})
            if "near" in g and "far" in g and abs(g["far"] - g["near"]) > 0.2:
                tt.append(abs(g["far"] - g["near"]))
    calibrated = cal is not None

    notes = []
    if duration < 900:
        notes.append(f"Hourly values are extrapolated from {duration:.0f} s of video. "
                     "Record at least 15 minutes (ideally the peak hour) for a valid study.")
    if phf_bin != 900:
        notes.append(f"PHF uses {phf_bin // 60 if phf_bin >= 60 else phf_bin}"
                     f"{' min' if phf_bin >= 60 else ' s'} bins because the video is shorter "
                     "than 1 hour (the standard uses 15-min bins over the peak hour).")
    if not calibrated:
        notes.append("Speeds and headways are estimated from typical vehicle sizes. Calibrate "
                     "the camera (Home > Calibrate) for measured values and travel time.")
    notes.append("LOS uses a simplified V/C table. Capacity = lanes x capacity per lane "
                 "(set in Settings).")

    return {
        "duration_s": round(duration, 1),
        "volume_counted": len(crossings),
        "volume_by_direction": {d: len(v) for d, v in by_dir.items()},
        "flow_vph": flow,
        "flow_vph_by_direction": {d: per_hour(len(v)) for d, v in by_dir.items()},
        "pcu_counted": round(total_pcu, 1),
        "pcu_per_hour": pcu_h,
        "capacity_pcu_h": capacity,
        "vc_ratio": round(vc, 2),
        "los": grade,
        "los_meaning": meaning,
        "time_mean_speed_kmh": round(tms, 1),
        "space_mean_speed_kmh": round(sms, 1),
        "density_veh_per_km": round(density, 1),
        "interval_s": step,
        "peak_interval_start_s": peak["start_s"] if peak else 0,
        "peak_flow_rate_vph": peak_rate,
        "composition": dict(composition),
        "heavy_vehicle_pct": round(100 * heavy / total, 1),
        "two_wheeler_pct": round(100 * two_wheel / total, 1),
        "pcu_factors": dict(pcu),
        "intervals": intervals,
        "phf": phf,
        "phf_bin_s": phf_bin,
        "phf_bins": phf_n,
        "speed_85th_kmh": round(percentile(speeds, 85), 1),
        "speed_15th_kmh": round(percentile(speeds, 15), 1),
        "speed_50th_kmh": round(percentile(speeds, 50), 1),
        "speed_sd_kmh": round(statistics.pstdev(speeds), 1) if len(speeds) > 1 else 0.0,
        "headway": hw,
        "occupancy_pct": round(occ, 1),
        "calibrated": calibrated,
        "travel_time": ({"section_m": cal["length_m"], "vehicles": len(tt),
                         "mean_s": round(statistics.mean(tt), 2) if tt else 0.0,
                         "min_s": round(min(tt), 2) if tt else 0.0,
                         "max_s": round(max(tt), 2) if tt else 0.0,
                         "speed_kmh": round(cal["length_m"] / statistics.mean(tt) * 3.6, 1)
                         if tt else 0.0} if calibrated else None),
        "notes": notes,
    }
