"""Smart Traffic Monitor - cloud processing server.

Receives camera frames (JPEG) over HTTP, runs YOLOv8 + ByteTrack on them and returns the
detected vehicles. It also accepts the small JSON summaries that edge cameras send
(hybrid mode) and shows everything live on a web dashboard.

This file has no dependencies on the rest of the app, so the same file runs:
  * on this PC     - started from the app's Cloud page ("built-in server")
  * online         - e.g. a free Hugging Face Space (see the hf_space folder)

    python cloud_server.py --port 8765            then open http://127.0.0.1:8765

API
  GET  /                 live dashboard (web page)
  GET  /api/health       server status
  GET  /api/stats        counters, log, latest edge messages
  GET  /api/last.jpg     last processed frame with boxes
  POST /api/track        body = JPEG frame  ->  {"boxes": [[x1,y1,x2,y2,cls,id,conf], ...]}
  POST /api/ingest       body = JSON edge message (hybrid mode)
  POST /api/reset        forget a camera session
Optional API key: start with --key SECRET (or env STM_API_KEY); clients send X-Key.
"""

import argparse
import json
import os
import sys
import tempfile
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVER_VERSION = "1.0"
APP_ID = "smart-traffic-monitor-cloud"
MAX_SESSIONS = 4
MAX_BODY = 12 * 1024 * 1024

