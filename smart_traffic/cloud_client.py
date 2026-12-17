"""Talking to the cloud server: upload frames for cloud processing, send JSON (hybrid),
and simulate a real internet link between the camera and the cloud.

The network simulation adds, on top of the real connection:
  * upload time for the frame at the chosen bandwidth
  * extra round-trip delay (with a little jitter)
  * random frame loss, and "internet cut" outages on demand
"""

import json
import random
import statistics
import time
import uuid

import cv2

from . import __version__
from .config import Settings


class CloudError(Exception):
    pass


class SimpleBoxes:
    """Looks like ultralytics' Boxes for the parts the analyzer uses."""

    def __init__(self, rows, scale):
        self._xyxy = [[v / scale for v in r[:4]] for r in rows]
        self._cls = [float(r[4]) for r in rows]
        ids = [float(r[5]) for r in rows]
        self._id = ids if rows and all(i >= 0 for i in ids) else None
        self.xyxy = _L(self._xyxy)
        self.cls = _L(self._cls)
        self.id = _L(self._id) if self._id is not None else None

    def __len__(self):
        return len(self._xyxy)


class _L(list):
    def tolist(self):
        return list(self)


def _session():
    try:
        import requests
        s = requests.Session()
        s.headers["User-Agent"] = f"SmartTrafficMonitor/{__version__}"
        return s
    except Exception:
        return None


def http(method, url, data=None, headers=None, timeout=10, session=None):
    """Small HTTP helper (requests if available, urllib otherwise). Returns (status, bytes)."""
    headers = dict(headers or {})
    if session is not None:
        r = session.request(method, url, data=data, headers=headers, timeout=timeout)
        return r.status_code, r.content
    import urllib.error
    import urllib.request
    headers.setdefault("User-Agent", f"SmartTrafficMonitor/{__version__}")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def health(base_url, key="", timeout=4):
    """Return the server's /api/health dict, or raise CloudError with a friendly reason."""
    try:
        code, body = http("GET", base_url.rstrip("/") + "/api/health",
                          headers={"X-Key": key} if key else None, timeout=timeout)
    except Exception as e:
        raise CloudError(f"Cloud server not reachable at {base_url} ({type(e).__name__})")
    if code != 200:
        raise CloudError(f"Cloud server answered with error {code}")
    try:
        info = json.loads(body.decode())
    except Exception:
        raise CloudError("That address is not a Smart Traffic Monitor cloud server")
    if info.get("app") != "smart-traffic-monitor-cloud":
        raise CloudError("That address is not a Smart Traffic Monitor cloud server")
    return info


