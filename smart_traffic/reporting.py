"""Save results: CSV files, JSON summary, charts, heatmap and an HTML study report."""

import base64
import csv
import html
import json
import os

import cv2
import matplotlib
matplotlib.use("Agg")                 # draw charts without opening windows
import matplotlib.pyplot as plt        # noqa: E402
import numpy as np                     # noqa: E402

from . import APP_NAME, __author__, __version__   # noqa: E402

DIR_COLORS = {"Forward": "#2f7fd8", "Backward": "#f08a24", "Stopped": "#a0a7b4"}
ACCENT = "#e0a100"

plt.rcParams.update({
    "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
    "axes.titleweight": "bold", "axes.titlesize": 11, "axes.edgecolor": "#9aa1ad",
    "axes.labelcolor": "#3a4150", "xtick.color": "#3a4150", "ytick.color": "#3a4150",
    "axes.grid": True, "grid.color": "#e6e8ec", "grid.linewidth": 0.8,
    "axes.axisbelow": True,
})


def save_all(an, summary):
    out = an.output_dir
    os.makedirs(out, exist_ok=True)
    vehicles = an.vehicles()
    files = {}
    steps = [
        ("vehicles_csv", lambda: save_vehicles_csv(an, vehicles, f"{out}/vehicles.csv")),
        ("alerts_csv", lambda: save_alerts_csv(an.alert_log, f"{out}/alerts.csv")),
        ("crossings_csv", lambda: save_crossings_csv(an.crossings, f"{out}/crossings.csv")),
        ("count_sheet_csv", lambda: save_count_sheet(summary, f"{out}/traffic_count.csv")),
        ("summary_json", lambda: save_summary(summary, f"{out}/summary.json")),
        ("report_png", lambda: save_report(an, vehicles, summary, f"{out}/report.png")),
        ("heatmap_png", lambda: save_heatmap(an, f"{out}/heatmap.jpg")),
    ]
    for key, fn in steps:            # one failing file never blocks the others
        try:
            path = fn()
            if path:
                files[key] = path
        except Exception as e:
            an.warn(f"Could not create {key.replace('_', '.')}: {e}")
    try:
        files["report_html"] = save_html_report(summary, files, f"{out}/report.html")
    except Exception as e:
        an.warn(f"Could not create the HTML report: {e}")
    video = os.path.join(out, "annotated_video.mp4")
    if os.path.exists(video):
        files["annotated_video"] = video
    payloads = os.path.join(out, "edge_payloads.jsonl")
    if os.path.exists(payloads):
        files["edge_payloads"] = payloads
    return files


def save_vehicles_csv(an, vehicles, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["vehicle_id", "type", "direction", "avg_speed_kmh", "top_speed_kmh",
                     "first_seen_s", "last_seen_s", "time_on_screen_s", "crossed_line",
                     "alerts", "colour"])
        for v in sorted(vehicles, key=lambda v: v.first_t):
            wr.writerow([v.id, v.vtype, an._dir(v), round(v.avg_speed(), 1),
                         round(v.top_speed(), 1), round(v.first_t, 2), round(v.last_t, 2),
                         round(v.duration, 2), v.crossed or "No", " + ".join(sorted(v.alerts)),
                         getattr(v, "color", "")])
    return path


def save_alerts_csv(alert_log, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=["time_s", "vehicle_id", "type", "alert",
                                           "speed_kmh", "direction"])
        wr.writeheader()
        wr.writerows(alert_log)
    return path


def save_crossings_csv(crossings, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["time_s", "vehicle_id", "type", "direction"])
        wr.writerows(crossings)
    return path


def save_count_sheet(summary, path):
    """Classified traffic volume count per time interval (like a manual count form)."""
    ts = summary["traffic_study"]
    types = sorted({k.split("|")[0] for r in ts["intervals"] for k in r["counts"]}) or ["car"]
    cols = [f"{t}_{d}" for d in ("Forward", "Backward") for t in types]
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["interval_start_s", "interval_end_s", *cols, "total_vehicles", "total_pcu"])
        for r in ts["intervals"]:
            wr.writerow([r["start_s"], r["end_s"],
                         *[r["counts"].get(f"{t}|{d}", 0) for d in ("Forward", "Backward")
                           for t in types], r["total"], r["pcu"]])
    return path