STATE = {
    "started": time.time(), "frames": 0, "bytes_in": 0, "bytes_out": 0, "infer_ms": deque(maxlen=200),
    "ingest": deque(maxlen=60), "ingest_count": 0, "log": deque(maxlen=300), "errors": 0,
    "last_jpg": None, "device": "CPU", "model": "yolov8n.pt", "key": "", "log_file": None,
}
SESSIONS = {}                       # session id -> dict(model, lock, used, frames, camera)
SESS_LOCK = threading.Lock()
_LOG_LOCK = threading.Lock()


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    with _LOG_LOCK:
        STATE["log"].append(line)
        try:
            print(line, flush=True)
        except Exception:
            pass
        if STATE["log_file"]:
            try:
                with open(STATE["log_file"], "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass


# ---------------------------------------------------------------- AI ----
def _tracker_yaml():
    path = os.path.join(tempfile.gettempdir(), f"stm_server_bytetrack_{os.getpid()}.yaml")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write("tracker_type: bytetrack\ntrack_high_thresh: 0.2\ntrack_low_thresh: 0.08\n"
                    "new_track_thresh: 0.3\ntrack_buffer: 60\nmatch_thresh: 0.8\n"
                    "fuse_score: True\n")
    return path


def _device():
    try:
        import torch
        if torch.cuda.is_available():
            return 0, "GPU (" + torch.cuda.get_device_name(0) + ")"
    except Exception:
        pass
    return "cpu", "CPU"


def _no_tracking():
    try:                                    # YOLO library: no anonymous usage statistics
        from ultralytics.utils import SETTINGS
        if SETTINGS.get("sync", True):
            SETTINGS.update({"sync": False})
        from ultralytics.utils import events as _ev
        _ev.events.enabled = False
    except Exception:
        pass


def get_session(sid, camera):
    _no_tracking()
    from ultralytics import YOLO
    with SESS_LOCK:
        s = SESSIONS.get(sid)
        if s is None:
            if len(SESSIONS) >= MAX_SESSIONS:                     # drop the least recently used
                old = min(SESSIONS, key=lambda k: SESSIONS[k]["used"])
                SESSIONS.pop(old, None)
                log(f"Session {old[:8]} closed (too many cameras)")
            s = SESSIONS[sid] = {"model": YOLO(STATE["model"]), "lock": threading.Lock(),
                                 "used": time.time(), "frames": 0, "camera": camera}
            log(f"New camera connected: {camera} (session {sid[:8]})")
        s["used"] = time.time()
        return s


def track_frame(body, headers):
    import cv2
    import numpy as np
    t0 = time.perf_counter()
    img = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("not a JPEG/PNG image")
    t1 = time.perf_counter()
    sid = headers.get("X-Session") or "default"
    camera = headers.get("X-Camera") or "Camera"
    conf = float(headers.get("X-Conf") or 0.1)
    imgsz = int(headers.get("X-Imgsz") or 640)
    classes = [int(c) for c in (headers.get("X-Classes") or "1,2,3,5,7").split(",") if c.strip()]
    sess = get_session(sid, camera)
    dev, _ = _device()
    with sess["lock"]:
        res = sess["model"].track(img, persist=True, conf=conf, imgsz=imgsz, classes=classes,
                                  tracker=_tracker_yaml(), device=dev, max_det=300,
                                  verbose=False)
        sess["frames"] += 1
    t2 = time.perf_counter()
    boxes = []
    b = res[0].boxes
    if b is not None and len(b):
        ids = b.id.tolist() if b.id is not None else [-1] * len(b)
        for xyxy, c, i, cf in zip(b.xyxy.tolist(), b.cls.tolist(), ids, b.conf.tolist()):
            boxes.append([round(v, 1) for v in xyxy] + [int(c), int(i), round(cf, 3)])
    infer_ms = (t2 - t1) * 1000
    STATE["frames"] += 1
    STATE["infer_ms"].append(infer_ms)
    if STATE["frames"] % 3 == 1:                       # keep a preview for the dashboard
        try:
            vis = img.copy()
            for x1, y1, x2, y2, c, i, cf in boxes:
                cv2.rectangle(vis, (int(x1), int(y1)), (int(x2), int(y2)), (1, 179, 245), 2)
                cv2.putText(vis, f"#{i}", (int(x1), int(y1) - 4), cv2.FONT_HERSHEY_SIMPLEX,
                            0.5, (1, 179, 245), 1, cv2.LINE_AA)
            h, w = vis.shape[:2]
            if w > 720:
                vis = cv2.resize(vis, (720, int(h * 720 / w)))
            STATE["last_jpg"] = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes()
        except Exception:
            pass
    if STATE["frames"] % 50 == 0:
        avg = sum(STATE["infer_ms"]) / len(STATE["infer_ms"])
        log(f"{STATE['frames']} frames processed · avg AI time {avg:.0f} ms · "
            f"{STATE['bytes_in'] / 1e6:.1f} MB received")
    return {"ok": True, "boxes": boxes, "infer_ms": round(infer_ms, 1),
            "decode_ms": round((t1 - t0) * 1000, 1), "w": img.shape[1], "h": img.shape[0],
            "server_time": time.time()}


# ------------------------------------------------------------- HTTP ----
class Handler(BaseHTTPRequestHandler):
    server_version = "SmartTrafficCloud/" + SERVER_VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):            # keep the console readable
        pass

    def _send(self, code, data, ctype="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        STATE["bytes_out"] += len(body)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorised(self):
        return not STATE["key"] or self.headers.get("X-Key") == STATE["key"]

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, DASHBOARD.encode(), "text/html; charset=utf-8")
        elif path == "/api/health":
            self._send(200, {"ok": True, "app": APP_ID, "version": SERVER_VERSION,
                             "model": os.path.basename(STATE["model"]), "device": STATE["device"],
                             "uptime_s": round(time.time() - STATE["started"]),
                             "sessions": len(SESSIONS), "key_required": bool(STATE["key"]),
                             "server_time": time.time()})
        elif path == "/api/stats":
            ms = list(STATE["infer_ms"])
            self._send(200, {
                "frames": STATE["frames"], "mb_in": round(STATE["bytes_in"] / 1e6, 2),
                "mb_out": round(STATE["bytes_out"] / 1e6, 2),
                "avg_infer_ms": round(sum(ms) / len(ms), 1) if ms else 0,
                "sessions": [{"camera": s["camera"], "frames": s["frames"],
                              "idle_s": round(time.time() - s["used"])} for s in SESSIONS.values()],
                "ingest_count": STATE["ingest_count"], "ingest": list(STATE["ingest"])[-12:],
                "log": list(STATE["log"])[-40:], "device": STATE["device"],
                "uptime_s": round(time.time() - STATE["started"]), "errors": STATE["errors"]})
        elif path == "/api/last.jpg":
            if STATE["last_jpg"]:
                self._send(200, STATE["last_jpg"], "image/jpeg")
            else:
                self._send(404, {"ok": False, "error": "no frame yet"})
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > MAX_BODY:
            self._send(413, {"ok": False, "error": "frame too large"})
            return
        body = self.rfile.read(n) if n else b""
        STATE["bytes_in"] += len(body)
        if not self._authorised():
            self._send(401, {"ok": False, "error": "wrong or missing API key"})
            return
        try:
            if path == "/api/track":
                self._send(200, track_frame(body, self.headers))
            elif path == "/api/ingest":
                msg = json.loads(body.decode() or "{}")
                msg["received_at"] = time.strftime("%H:%M:%S")
                STATE["ingest"].append(msg)
                STATE["ingest_count"] += 1
                kind = msg.get("type", "message")
                if kind == "alert":
                    ev = msg.get("event", {})
                    log(f"ALERT from {msg.get('camera')}: {ev.get('alert')} - "
                        f"{ev.get('type')} #{ev.get('vehicle_id')} {ev.get('speed_kmh')} km/h")
                else:
                    log(f"Edge {kind} from {msg.get('camera')}: "
                        f"{msg.get('total_crossings', 0)} vehicles, "
                        f"avg {msg.get('avg_speed_kmh', 0)} km/h ({len(body)} bytes)")
                self._send(200, {"ok": True})
            elif path == "/api/reset":
                sid = self.headers.get("X-Session") or "default"
                with SESS_LOCK:
                    if SESSIONS.pop(sid, None):
                        log(f"Camera session {sid[:8]} finished")
                self._send(200, {"ok": True})
            else:
                self._send(404, {"ok": False, "error": "not found"})
        except Exception as e:
            STATE["errors"] += 1
            log(f"Error on {path}: {type(e).__name__}: {e}")
            self._send(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})


