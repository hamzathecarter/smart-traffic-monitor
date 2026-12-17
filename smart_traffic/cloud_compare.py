"""Edge vs Cloud comparison on the same video, with real processing on both sides.

Runs the first N seconds of a video twice - AI on this device (edge) and AI on the cloud
server with frames uploaded over a (simulated) internet link - then saves a comparison:

    results_<video>_compare_<time>/
        edge/  cloud/            full results of each run
        edge_vs_cloud.json       all numbers
        edge_vs_cloud.png        chart
        summary.json, report.png, heatmap.png ...   (copied from the edge run, so the
                                                       Results page can open the folder)
"""

import json
import os
import shutil
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402

from .analyzer import TrafficAnalyzer, default_output_dir   # noqa: E402
from .config import Settings                                # noqa: E402
from . import cost_model                                     # noqa: E402


def run_compare(video, settings: Settings, seconds=20.0, warn=None, progress=None,
                stop=lambda: False, output_dir=None):
    warn = warn or (lambda m: None)
    probe = TrafficAnalyzer(video, Settings())
    frames = max(10, int(seconds * (probe.fps or 25) / max(1, settings.frame_stride)))
    base = output_dir or default_output_dir(video, settings.output_dir) + "_compare"
    os.makedirs(base, exist_ok=True)
    runs = {}
    for mode in ("Edge", "Cloud"):
        s = Settings.from_json(settings.to_json())
        s.processing, s.max_frames, s.save_video = mode, frames, (mode == "Edge")
        an = TrafficAnalyzer(video, s, output_dir=os.path.join(base, mode.lower()), warn=warn)
        t0 = time.time()
        for up in an.run():
            if progress:
                progress(mode, up.index + 1, frames, up.stats)
            if stop():
                an.stop()
        res = an.finish()
        runs[mode] = {"summary": res.summary, "seconds": time.time() - t0,
                      "folder": res.output_dir}
        if stop():
            break
    if "Cloud" not in runs:
        raise RuntimeError("Comparison stopped before the cloud run.")
    result = build_result(runs, settings, video)
    chart = os.path.join(base, "edge_vs_cloud.png")
    save_chart(result, chart)
    result["chart"] = chart
    # make the comparison folder open in the Results page like a normal result
    edge_dir = runs["Edge"]["folder"]
    for name in os.listdir(edge_dir):
        src = os.path.join(edge_dir, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(base, name))
    summ_path = os.path.join(base, "summary.json")
    with open(summ_path, encoding="utf-8") as f:
        summ = json.load(f)
    summ["comparison"] = result
    with open(summ_path, "w", encoding="utf-8") as f:
        json.dump(summ, f, indent=2)
    with open(os.path.join(base, "edge_vs_cloud.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    result["folder"] = base
    return result


def build_result(runs, settings, video):
    e, c = runs["Edge"]["summary"], runs["Cloud"]["summary"]
    ep, cp = e["processing"], c["processing"]
    dur = max(e["video_duration_s"], 1e-6)
    # data each camera would send per month if it ran 24/7
    sec_month = 30 * 24 * 3600
    edge_bytes_s = ep["json_bytes"] / dur
    fps_sent = cp["frames"] / max(c["video_duration_s"], 1e-6)
    cloud_bytes_s = cp.get("upload_mb", 0) * 1e6 / max(c["video_duration_s"], 1e-6)
    return {
        "video": os.path.basename(str(video)), "seconds": round(dur, 1),
        "created": time.strftime("%Y-%m-%d %H:%M"),
        "edge": {
            "ms_per_frame": ep["ms_per_frame"], "proc_fps": ep["proc_fps"],
            "frames": ep["frames"], "lost_pct": 0.0,
            "data_mb": round(ep["json_bytes"] / 1e6, 4), "messages": ep["json_messages"],
            "vehicles": e["total_vehicles"], "counted": e["traffic_study"]["volume_counted"],
            "avg_speed": e["avg_speed_all_kmh"], "device": e["settings"]["device"],
            "gb_month": round(edge_bytes_s * sec_month / 1e9, 3),
        },
        "cloud": {
            "ms_per_frame": cp["ms_per_frame"], "p95_ms": cp.get("p95_roundtrip_ms", 0),
            "server_ms": cp.get("avg_server_ms", 0), "network_ms": cp.get("avg_network_ms", 0),
            "proc_fps": cp["proc_fps"], "frames": cp["frames"], "lost_pct": cp.get("lost_pct", 0),
            "data_mb": cp.get("upload_mb", 0), "frame_kb": cp.get("avg_frame_kb", 0),
            "vehicles": c["total_vehicles"], "counted": c["traffic_study"]["volume_counted"],
            "avg_speed": c["avg_speed_all_kmh"], "server": cp.get("server"),
            "server_device": cp.get("server_device"), "network": cp.get("network", {}),
            "fps_sent": round(fps_sent, 1),
            "gb_month": round(cloud_bytes_s * sec_month / 1e9, 1),
        },
        "cost": cost_model.quick(cp.get("avg_frame_kb", 60), ep["json_bytes"] / dur),
    }


def save_chart(r, path):
    e, c = r["edge"], r["cloud"]
    fig, axes = plt.subplots(1, 4, figsize=(15, 4.2))
    fig.patch.set_facecolor("#151922")
    colors = ["#f5b301", "#60a5fa"]
    items = [("ms_per_frame", "Time per frame", "ms", "{:.0f} ms"),
             ("data_mb", "Data sent to the cloud", "MB", "{:.3g} MB"),
             ("lost_pct", "Frames lost", "%", "{:.1f}%"),
             ("counted", "Vehicles counted", "vehicles", "{:.0f}")]
    for ax, (key, title, unit, fmt) in zip(axes, items):
        vals = [e[key], c[key]]
        bars = ax.bar(["Edge", "Cloud"], vals, color=colors, width=0.55)
        ax.set_title(title, color="#e8eaed", fontsize=12, fontweight="bold")
        ax.set_facecolor("#151922")
        ax.tick_params(colors="#c9ced6")
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color("#3a4150")
        ax.set_ylabel(unit, color="#8b93a1")
        top = max(vals) or 1
        ax.set_ylim(0, top * 1.22)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + top * 0.03, fmt.format(v),
                    ha="center", color="#e8eaed", fontsize=11)
    fig.suptitle(f"Edge vs Cloud - measured on {r['video']} ({r['seconds']} s)",
                 color="#e8eaed", fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig(path, dpi=120, facecolor=fig.get_facecolor())
    plt.close(fig)


def table_rows(r):
    """Rows for the comparison table shown in the app."""
    e, c = r["edge"], r["cloud"]
    net = c.get("network", {})
    return [
        ("Where the AI runs", f"This device ({e['device']})", f"Cloud server ({c.get('server_device', '?')})"),
        ("Time per frame", f"{e['ms_per_frame']:.0f} ms", f"{c['ms_per_frame']:.0f} ms"),
        ("  of which network", "0 ms", f"{c['network_ms']:.0f} ms"),
        ("  of which AI", f"{e['ms_per_frame']:.0f} ms", f"{c['server_ms']:.0f} ms"),
        ("Slowest 5% of frames", "-", f"{c['p95_ms']:.0f} ms"),
        ("Frames processed per second", f"{e['proc_fps']:.1f}", f"{c['proc_fps']:.1f}"),
        ("Frames lost", "0 %", f"{c['lost_pct']:.1f} %"),
        ("Data sent", f"{e['data_mb'] * 1000:.1f} KB (JSON)", f"{c['data_mb']:.1f} MB (images)"),
        ("Size of each upload", f"{e['messages']} JSON message{'s' if e['messages'] != 1 else ''}", f"{c['frame_kb']:.0f} KB per frame"),
        ("Data per camera per month (24/7)", f"{e['gb_month']:.2f} GB", f"{c['gb_month']:,.0f} GB"),
        ("Vehicles counted", str(e["counted"]), str(c["counted"])),
        ("Average speed", f"{e['avg_speed']} km/h", f"{c['avg_speed']} km/h"),
        ("Privacy", "Only numbers leave the camera", "Full images of the road leave it"),
        ("Network used", "-", f"{net.get('bandwidth_mbps', 0):g} Mbps, +{net.get('delay_ms', 0):g} ms, "
                               f"{net.get('loss_pct', 0):g}% loss"),
    ]
