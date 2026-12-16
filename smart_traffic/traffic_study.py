"""Traffic engineering statistics (what a civil engineer needs from a traffic count).

Volume  q   = vehicles crossing the count line per hour
PCU/h       = volume converted to Passenger Car Units
V/C         = PCU/h divided by road capacity (lanes x capacity per lane)
LOS         = Level of Service from V/C (simplified planning-level table)
Speeds      = time-mean speed (arithmetic mean) and space-mean speed (harmonic mean)
Density k   = q / space-mean speed   (fundamental relation q = k * v)
"""

import statistics
from collections import defaultdict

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

    notes = []
    if duration < 900:
        notes.append(f"Hourly values are extrapolated from {duration:.0f} s of video. "
                     "Record at least 15 minutes (ideally the peak hour) for a valid study.")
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
        "notes": notes,
    }