class CloudProcessor:
    """Sends frames to the cloud server and returns the tracked vehicles."""

    def __init__(self, s: Settings, warn=None, seed=None):
        self.s = s
        self.base = s.server_url()
        self.key = s.cloud_api_key.strip()
        self.warn = warn or (lambda m: None)
        self.sid = uuid.uuid4().hex
        self.rng = random.Random(seed)
        self.http = _session()
        self.outage_until = 0.0
        # statistics
        self.sent = self.lost = self.failed = 0
        self.bytes_up = self.bytes_down = 0
        self.roundtrip_ms, self.server_ms, self.network_ms = [], [], []
        self.lost_frames = []          # frame index of every lost frame
        self._fail_run = 0
        self.server_info = {}

    # -- control --
    def connect(self):
        self.server_info = health(self.base, self.key)
        if self.server_info.get("key_required") and not self.key:
            raise CloudError("This cloud server needs an API key - add it in Settings > Cloud")
        return self.server_info

    def cut_internet(self, seconds=10):
        self.outage_until = time.time() + seconds

    @property
    def outage(self):
        return time.time() < self.outage_until

    def close(self):
        try:
            http("POST", self.base + "/api/reset", data=b"", headers=self._headers(),
                 timeout=3, session=self.http)
        except Exception:
            pass

    def _headers(self):
        h = {"X-Session": self.sid, "X-Camera": self.s.camera_name or "Camera 1",
             "X-Conf": str(self.s.confidence), "X-Imgsz": str(int(self.s.image_size)),
             "X-Classes": ",".join(str(c) for c in self.s.classes)}
        if self.key:
            h["X-Key"] = self.key
        return h

    # -- per frame --
    def track(self, frame, index=0):
        """Upload one frame. Returns SimpleBoxes, or None if the frame was lost."""
        t0 = time.perf_counter()
        h, w = frame.shape[:2]
        scale = 1.0
        if self.s.net_upload_width and w > self.s.net_upload_width:
            scale = self.s.net_upload_width / w
            frame = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        ok, enc = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, int(self.s.net_jpeg_quality)])
        if not ok:
            return None
        data = enc.tobytes()
        self.bytes_up += len(data)
        self.sent += 1

        # simulated network: upload time at the chosen bandwidth + extra delay
        bw = float(self.s.net_bandwidth_mbps or 0)
        upload_s = len(data) * 8 / (bw * 1e6) if bw > 0 else 0.0
        delay_s = max(0.0, self.s.net_delay_ms / 1000 * self.rng.uniform(0.8, 1.2))
        if self.outage or self.rng.random() * 100 < self.s.net_loss_pct:
            time.sleep(min(upload_s + delay_s / 2, 1.0))     # time spent before it was lost
            self.lost += 1
            self.lost_frames.append(index)
            return None
        time.sleep(upload_s + delay_s / 2)
        try:
            code, body = http("POST", self.base + "/api/track", data=data,
                              headers={**self._headers(), "Content-Type": "image/jpeg"},
                              timeout=15, session=self.http)
            if code == 401:
                raise CloudError("The cloud server rejected the API key")
            if code != 200:
                raise RuntimeError(f"server error {code}: {body[:120]!r}")
            res = json.loads(body.decode())
        except CloudError:
            raise
        except Exception as e:
            self.failed += 1
            self.lost += 1
            self.lost_frames.append(index)
            self._fail_run += 1
            if self._fail_run in (1, 10):
                self.warn(f"Cloud server did not answer ({type(e).__name__}) - frame lost.")
            if self._fail_run >= 40:
                raise CloudError("Lost the connection to the cloud server (40 frames in a row).")
            return None
        self._fail_run = 0
        time.sleep(delay_s / 2)
        self.bytes_down += len(body)
        total = (time.perf_counter() - t0) * 1000
        srv = float(res.get("infer_ms", 0)) + float(res.get("decode_ms", 0))
        self.roundtrip_ms.append(total)
        self.server_ms.append(srv)
        self.network_ms.append(max(0.0, total - srv))
        return SimpleBoxes(res.get("boxes", []), scale)

    # -- numbers for the UI and report --
    def stats(self):
        def avg(v):
            return round(statistics.mean(v), 1) if v else 0.0

        def p95(v):
            return round(sorted(v)[int(0.95 * (len(v) - 1))], 1) if v else 0.0
        return {
            "server": self.base, "server_device": self.server_info.get("device", "?"),
            "frames_sent": self.sent, "frames_lost": self.lost, "failed": self.failed,
            "lost_pct": round(self.lost / self.sent * 100, 1) if self.sent else 0.0,
            "avg_roundtrip_ms": avg(self.roundtrip_ms), "p95_roundtrip_ms": p95(self.roundtrip_ms),
            "last_roundtrip_ms": round(self.roundtrip_ms[-1], 1) if self.roundtrip_ms else 0.0,
            "avg_server_ms": avg(self.server_ms), "avg_network_ms": avg(self.network_ms),
            "upload_mb": round(self.bytes_up / 1e6, 2), "download_mb": round(self.bytes_down / 1e6, 3),
            "avg_frame_kb": round(self.bytes_up / self.sent / 1024, 1) if self.sent else 0.0,
            "network": {"delay_ms": self.s.net_delay_ms, "loss_pct": self.s.net_loss_pct,
                        "bandwidth_mbps": self.s.net_bandwidth_mbps,
                        "jpeg_quality": self.s.net_jpeg_quality,
                        "upload_width": self.s.net_upload_width},
            "outage": self.outage,
        }


def send_json_lines(base_url, path, key="", progress=None, delay=0.15):
    """Send every message of an edge_payloads.jsonl file to the cloud (/api/ingest).
    Returns (sent, total_bytes)."""
    with open(path, encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    sess = _session()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-Key"] = key
    sent = total = 0
    for i, line in enumerate(lines):
        code, body = http("POST", base_url.rstrip("/") + "/api/ingest", data=line.encode(),
                          headers=headers, timeout=8, session=sess)
        if code != 200:
            raise CloudError(f"Cloud server answered with error {code}")
        sent += 1
        total += len(line.encode())
        if progress:
            progress(i + 1, len(lines))
        time.sleep(delay)                      # so you can watch them arrive
    return sent, total
