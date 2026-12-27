"""Editable engineering report (.docx) built from measured results only.

Every recommendation is tied to a measured number and a stated threshold; nothing is
invented. If a study was not done (no zones drawn, no calibration), the report says so.
"""

import datetime
import os

from .docx_writer import Docx


def _fmt(v, unit=""):
    if v is None:
        return "not measured"
    return f"{v:,}{unit}" if isinstance(v, int) else f"{v}{unit}"


def recommendations(summary, study):
    ts = summary.get("traffic_study", {})
    rec = []
    dur = summary.get("video_duration_s") or 0
    if dur < 900:
        rec.append(f"The study covers only {dur} s. Hourly flows and V/C are extrapolated from this "
                   "short sample - record at least 15 minutes (ideally the peak hour) before "
                   "making design decisions.")
    vc = ts.get("vc_ratio") or 0
    if vc >= 1.0:
        rec.append(f"Demand exceeds capacity (V/C = {vc}). Consider extra lane capacity, "
                   "removing kerbside parking/encroachments, or diverting traffic.")
    elif vc >= 0.85:
        rec.append(f"The road is near capacity (V/C = {vc} >= 0.85). Monitor the peak and plan "
                   "capacity improvements before demand grows.")
    p85 = ts.get("speed_85th_kmh")
    limit = summary.get("settings", {}).get("speed_limit_kmh")
    if p85 and limit and p85 > limit + 5:
        rec.append(f"85th percentile speed ({p85} km/h) is above the speed limit ({limit} km/h). "
                   "Speed management (signs, enforcement, traffic calming) is justified.")
    for name, q in (study.get("queues") or {}).items():
        if q.get("spillback_s", 0) > 0:
            rec.append(f"Approach {name}: queue spillback for {q['spillback_s']} s. Increase green "
                       "time for this approach or add storage length.")
    sig = study.get("signal")
    if sig:
        if sig.get("oversaturated"):
            rec.append(f"Critical flow ratio Y = {sig['Y']} >= 1: no signal timing can serve this "
                       "demand. Capacity must be added or demand reduced.")
        elif sig.get("los") in ("E", "F"):
            rec.append(f"Average control delay {sig['avg_delay_s']} s (LOS {sig['los']}). Re-time the "
                       f"signal to the Webster cycle of about {sig['webster_cycle_s']} s with the green "
                       "splits in this report, then re-measure.")
    for name, p in (study.get("pedestrians") or {}).items():
        n = len(p.get("near_pass_events") or [])
        if n:
            rec.append(f"Crossing {name}: {n} near-pass event(s) between pedestrians and moving "
                       "vehicles. Consider a marked crossing, refuge island or pedestrian signal.")
        s15 = p.get("p15_speed_ms")
        if s15 and s15 < 1.2:
            rec.append(f"Crossing {name}: 15th percentile walking speed {s15} m/s is below the "
                       "1.2 m/s often used for signal design - allow longer pedestrian clearance time.")
    cam = summary.get("camera_moves") or []
    if cam:
        rec.append(f"The camera moved {len(cam)} time(s) during recording. Results after "
                   f"{cam[0][0]} s may be less reliable - keep the camera fixed.")
    if not rec:
        rec.append("No problem exceeded the thresholds used in this study.")
    return rec


