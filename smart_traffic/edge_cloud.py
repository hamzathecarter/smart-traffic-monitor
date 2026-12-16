"""Edge vs Cloud comparison (simulated network: delay, packet loss, outage)."""

import json
import os
import random
import time
from dataclasses import dataclass

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402

from .config import model_path   # noqa: E402

VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


@dataclass
class CompareSettings:
    max_frames: int = 150
    cloud_delay_sec: float = 0.15
    packet_loss_rate: float = 0.10
    outage_start_frame: int = 60
    outage_end_frame: int = 89
    random_seed: int = 42
    num_cameras: int = 100
    camera_fps: int = 10
    cost_per_gb: float = 0.09


def count_vehicles(model, frame):
    counts = {"car": 0, "motorcycle": 0, "bus": 0, "truck": 0}
    for box in model(frame, verbose=False)[0].boxes:
        cls_id = int(box.cls[0])
        if cls_id in VEHICLE_CLASSES:
            counts[VEHICLE_CLASSES[cls_id]] += 1
    return counts


def run_edge(video_path, model, cs, progress=None):
    cap = cv2.VideoCapture(video_path)
    total_ms, total_bytes, n = 0.0, 0, 0
    while n < cs.max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        start = time.perf_counter()
        counts = count_vehicles(model, frame)
        total_bytes += len(json.dumps({"frame": n, "counts": counts}).encode())
        total_ms += (time.perf_counter() - start) * 1000
        n += 1
        if progress:
            progress("Edge", n, cs.max_frames)
    cap.release()
    if n == 0:
        raise ValueError("The video has no readable frames.")
    return {"avg_time_ms": total_ms / n, "avg_kb": total_bytes / n / 1024,
            "missed_pct": 0.0, "frames": n}


def run_cloud(video_path, model, cs, progress=None):
    cap = cv2.VideoCapture(video_path)
    rng = random.Random(cs.random_seed)
    total_ms, total_bytes = 0.0, 0
    n = processed = missed = 0
    while n < cs.max_frames:
        ok, frame = cap.read()
        if not ok:
            break
        ok_enc, enc = cv2.imencode(".jpg", frame)
        if ok_enc:
            total_bytes += len(enc)
        if cs.outage_start_frame <= n <= cs.outage_end_frame or \
                rng.random() < cs.packet_loss_rate:
            missed += 1
        else:
            start = time.perf_counter()
            time.sleep(cs.cloud_delay_sec)
            count_vehicles(model, frame)
            total_ms += (time.perf_counter() - start) * 1000
            processed += 1
        n += 1
        if progress:
            progress("Cloud", n, cs.max_frames)
    cap.release()
    return {"avg_time_ms": total_ms / processed if processed else 0.0,
            "avg_kb": total_bytes / n / 1024, "missed_pct": missed / n * 100, "frames": n}


def monthly_cost(avg_kb, cs):
    frames = cs.num_cameras * cs.camera_fps * 30 * 24 * 3600
    gb = avg_kb * frames / (1024 * 1024)
    return gb, gb * cs.cost_per_gb


def compare(video_path, output_dir, cs=None, model=None, progress=None):
    """Run both modes and save results.png. Returns a dict with all numbers."""
    from ultralytics import YOLO
    cs = cs or CompareSettings()
    model = model or YOLO(model_path())
    edge = run_edge(video_path, model, cs, progress)
    cloud = run_cloud(video_path, model, cs, progress)
    edge["gb_month"], edge["cost_month"] = monthly_cost(edge["avg_kb"], cs)
    cloud["gb_month"], cloud["cost_month"] = monthly_cost(cloud["avg_kb"], cs)
    os.makedirs(output_dir, exist_ok=True)
    chart = os.path.join(output_dir, "edge_vs_cloud.png")
    save_chart(edge, cloud, chart)
    result = {"edge": edge, "cloud": cloud, "chart": chart,
              "settings": cs.__dict__.copy()}
    with open(os.path.join(output_dir, "edge_vs_cloud.json"), "w") as f:
        json.dump(result, f, indent=2)
    return result


def save_chart(edge, cloud, path):
    modes, colors = ["Edge", "Cloud"], ["#2ecc71", "#e74c3c"]
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.5))
    for ax, key, title, ylabel, fmt in [
        (axes[0], "avg_time_ms", "Speed (lower is better)", "Time per frame (ms)", "%.0f ms"),
        (axes[1], "avg_kb", "Data sent per frame (lower is better)", "KB", "%.2f KB"),
        (axes[2], "missed_pct", "Frames missed (lower is better)", "%", "%.1f%%"),
    ]:
        bars = ax.bar(modes, [edge[key], cloud[key]], color=colors)
        ax.bar_label(bars, fmt=fmt)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
    fig.suptitle("Edge vs Cloud Processing for Smart Traffic Monitoring",
                 fontsize=13, fontweight="bold")
    plt.tight_layout()
    plt.savefig(path, dpi=130)
    plt.close(fig)


def format_table(r):
    e, c = r["edge"], r["cloud"]
    rows = [
        ("Speed (ms per frame)", f"{e['avg_time_ms']:.1f}", f"{c['avg_time_ms']:.1f}"),
        ("Data per frame (KB)", f"{e['avg_kb']:.2f}", f"{c['avg_kb']:.2f}"),
        ("Frames missed (%)", f"{e['missed_pct']:.1f}", f"{c['missed_pct']:.1f}"),
        ("Data per month (GB)", f"{e['gb_month']:,.0f}", f"{c['gb_month']:,.0f}"),
        ("Cost per month (USD)", f"${e['cost_month']:,.2f}", f"${c['cost_month']:,.2f}"),
        ("Privacy", "Counts only", "Full video"),
    ]
    s = r["settings"]
    lines = [f"{'Metric':<24}{'Edge':>16}{'Cloud':>18}", "-" * 58]
    lines += [f"{a:<24}{b:>16}{c_:>18}" for a, b, c_ in rows]
    lines += ["", f"Monthly cost: {s['num_cameras']} cameras at {s['camera_fps']} FPS, "
                  f"${s['cost_per_gb']}/GB"]
    return "\n".join(lines)
