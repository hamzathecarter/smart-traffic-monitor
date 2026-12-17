"""Monthly cost of running a city camera network: Edge vs Cloud vs Hybrid.

All prices are editable in the app (Cloud page > Cost calculator). Defaults are
public list prices checked in December 2026 - they change, so treat results as estimates.
"""

from dataclasses import asdict, dataclass

HOURS_MONTH = 730

# Presets for the cloud GPU server (on-demand, USD per hour) and its data prices.
PROVIDERS = {
    "AWS (g4dn.xlarge, NVIDIA T4)": {"gpu_hour": 0.526, "egress_gb": 0.09, "storage_gb": 0.023},
    "AWS (spot / discounted)": {"gpu_hour": 0.25, "egress_gb": 0.09, "storage_gb": 0.023},
    "Custom": {},
}


@dataclass
class CostInputs:
    cameras: int = 100
    hours_per_day: float = 24.0
    fps_to_cloud: float = 10.0          # frames each camera uploads per second (cloud mode)
    frame_kb: float = 60.0              # size of one uploaded JPEG
    json_bytes_per_s: float = 30.0      # edge/hybrid: JSON summaries per camera
    # cloud prices
    provider: str = "AWS (g4dn.xlarge, NVIDIA T4)"
    gpu_hour: float = 0.526             # USD per GPU server hour
    frames_per_gpu_s: float = 150.0     # frames one GPU server can process per second
    upload_gb: float = 0.0              # cloud data IN (AWS: free)
    link_cloud_month: float = 18.0      # camera internet able to upload video (~5 Mbps line)
    link_edge_month: float = 2.0        # camera internet for JSON only (small 4G data SIM)
    egress_gb: float = 0.09             # cloud data OUT (dashboards, results)
    storage_gb: float = 0.023           # per GB-month
    keep_video_days: int = 0            # 0 = don't store uploaded frames
    small_server_month: float = 10.0    # hybrid/edge: small server for JSON + dashboard
    # edge hardware
    edge_device: float = 399.0          # e.g. Jetson Orin Nano Super kit, USD
    edge_watts: float = 15.0
    kwh_price: float = 0.22             # USD per kWh
    lifetime_years: float = 3.0
    usd_to_pkr: float = 276.3


def defaults():
    return CostInputs()


def compute(c: CostInputs):
    hours = c.hours_per_day * 30
    sec = hours * 3600
    # ---- cloud: every frame uploaded and processed on GPU servers
    frames_month = c.cameras * c.fps_to_cloud * sec
    up_gb = frames_month * c.frame_kb / 1e6
    servers = max(1, -(-c.cameras * c.fps_to_cloud // max(c.frames_per_gpu_s, 1)))
    cloud_compute = servers * c.gpu_hour * hours
    cloud_data = up_gb * c.upload_gb + c.cameras * c.link_cloud_month
    stored_gb = up_gb / 30 * c.keep_video_days
    cloud_storage = stored_gb * c.storage_gb
    cloud_out = c.cameras * 0.5 * c.egress_gb               # ~0.5 GB of dashboards per camera
    cloud_total = cloud_compute + cloud_data + cloud_storage + cloud_out
    # ---- edge: AI on a device at every camera, only JSON leaves it
    json_gb = c.cameras * c.json_bytes_per_s * sec / 1e9
    edge_hw_month = c.cameras * c.edge_device / (c.lifetime_years * 12)
    edge_power = c.cameras * c.edge_watts / 1000 * hours * c.kwh_price
    edge_data = json_gb * c.upload_gb + c.cameras * c.link_edge_month
    edge_total = edge_hw_month + edge_power + edge_data
    # ---- hybrid: edge + a small cloud server for sync, alerts and dashboards
    hybrid_cloud = c.small_server_month + json_gb * c.storage_gb + c.cameras * 0.05 * c.egress_gb
    hybrid_total = edge_total + hybrid_cloud
    rows = {
        "Edge": {"upfront": c.cameras * c.edge_device, "hardware": edge_hw_month,
                 "compute": 0.0, "data": edge_data, "power": edge_power, "storage": 0.0,
                 "cloud_server": 0.0, "data_gb": json_gb, "total": edge_total},
        "Cloud": {"upfront": 0.0, "hardware": 0.0, "compute": cloud_compute, "data": cloud_data,
                  "power": 0.0, "storage": cloud_storage + cloud_out, "cloud_server": 0.0,
                  "data_gb": up_gb, "total": cloud_total, "gpu_servers": servers},
        "Hybrid": {"upfront": c.cameras * c.edge_device, "hardware": edge_hw_month,
                   "compute": 0.0, "data": edge_data, "power": edge_power, "storage": 0.0,
                   "cloud_server": hybrid_cloud, "data_gb": json_gb, "total": hybrid_total},
    }
    for r in rows.values():
        r["per_camera"] = r["total"] / max(c.cameras, 1)
        r["three_years"] = (r["total"] - r["hardware"]) * 36 + r["upfront"]
    cheapest = min(rows, key=lambda k: rows[k]["three_years"])
    # months until the edge hardware pays for itself compared to cloud
    saving = cloud_total - (edge_power + edge_data)
    payback = (c.cameras * c.edge_device / saving) if saving > 0 else None
    return {"rows": rows, "cheapest": cheapest, "payback_months": payback,
            "inputs": asdict(c)}


def quick(frame_kb, json_bytes_per_s):
    """Small summary attached to every comparison (100 cameras, default prices)."""
    c = CostInputs(frame_kb=frame_kb or 60, json_bytes_per_s=max(json_bytes_per_s, 1))
    r = compute(c)["rows"]
    return {k: round(v["total"], 2) for k, v in r.items()} | {"cameras": c.cameras}