def build(folder, summary, study, path=None):
    d = Docx()
    ts = summary.get("traffic_study", {})
    title = summary.get("road_name") or os.path.basename(str(summary.get("source", "")))
    d.heading("Traffic Study Report", 1)
    d.para(f"Location / source: {title}", bold=True)
    d.para(f"Recorded: {summary.get('created', '')}  ·  Duration analysed: "
           f"{summary.get('video_duration_s', 0)} s  ·  Prepared with Smart Traffic Monitor "
           f"{summary.get('app_version', '')} on {datetime.date.today():%d %b %Y}")

    d.heading("1. Summary", 2)
    d.table(["Measure", "Value"], [
        ("Vehicles counted", _fmt(ts.get("volume_counted"))),
        ("Flow", f"{_fmt(ts.get('flow_vph'))} veh/h  ({_fmt(ts.get('pcu_per_hour'))} PCU/h)"),
        ("V/C ratio · Level of Service", f"{ts.get('vc_ratio')} · LOS {ts.get('los')}"),
        ("Peak hour factor", _fmt(ts.get("phf"))),
        ("Speed: mean / 85th percentile", f"{ts.get('time_mean_speed_kmh')} / {ts.get('speed_85th_kmh')} km/h"),
        ("Density", f"{ts.get('density_veh_per_km')} veh/km"),
        ("Heavy vehicles · two-wheelers", f"{ts.get('heavy_vehicle_pct')} % · {ts.get('two_wheeler_pct')} %"),
        ("Pedestrians seen", _fmt((summary.get("people_animals") or {}).get("pedestrians"))),
        ("Camera calibrated", "Yes (measured in metres)" if ts.get("calibrated") else "No (estimates)"),
    ], [4200, 5400])

    d.heading("2. Recommendations", 2)
    d.bullets(recommendations(summary, study))

    lines = study.get("lines") or {}
    if lines:
        d.heading("3. Counts by counting line", 2)
        rows = []
        for name, ln in lines.items():
            bt = ", ".join(f"{n} {t}" for t, n in sorted(ln["by_type"].items(), key=lambda x: -x[1]))
            rows.append((name, ln["total"], ln["pcu"], " · ".join(f"{k}: {v}" for k, v in ln["by_dir"].items()), bt))
        d.table(["Line", "Vehicles", "PCU", "By direction", "By type"], rows, [1300, 1200, 1000, 2600, 3500])
        d.para("Headways are measured across the whole counting line (all lanes together), as "
               "usual for lane-less mixed traffic; draw one line per lane for lane-wise headways.",
               italic=True, size=18, color="595959")
        hw_rows = [(n, dr, h["n"], h["mean_s"], h["median_s"], h["min_s"], h["under_2s_pct"],
                    _fmt(h.get("space_mean_m"), " m")) for n, ln in lines.items()
                   for dr, h in (ln.get("headway") or {}).items()]
        if hw_rows:
            d.heading("Headways", 3)
            d.table(["Line", "Direction", "n", "Mean (s)", "Median (s)", "Min (s)", "< 2 s (%)",
                     "Space headway"], hw_rows, [1000, 1200, 700, 1100, 1200, 1000, 1200, 1400])

    tm = study.get("turning")
    if tm and tm.get("total"):
        d.heading("4. Turning movements", 2)
        names = list(tm["matrix"])
        d.table(["From \\ To"] + names, [[o] + [tm["matrix"][o][x] for x in names] for o in names])
        d.image(os.path.join(folder, "tmc.png"), caption="Figure: turning movement counts")

    qs = study.get("queues") or {}
    if qs:
        d.heading("5. Queues and spillback", 2)
        d.table(["Approach", "Max queue", "Avg queue", "Max length", "Spillback", "Avg stop delay"],
                [(n, f"{q['max_queue_veh']} veh", f"{q['avg_queue_veh']} veh",
                  f"{q['max_queue_m']} m" + ("" if q["measured_m"] else " (est.)"),
                  f"{q['spillback_s']} s", f"{q['avg_stop_delay_s']} s") for n, q in qs.items()])

    sig = study.get("signal")
    if sig:
        d.heading("6. Signal timing analysis", 2)
        d.para(f"Lost time L = {sig['lost_time_s']} s, critical flow ratio sum Y = {sig['Y']}. "
               f"Webster optimum cycle C0 = (1.5L + 5)/(1 - Y) = "
               f"{sig['webster_cycle_s'] if sig['webster_cycle_s'] else 'not possible (Y >= 1)'} s; "
               f"cycle used {sig['cycle_s']} s.")
        d.table(["Phase", "Flow (PCU/h)", "y", "Green (s)", "Capacity", "X", "Delay (s)", "LOS"],
                [(p["name"], p["flow_pcu_h"], p["y"], p["green_s"], p["capacity_pcu_h"], p["X"],
                  p["delay_s"], p["los"]) for p in sig["phases"]])
        d.para(f"Average control delay {sig['avg_delay_s']} s/veh, LOS {sig['los']} "
               "(HCM signalized intersection thresholds).")

    peds = study.get("pedestrians") or {}
    if peds:
        d.heading("7. Pedestrian crossing study", 2)
        d.table(["Crossing", "Pedestrians", "Avg crossing time", "Avg speed", "15th %ile speed",
                 "Near-pass events"],
                [(n, p["pedestrians"], f"{p['avg_time_s']} s", _fmt(p["avg_speed_ms"], " m/s"),
                  _fmt(p["p15_speed_ms"], " m/s"), len(p["near_pass_events"])) for n, p in peds.items()])

    cmp_rows = study.get("compare")
    if cmp_rows:
        d.heading("8. Before and after comparison", 2)
        d.table(["Measure", "Before", "After", "Change", "Result"],
                [(r[0], r[1], r[2], "-" if r[3] is None else f"{r[3]:+}%",
                  "-" if r[4] is None else ("Better" if r[4] else "Worse")) for r in cmp_rows])

    d.heading("Figures", 2)
    d.image(os.path.join(folder, "report.png"), caption="Figure: flow, speed and vehicle mix")
    d.image(os.path.join(folder, "heatmap_paths.jpg"), 4.5, "Figure: where vehicles drive")
    d.image(os.path.join(folder, "heatmap_congestion.jpg"), 4.5, "Figure: where vehicles are slow (< 10 km/h)")

    d.heading("Methods", 2)
    d.bullets([
        "Detection and tracking: YOLO object detector with ByteTrack multi-object tracking.",
        "PCU factors: car 1.0, motorcycle/bicycle 0.5, bus/truck 3.0, rickshaw/qingqi 1.0 "
        "(editable in Settings).",
        "Flow and density from the fundamental relation q = k·v; LOS from a simplified V/C table.",
        "Peak hour factor PHF = V / (4 × V15) (shorter intervals for videos under 1 hour).",
        "Signal timing: Webster (1958) optimum cycle and green split; control delay from the HCM "
        "uniform (d1) and incremental (d2) delay equations; LOS by HCM delay thresholds.",
        "Turning movements: origin and destination approach zone of each vehicle; movement from "
        "the angle between entry and exit heading.",
        "Queues: vehicles slower than 5 km/h inside the approach zone, sampled every second.",
    ])
    d.heading("Assumptions and limitations", 2)
    lim = [
        "Counts come from computer vision; occlusion, night, rain and very dense traffic can cause "
        "missed or double counts. Check doubtful vehicles in Verify before using results officially.",
        "Rickshaws and qingqis are not recognised by the AI on its own; they count as the closest "
        "class unless corrected in Verify.",
        "Saturation flow and lane capacity are default values; replace them with site measurements.",
    ]
    if not ts.get("calibrated"):
        lim.insert(0, "The camera was not calibrated: speeds, headways in metres and queue lengths are "
                      "estimates based on typical vehicle sizes.")
    conf = study.get("confidence")
    if conf:
        lim.append(f"Average track confidence {conf['avg']} ({conf['low']} of {conf['n']} vehicles "
                   f"below 0.6; {conf['verified']} checked by hand).")
    d.bullets(lim)
    path = path or os.path.join(folder, "Traffic_Study_Report.docx")
    return d.save(path)