DASHBOARD = r"""<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Traffic Monitor - Cloud server</title><style>
*{box-sizing:border-box}body{margin:0;background:#0d0f13;color:#e8eaed;font:14px/1.45 "Segoe UI",system-ui,sans-serif}
header{padding:18px 26px;border-bottom:1px solid #232833;display:flex;align-items:center;gap:14px}
h1{font-size:19px;margin:0}.pill{background:#3a2f0b;color:#f5b301;border-radius:8px;padding:2px 9px;font-size:11px;font-weight:700}
.dot{width:9px;height:9px;border-radius:50%;background:#22c55e;display:inline-block;margin-right:6px}
main{padding:20px 26px;display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.k{background:#151922;border-radius:12px;padding:12px 14px}.k b{display:block;font-size:24px}.k span{color:#8b93a1;font-size:11px;font-weight:700;text-transform:uppercase}
.wide{grid-column:1/-1;display:grid;grid-template-columns:1.2fr 1fr;gap:12px}
.card{background:#151922;border-radius:12px;padding:14px}.card h2{font-size:14px;margin:0 0 10px;color:#c9ced6}
pre{background:#090b0e;border-radius:8px;padding:10px;margin:0;height:300px;overflow:auto;font:12px/1.5 Consolas,monospace;color:#b7f5c4}
img{width:100%;border-radius:8px;background:#090b0e;min-height:200px}
.msg{font:12px Consolas,monospace;border-bottom:1px solid #232833;padding:5px 0;color:#c9ced6}
@media(max-width:800px){.wide{grid-template-columns:1fr}}
</style></head><body>
<header><h1>Smart Traffic Monitor · Cloud server</h1><span class="pill">LIVE</span>
<span style="margin-left:auto;color:#8b93a1"><span class="dot"></span><span id="dev">starting</span></span></header>
<main>
<div class="k"><span>Frames processed</span><b id="frames">0</b></div>
<div class="k"><span>Avg AI time</span><b id="ms">-</b></div>
<div class="k"><span>Data received</span><b id="mbin">0</b></div>
<div class="k"><span>Cameras online</span><b id="sess">0</b></div>
<div class="k"><span>Edge messages</span><b id="ing">0</b></div>
<div class="k"><span>Uptime</span><b id="up">0</b></div>
<div class="wide"><div class="card"><h2>Last frame processed in the cloud</h2><img id="frame" alt="waiting for frames..."></div>
<div class="card"><h2>Server terminal</h2><pre id="log"></pre></div></div>
<div class="wide"><div class="card" style="grid-column:1/-1"><h2>Edge messages received (hybrid mode)</h2><div id="msgs" style="color:#8b93a1">None yet.</div></div></div>
</main><script>
function fmt(s){var m=Math.floor(s/60),h=Math.floor(m/60);return h?h+"h "+(m%60)+"m":m?m+"m "+(s%60)+"s":s+"s"}
async function tick(){try{const r=await fetch("api/stats",{cache:"no-store"});const s=await r.json();
frames.textContent=s.frames.toLocaleString();ms.textContent=s.avg_infer_ms?s.avg_infer_ms+" ms":"-";
mbin.textContent=s.mb_in+" MB";sess.textContent=s.sessions.length;ing.textContent=s.ingest_count;up.textContent=fmt(s.uptime_s);dev.textContent=s.device;
const L=document.getElementById("log");const atEnd=L.scrollTop+L.clientHeight>=L.scrollHeight-5;L.textContent=s.log.join("\n");if(atEnd)L.scrollTop=L.scrollHeight;
if(s.ingest.length){msgs.innerHTML=s.ingest.slice().reverse().map(m=>'<div class="msg">'+m.received_at+'  '+JSON.stringify(m).replace(/</g,"&lt;")+'</div>').join("")}
if(s.frames)frame.src="api/last.jpg?"+Date.now()}catch(e){dev.textContent="offline"}}
tick();setInterval(tick,1000)
</script></body></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser(description="Smart Traffic Monitor cloud server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    ap.add_argument("--weights", default="yolov8n.pt")
    ap.add_argument("--key", default=os.environ.get("STM_API_KEY", ""))
    ap.add_argument("--log", default="")
    a = ap.parse_args(argv)
    STATE["model"], STATE["key"], STATE["log_file"] = a.weights, a.key, a.log or None
    if STATE["log_file"]:
        try:
            open(STATE["log_file"], "w").close()
        except OSError:
            STATE["log_file"] = None
    log(f"Smart Traffic Monitor cloud server {SERVER_VERSION} starting...")
    try:
        httpd = ThreadingHTTPServer((a.host, a.port), Handler)
    except OSError as e:
        log(f"Could not open port {a.port}: {e}")
        sys.exit(2)
    httpd.daemon_threads = True

    def warm():                                   # load the AI once so the first frame is fast
        try:
            import numpy as np
            _no_tracking()
            from ultralytics import YOLO
            _, STATE["device"] = _device()
            YOLO(STATE["model"]).predict(np.zeros((320, 320, 3), np.uint8), verbose=False)
            log(f"AI model ready: {os.path.basename(STATE['model'])} on {STATE['device']}")
        except Exception as e:
            log(f"AI model failed to load: {e}")
    threading.Thread(target=warm, daemon=True).start()
    log(f"Listening on http://{a.host}:{a.port}  (dashboard: open this address in a browser)")
    if STATE["key"]:
        log("API key protection is ON")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        log("Server stopped")


if __name__ == "__main__":
    main()