def save_summary(summary, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return path


def save_report(an, vehicles, summary, path):
    if not vehicles:
        return None
    types = list(summary["by_type"])
    fig, ax = plt.subplots(2, 2, figsize=(13, 8.5))

    bottom = [0] * len(types)
    for d in ("Forward", "Backward", "Stopped"):
        vals = [summary["by_type"][t].get(d, 0) for t in types]
        ax[0, 0].bar(types, vals, bottom=bottom, label=d, color=DIR_COLORS[d], width=0.6)
        bottom = [b + v for b, v in zip(bottom, vals)]
    for i, tot in enumerate(bottom):
        ax[0, 0].text(i, tot, str(tot), ha="center", va="bottom", fontweight="bold")
    ax[0, 0].set_title("Vehicles by type and direction")
    ax[0, 0].set_ylabel("Vehicles")
    ax[0, 0].legend(frameon=False)

    bars = ax[0, 1].bar(types, [summary["by_type"][t]["avg_speed_kmh"] for t in types],
                        color=ACCENT, width=0.6)
    ax[0, 1].bar_label(bars, fmt="%.0f km/h", padding=2)
    ax[0, 1].set_title("Average speed by type (estimated)")
    ax[0, 1].set_ylabel("km/h")

    fwd = [v.avg_speed() for v in vehicles if an._dir(v) == "Forward"]
    bwd = [v.avg_speed() for v in vehicles if an._dir(v) == "Backward"]
    if fwd or bwd:
        ax[1, 0].hist([fwd, bwd], bins=12, label=["Forward", "Backward"],
                      color=[DIR_COLORS["Forward"], DIR_COLORS["Backward"]])
        ax[1, 0].legend(frameon=False)
    if an.s.speed_limit_kmh > 0:
        ax[1, 0].axvline(an.s.speed_limit_kmh, color="#d64545", ls="--", lw=1.5)
        ax[1, 0].annotate(" speed limit", (an.s.speed_limit_kmh, 1), color="#d64545",
                          xycoords=("data", "axes fraction"), va="top")
    ax[1, 0].set_title("Speed distribution of moving vehicles")
    ax[1, 0].set_xlabel("Speed (km/h)")
    ax[1, 0].set_ylabel("Vehicles")

    ts = summary["traffic_study"]
    step = ts["interval_s"]
    xs = [r["start_s"] / 60 for r in ts["intervals"]]
    f_counts = [sum(n for k, n in r["counts"].items() if k.endswith("Forward"))
                for r in ts["intervals"]]
    b_counts = [sum(n for k, n in r["counts"].items() if k.endswith("Backward"))
                for r in ts["intervals"]]
    w = step / 60 * 0.8
    ax[1, 1].bar(xs, f_counts, width=w, align="edge", color=DIR_COLORS["Forward"],
                 label="Forward")
    ax[1, 1].bar(xs, b_counts, width=w, align="edge", bottom=f_counts,
                 color=DIR_COLORS["Backward"], label="Backward")
    ax[1, 1].set_title(f"Traffic volume per {step if step < 60 else step // 60}"
                       f"{' s' if step < 60 else ' min'} interval")
    ax[1, 1].set_xlabel("Time (min)")
    ax[1, 1].set_ylabel("Vehicles crossing line")
    ax[1, 1].legend(frameon=False)

    title = summary.get("road_name") or summary["source"]
    fig.suptitle(f"Traffic analysis: {title}  |  {ts['volume_counted']} vehicles counted, "
                 f"LOS {ts['los']}", fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig(path, dpi=130)
    plt.close(fig)
    return path


def save_heatmap(an, path):
    if an.background is None or an.heat is None or an.heat.sum() == 0:
        return None
    heat = cv2.GaussianBlur(an.heat, (0, 0), 3)
    heat = cv2.resize(heat, (an.w, an.h), interpolation=cv2.INTER_LINEAR)
    heat = np.sqrt(heat / (heat.max() + 1e-6))
    heat_u8 = (heat * 255).astype(np.uint8)
    colored = cv2.applyColorMap(heat_u8, cv2.COLORMAP_TURBO)
    mask = (heat_u8 > 20)[..., None]
    blended = cv2.addWeighted(an.background, 0.5, colored, 0.5, 0)
    out = np.where(mask, blended, (an.background * 0.65).astype(np.uint8))
    cv2.imwrite(path, out, [cv2.IMWRITE_JPEG_QUALITY, 88])
    bg = an.background
    k = 1280 / max(bg.shape[:2])
    if k < 1:
        bg = cv2.resize(bg, (int(bg.shape[1] * k), int(bg.shape[0] * k)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(os.path.join(os.path.dirname(path), "background.jpg"), an.background,
                [cv2.IMWRITE_JPEG_QUALITY, 90])
    return path


# -- HTML report -------------------------------------------------------------
def _img_tag(path, max_side=1100, alt=""):
    if not path or not os.path.exists(path):
        return ""
    img = cv2.imread(path)
    h, w = img.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    data = base64.b64encode(buf.tobytes()).decode()
    return f'<img alt="{html.escape(alt)}" src="data:image/jpeg;base64,{data}">'


def _fmt_time(s):
    m, s = divmod(int(s), 60)
    return f"{m:02d}:{s:02d}"


def save_html_report(summary, files, path):
    ts = summary["traffic_study"]
    e = html.escape
    title = summary.get("road_name") or summary["source"]
    los_colors = {"A": "#1e9e5a", "B": "#5bb450", "C": "#c9b200", "D": "#e58a00",
                  "E": "#e0592a", "F": "#c62828"}

    kpis = [
        ("Vehicles counted", f"{ts['volume_counted']}"),
        ("Flow", f"{ts['flow_vph']:,.0f} veh/h"),
        ("Flow (PCU)", f"{ts['pcu_per_hour']:,.0f} PCU/h"),
        ("V/C ratio", f"{ts['vc_ratio']:.2f}"),
        ("Space-mean speed", f"{ts['space_mean_speed_kmh']} km/h"),
        ("Density", f"{ts['density_veh_per_km']} veh/km"),
    ]
    kpi_html = "".join(f'<div class="kpi"><span>{e(a)}</span><b>{e(b)}</b></div>'
                       for a, b in kpis)

    study_rows = [
        ("Count duration", f"{ts['duration_s']} s"),
        ("Vehicles counted (Forward / Backward)",
         f"{ts['volume_by_direction']['Forward']} / {ts['volume_by_direction']['Backward']}"),
        ("Flow rate, q", f"{ts['flow_vph']:,.0f} veh/h  (Fwd {ts['flow_vph_by_direction']['Forward']:,.0f}"
                         f", Bwd {ts['flow_vph_by_direction']['Backward']:,.0f})"),
        ("Flow in PCU", f"{ts['pcu_per_hour']:,.0f} PCU/h  ({ts['pcu_counted']} PCU counted)"),
        ("Capacity (lanes x capacity/lane)", f"{ts['capacity_pcu_h']:,} PCU/h"),
        ("Volume / capacity (V/C)", f"{ts['vc_ratio']:.2f}"),
        ("Level of Service", f"{ts['los']} - {ts['los_meaning']}"),
        ("Time-mean speed", f"{ts['time_mean_speed_kmh']} km/h"),
        ("Space-mean speed (harmonic)", f"{ts['space_mean_speed_kmh']} km/h"),
        ("Density, k = q / v<sub>s</sub>", f"{ts['density_veh_per_km']} veh/km"),
        ("Peak flow rate", f"{ts['peak_flow_rate_vph']:,} veh/h "
                           f"(interval starting {_fmt_time(ts['peak_interval_start_s'])})"),
        ("Heavy vehicles (bus + truck)", f"{ts['heavy_vehicle_pct']}%"),
        ("Two-wheelers", f"{ts['two_wheeler_pct']}%"),
    ]
    study_html = "".join(f"<tr><td>{a}</td><td>{e(b)}</td></tr>" for a, b in study_rows)

    types = sorted({k.split("|")[0] for r in ts["intervals"] for k in r["counts"]})
    head = "".join(f"<th>{e(t)}<br><small>{d[0]}</small></th>"
                   for d in ("Forward", "Backward") for t in types)
    rows = ""
    for r in ts["intervals"]:
        cells = "".join(f"<td>{r['counts'].get(f'{t}|{d}', 0)}</td>"
                        for d in ("Forward", "Backward") for t in types)
        rows += (f"<tr><td>{_fmt_time(r['start_s'])}-{_fmt_time(r['end_s'])}</td>{cells}"
                 f"<td><b>{r['total']}</b></td><td>{r['pcu']}</td></tr>")
    count_html = (f"<table class='grid'><tr><th>Interval</th>{head}<th>Total</th><th>PCU</th>"
                  f"</tr>{rows}</table>") if types else "<p>No vehicles crossed the line.</p>"

    type_rows = "".join(
        f"<tr><td>{e(t)}</td><td>{d['total']}</td><td>{d.get('Forward', 0)}</td>"
        f"<td>{d.get('Backward', 0)}</td><td>{d.get('Stopped', 0)}</td>"
        f"<td>{d['avg_speed_kmh']}</td><td>{ts['pcu_factors'].get(t, 1.0)}</td></tr>"
        for t, d in summary["by_type"].items())

    alerts = summary["alerts"]
    pcu_txt = ", ".join(f"{k} {v}" for k, v in ts["pcu_factors"].items())
    notes = "".join(f"<li>{e(n)}</li>" for n in ts["notes"])

    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Traffic study - {e(title)}</title>
<style>
body{{font-family:"Segoe UI",Roboto,Arial,sans-serif;color:#1d2330;background:#f4f5f7;margin:0}}
.wrap{{max-width:1080px;margin:0 auto;padding:32px 28px 48px}}
header{{display:flex;justify-content:space-between;align-items:flex-end;gap:24px;
border-bottom:2px solid #1d2330;padding-bottom:14px;margin-bottom:22px}}
h1{{margin:0;font-size:28px}} h2{{font-size:18px;margin:34px 0 12px}}
.meta{{color:#5b6475;font-size:14px;line-height:1.6;text-align:right}}
.los{{display:flex;align-items:center;gap:16px;background:#fff;border-radius:12px;
padding:16px 20px;margin-bottom:16px;box-shadow:0 1px 3px rgba(0,0,0,.06)}}
.badge{{width:64px;height:64px;border-radius:12px;color:#fff;font-size:38px;font-weight:700;
display:flex;align-items:center;justify-content:center;background:{los_colors.get(ts['los'], '#666')}}}
.kpis{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}
.kpi{{background:#fff;border-radius:12px;padding:14px 16px;box-shadow:0 1px 3px rgba(0,0,0,.06)}}
.kpi span{{display:block;color:#5b6475;font-size:13px}} .kpi b{{font-size:22px}}
table{{border-collapse:collapse;width:100%;background:#fff;border-radius:12px;overflow:hidden;
box-shadow:0 1px 3px rgba(0,0,0,.06);font-size:14px}}
td,th{{padding:8px 12px;border-bottom:1px solid #eceef2;text-align:left}}
th{{background:#1d2330;color:#fff;font-weight:600}}
.grid td,.grid th{{text-align:center}} .grid td:first-child{{text-align:left;white-space:nowrap}}
img{{max-width:100%;border-radius:12px;display:block;margin:0 auto}}
.two{{display:grid;grid-template-columns:2fr 1fr;gap:16px;align-items:start}}
.note{{color:#5b6475;font-size:13px}} footer{{margin-top:40px;color:#7a8394;font-size:12px}}
@media print{{body{{background:#fff}} .kpi,.los,table{{box-shadow:none;border:1px solid #ddd}}}}
</style></head><body><div class="wrap">
<header><div><div class="note">TRAFFIC VOLUME &amp; SPEED STUDY</div><h1>{e(title)}</h1></div>
<div class="meta">Source: {e(summary['source'])}<br>Generated: {e(summary['created'])}<br>
Duration analysed: {ts['duration_s']} s</div></header>

<div class="los"><div class="badge">{e(ts['los'])}</div><div><b>Level of Service {e(ts['los'])}</b>
- {e(ts['los_meaning'])}<br><span class="note">V/C = {ts['vc_ratio']:.2f}
({ts['pcu_per_hour']:,.0f} PCU/h on a capacity of {ts['capacity_pcu_h']:,} PCU/h)</span></div></div>
<div class="kpis">{kpi_html}</div>

<h2>Traffic study results</h2><table>{study_html}</table>

<h2>Classified traffic volume count</h2>{count_html}
<p class="note">PCU factors used: {e(pcu_txt)}</p>

<h2>Vehicles by type</h2>
<table><tr><th>Type</th><th>Tracked</th><th>Forward</th><th>Backward</th><th>Stopped</th>
<th>Avg km/h</th><th>PCU factor</th></tr>{type_rows}</table>

<h2>Charts</h2>{_img_tag(files.get('report_png'), 1300, 'charts')}

<h2>Traffic heatmap &amp; safety alerts</h2>
<div class="two">{_img_tag(files.get('heatmap_png'), 900, 'heatmap')}
<table><tr><th colspan="2">Alerts</th></tr>
<tr><td>Overspeed (&gt; {summary['settings']['speed_limit_kmh']:.0f} km/h)</td><td>{alerts['overspeed']}</td></tr>
<tr><td>Wrong way ({e(summary['settings']['wrong_way_direction'])})</td><td>{alerts['wrong_way']}</td></tr>
<tr><td>Edge messages sent</td><td>{summary['edge_cloud']['messages']}
({summary['edge_cloud']['bytes']:,} bytes)</td></tr></table></div>

<h2>Notes</h2><ul class="note">{notes}
<li>Speeds are estimated from vehicle size in the image; calibrate for survey-grade use.</li></ul>
<footer>Generated by {e(APP_NAME)} v{e(__version__)} by {e(__author__)}. AI detection: YOLOv8 + ByteTrack.</footer>
</div></body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path
