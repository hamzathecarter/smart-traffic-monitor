"""Vehicle tracking engine: detection, tracking, direction, speed, alerts,
traffic-study statistics and edge->cloud messages.

    an = TrafficAnalyzer("traffic.mp4", Settings(), warn=print)
    for update in an.run():      # one update per processed frame
        ...
    results = an.finish()        # writes CSV, JSON, charts, heatmap, HTML report

Frame errors never stop the analysis: the frame is skipped and `warn()` is called.
"""

import logging
import os
import statistics
import tempfile
import time
from collections import defaultdict, deque
from dataclasses import dataclass

import cv2
import numpy as np

from .cloud import CloudSync
from .colors import vehicle_color
from .config import (ALERT_COLOR, ANIMALS, CLASS_COLORS, LINE_COLOR, OTHER_CLASSES, OTHER_COLORS,
                     REAL_LENGTH_M, REAL_WIDTH_M, Settings, documents_dir, model_path)

CONGESTION = ["Free flow", "Moderate", "Heavy", "Jammed"]
from .sources import FrameSource, describe_source, is_live, normalise


class VideoError(Exception):
    pass


# ----------------------------------------------------------------------------
class Track:
    """Everything learned about one vehicle while it is on screen."""

    def __init__(self, track_id, vtype):
        self.id = track_id
        self.type_votes = defaultdict(int)
        self.type_votes[vtype] += 1
        self.history = deque()               # (t, x, y, metres_per_px)
        self.first_pos = self.last_pos = None
        self.first_t = self.last_t = None
        self.speeds = []
        self.current_speed = None
        self.crossed = None                  # "Forward" / "Backward"
        self.alerts = set()
        self.color_votes = defaultdict(int)
        self.color_samples = 0
        self.world = None
        self.gate_t = {}                     # calibrated zone: "near"/"far" edge -> time

    @property
    def color(self):
        return max(self.color_votes, key=self.color_votes.get) if self.color_votes else ""

    @property
    def vtype(self):
        return max(self.type_votes, key=self.type_votes.get)

    @property
    def duration(self):
        return 0.0 if self.first_t is None else self.last_t - self.first_t

    def update(self, t, x, y, m_per_px, vtype, s: Settings, world=None):
        """x, y in pixels. world = (x, y) in metres on the road when the camera is calibrated."""
        self.type_votes[vtype] += 1
        if self.first_pos is None:
            self.first_pos, self.first_t = (x, y), t
        self.last_pos, self.last_t = (x, y), t
        if world is not None:          # calibrated: measure in real metres
            x, y, m_per_px = world[0], world[1], 1.0
            self.world = world
        if self.history:          # big jump = tracker swapped IDs -> restart window
            tp, xp, yp, sp = self.history[-1]
            if ((x - xp) ** 2 + (y - yp) ** 2) ** 0.5 * sp > 1.5 + 40 / 3.6 * (t - tp):
                self.history.clear()
        self.history.append((t, x, y, m_per_px))
        while self.history and t - self.history[0][0] > s.speed_window_sec:
            self.history.popleft()
        if len(self.history) >= 3:
            t0, x0, y0, s0 = self.history[0]
            dt = t - t0
            if dt > 0:
                dist = ((x - x0) ** 2 + (y - y0) ** 2) ** 0.5
                kmh = dist * (s0 + m_per_px) / 2 / dt * 3.6 * s.speed_calibration
                if kmh <= s.max_reasonable_kmh:
                    self.current_speed = kmh
                    self.speeds.append(kmh)

    def recent_speed(self, n=15):
        return statistics.median(self.speeds[-n:]) if self.speeds else 0.0

    def avg_speed(self):
        return statistics.median(self.speeds) if self.speeds else 0.0

    def top_speed(self):
        if not self.speeds:
            return 0.0
        s = sorted(self.speeds)
        return s[int(0.9 * (len(s) - 1))]

    def direction(self, s: Settings, frame_size):
        if self.first_pos is None:
            return "Unknown"
        horizontal = s.orientation == "Horizontal"
        axis = 1 if horizontal else 0
        delta = self.last_pos[axis] - self.first_pos[axis]
        span = frame_size[1] if horizontal else frame_size[0]
        if self.avg_speed() < s.stopped_kmh or abs(delta) < s.min_move_frac * span:
            return "Stopped"
        if horizontal:
            return "Forward" if delta < 0 else "Backward"     # up = away from camera
        return "Forward" if delta > 0 else "Backward"         # right = forward


@dataclass
class FrameUpdate:
    frame: np.ndarray
    index: int
    total: int          # 0 for live sources
    stats: dict
    events: list        # new log events since the previous update


@dataclass
class Results:
    output_dir: str
    summary: dict
    files: dict


class _LogForwarder(logging.Handler):
    """Turns ultralytics warnings into toasts.

    'NMS time limit exceeded' is harmless for one image at a time: the boxes for that
    frame are already finished when the warning is printed (it only means the computer
    was busy for a moment). It is counted and explained once instead of repeating."""

    def __init__(self, warn):
        super().__init__(level=logging.WARNING)
        self.warn = warn
        self.nms_slow = 0

    def emit(self, record):
        try:
            import re
            msg = re.sub(r"\x1b\[[0-9;]*m", "", record.getMessage())   # no terminal colour codes
            msg = msg.replace("WARNING", "").replace("ERROR", "").strip(" ⚠️❌:")
            if "NMS time limit" in msg:
                self.nms_slow += 1
                if self.nms_slow == 1:
                    self.warn("Your computer was busy for a moment (slow NMS step). "
                              "Results are not affected.")
                return
            self.warn(msg[:160])
        except Exception:
            pass


# ----------------------------------------------------------------------------
class TrafficAnalyzer:
    def __init__(self, source, settings: Settings | None = None, output_dir=None,
                 warn=None, model=None):
        self.source = normalise(source)
        self.live = is_live(self.source)
        self.name = describe_source(self.source)
        self.s = settings or Settings()
        self.warn = warn or (lambda msg: None)
        self._model = model
        self._stop = False
        self.output_dir = output_dir or default_output_dir(self.source, self.s.output_dir)

        if not self.live:                       # read basic info without starting
            cap = cv2.VideoCapture(self.source)
            if not cap.isOpened():
                raise VideoError(f"Could not open video file {os.path.basename(str(self.source))}")
            self.fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            self.w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            self.h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            self.frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            cap.release()
        else:
            self.fps, self.w, self.h, self.frame_count = 25.0, 0, 0, 0

        self.tracks = {}
        self.crossings = []           # (time_s, vehicle_id, type, direction)
        self.timeline = []
        self.alert_log = []
        self.heat = None
        self.background = None
        self.processed = 0
        self.skipped = 0
        self.t_media = 0.0            # seconds of video analysed
        self.elapsed = 0.0
        self.device_name = "CPU"
        self._events = []
        self.cloud = None
        self.remote = None            # CloudProcessor when processing == "Cloud"
        self.mode = self.s.processing if self.s.processing in ("Edge", "Cloud", "Hybrid") else "Edge"
        self.infer_ms = []            # edge: AI time per frame
        self.nms_slow = 0
        self.others = {}              # people / animals: id -> {"type", "first_t", "last_t"}
        self.congestion = 0           # index into CONGESTION (live)
        self.congestion_log = []      # (t, level) once per second
        self._frame = None
        self.occupied_frames = 0      # frames in which a vehicle covers the counting line
        self.H = None                 # pixel -> metres (camera calibration)
        self.cal = None
        self.traj = None              # TrajectoryWriter: every box of every frame (virtual recount)
        self.camera_moves = []        # (t, shift_px) when the camera view moved
        self._ref_gray = None
        self.start_frame = int(getattr(self.s, "_resume_frame", 0) or 0)
        self.id_offset = int(getattr(self.s, "_resume_id_offset", 0) or 0)

    # -- public ---------------------------------------------------------------
    def stop(self):
        self._stop = True

    @property
    def total_to_process(self):
        if self.live:
            return 0
        n = self.frame_count
        if self.s.max_frames:
            n = min(n, self.s.max_frames)
        return n

    def run(self):
        """Generator yielding a FrameUpdate per processed frame."""
        os.makedirs(self.output_dir, exist_ok=True)
        forwarder = _LogForwarder(self.warn)
        ul_logger = logging.getLogger("ultralytics")
        ul_logger.addHandler(forwarder)
        model = device = half = None
        if self.mode == "Cloud":
            from .cloud_client import CloudProcessor
            self.remote = CloudProcessor(self.s, warn=self.warn)
            try:
                info = self.remote.connect()
            except Exception as e:
                ul_logger.removeHandler(forwarder)
                raise VideoError(str(e))
            self.device_name = "Cloud · " + str(info.get("device", "server"))
            self._events.append(("info", 0.0, f"Connected to cloud server {self.remote.base}"))
        else:
            model, device, half = self._load_model()

        try:
            src = FrameSource(self.source, warn=self.warn)
        except Exception as e:
            ul_logger.removeHandler(forwarder)
            raise VideoError(str(e))
        self.w, self.h, self.fps = src.width, src.height, src.fps
        self.heat = np.zeros((self.h // 8 + 1, self.w // 8 + 1), np.float32)
        self._setup_calibration()
        sync_url = self.s.cloud_url
        if self.mode == "Hybrid" and not sync_url:
            sync_url = self.s.server_url() + "/api/ingest"
        self.cloud = CloudSync(self.output_dir, self.s.camera_name, sync_url, self.warn,
                               key=self.s.cloud_api_key if self.mode == "Hybrid" else "")

        stride = 1 if self.live else max(1, int(self.s.frame_stride))
        tracker_cfg = self._tracker_config(stride)
        horizontal = self.s.orientation == "Horizontal"
        line = int((self.h if horizontal else self.w) * self.s.line_position)
        class_ids = list(self.s.classes) or list(range(80))
        if self.s.detect_people_animals:
            class_ids += [c for c in OTHER_CLASSES if c not in class_ids]

        track_args = dict(persist=True, classes=class_ids, conf=self.s.confidence,
                          imgsz=int(self.s.image_size), tracker=tracker_cfg, device=device,
                          max_det=300, verbose=False)
        if half:
            track_args["half"] = True
        if model is not None:            # warm-up: the first inference is slow otherwise
            try:
                model.track(np.zeros((self.h, self.w, 3), np.uint8), **track_args)  # loads once
            except Exception as e:
                if "OpenVINO" in self.device_name or "DirectML" in self.device_name:
                    from ultralytics import YOLO           # GPU engine failed -> plain CPU
                    self.warn(f"{self.device_name} could not start ({type(e).__name__}) - "
                              "using the normal CPU mode.")
                    model = YOLO(model_path(self.s.model_size, self.s.ai_model))
                    device, self.device_name = "cpu", "CPU"
                    track_args["device"] = "cpu"
            if "DirectML" in self.device_name:
                from . import accel
                if accel.dml_in_use(model) is False:
                    self.warn("The graphics card could not be used - running on the CPU.")
                    self.device_name = "CPU (graphics card not available)"
            self._events.append(("info", 0.0, f"AI running on: {self.device_name}"))

        from .trajectories import TrajectoryWriter
        self.traj = TrajectoryWriter(self.output_dir, self, append=self.start_frame > 0)
        if self.start_frame and not self.live:
            src.skip(self.start_frame)
        writer = None
        if self.s.save_video:
            out_fps = self.fps / stride if not self.live else min(self.fps, 15.0)
            k = min(1.0, 1280 / max(1, max(self.w, self.h)))     # smaller file, less CPU
            self._vid_size = (int(self.w * k) // 2 * 2, int(self.h * k) // 2 * 2)
            name = "annotated_video.mp4" if not self.start_frame else "annotated_video_part2.mp4"
            writer = cv2.VideoWriter(os.path.join(self.output_dir, name),
                                     cv2.VideoWriter_fourcc(*"mp4v"), out_fps, self._vid_size)

        total = self.total_to_process
        idx, consecutive_errors = self.start_frame, 0
        t_start = time.perf_counter()
        last_sync, last_crossings, last_alerts = 0.0, 0, 0
        try:
            while not self._stop:
                if self.s.max_frames and idx - self.start_frame >= self.s.max_frames:
                    break
                ok, frame = src.read()
                if not ok or frame is None:
                    if self.live:
                        self.warn("No picture from camera/stream - stopping.")
                    break
                t = (time.perf_counter() - t_start) if self.live else idx / self.fps
                if self.background is None:
                    self.background = frame.copy()

                try:
                    if self.remote is not None:
                        boxes = self.remote.track(frame, idx)
                    else:
                        t_ai = time.perf_counter()
                        results = model.track(frame, **track_args)
                        self.infer_ms.append((time.perf_counter() - t_ai) * 1000)
                        boxes = results[0].boxes
                    consecutive_errors = 0
                except Exception as e:
                    if type(e).__name__ == "CloudError":
                        raise VideoError(str(e))
                    self.skipped += 1
                    consecutive_errors += 1
                    self.warn(f"Frame {idx} skipped: {str(e)[:120]}")
                    if consecutive_errors >= 50:
                        self.warn("Too many errors in a row - finishing with results so far.")
                        break
                    boxes = None

                self._frame = frame
                self._frame_idx = idx
                if idx % 30 == 0:
                    self._check_camera(frame, t)
                now = self._update_tracks(boxes, t, line, horizontal)
                self.timeline.append((t, len(now)))
                try:
                    self._draw(frame, now, line, horizontal, t)
                except Exception:
                    pass
                if writer is not None:
                    writer.write(frame if self._vid_size == (self.w, self.h) else
                                 cv2.resize(frame, self._vid_size, interpolation=cv2.INTER_AREA))

                # edge -> cloud messages
                if t - last_sync >= self.s.sync_interval_sec:
                    self._publish_summary(t, last_crossings)
                    last_sync, last_crossings = t, len(self.crossings)
                while last_alerts < len(self.alert_log):
                    self.cloud.publish("alert", {"event": self.alert_log[last_alerts]})
                    last_alerts += 1

                self.processed += 1
                self.t_media = t
                self.elapsed = time.perf_counter() - t_start
                events, self._events = self._events, []
                yield FrameUpdate(frame, idx, total, self.live_stats(len(now)), events)

                idx += stride
                if stride > 1:
                    src.skip(stride - 1)
        finally:
            src.release()
            if self.traj is not None:
                self.traj.close(last_frame=idx)
            if writer is not None:
                writer.release()
            ul_logger.removeHandler(forwarder)
            self.nms_slow = forwarder.nms_slow
            if self.remote is not None:
                self.remote.close()
            try:
                self._publish_summary(self.t_media, last_crossings, final=True)
                self.cloud.close()
            except Exception:
                pass

    def finish(self):
        from . import reporting
        summary = self.summary()
        files = reporting.save_all(self, summary)
        return Results(self.output_dir, summary, files)

    # -- statistics -----------------------------------------------------------
    def vehicles(self):
        return [tr for tr in self.tracks.values() if tr.duration >= self.s.min_track_sec]

    def _dir(self, tr):
        return tr.direction(self.s, (self.w, self.h))

    def live_stats(self, on_screen=0):
        vehicles = self.vehicles()
        moving = [v.avg_speed() for v in vehicles if self._dir(v) in ("Forward", "Backward")]
        fwd = sum(1 for c in self.crossings if c[3] == "Forward")
        bwd = len(self.crossings) - fwd
        dur_h = max(self.t_media, 1e-6) / 3600
        return {
            "time_s": self.t_media,
            "on_screen": on_screen,
            "tracked": len(vehicles),
            "forward": fwd,
            "backward": bwd,
            "flow_vph": len(self.crossings) / dur_h if self.t_media > 5 else 0.0,
            "avg_speed": statistics.mean(moving) if moving else 0.0,
            "alerts": len(self.alert_log),
            "proc_fps": self.processed / self.elapsed if self.elapsed else 0.0,
            "skipped": self.skipped,
            "device": self.device_name,
            "cloud_msgs": self.cloud.sent if self.cloud else 0,
            "mode": self.mode,
            "net": self.remote.stats() if self.remote is not None else None,
            "ai_ms": statistics.mean(self.infer_ms[-30:]) if self.infer_ms else 0.0,
            "pedestrians": self.count_others()[0],
            "animals": sum(self.count_others()[1].values()),
            "by_type": self.crossed_by_type(),
            "congestion": CONGESTION[self.congestion],
            "colors": self.color_counts(),
        }

    def count_others(self):
        """(pedestrians, {animal: n}) seen long enough to be real."""
        people, animals = 0, defaultdict(int)
        for o in self.others.values():
            if o["last_t"] - o["first_t"] < self.s.min_track_sec:
                continue
            if o["type"] == "person":
                people += 1
            else:
                animals[o["type"]] += 1
        return people, dict(animals)

    def crossed_by_type(self):
        d = defaultdict(int)
        for _, _, vt, _ in self.crossings:
            d[vt] += 1
        return dict(sorted(d.items(), key=lambda kv: -kv[1]))

    def color_counts(self):
        d = defaultdict(int)
        for v in self.vehicles():
            if v.color:
                d[v.color] += 1
        return dict(sorted(d.items(), key=lambda kv: -kv[1]))

    def summary(self):
        from .traffic_study import traffic_study
        vehicles = self.vehicles()
        duration = self.t_media
        by_type = {}
        for v in vehicles:
            d = by_type.setdefault(v.vtype, {"total": 0, "Forward": 0, "Backward": 0,
                                             "Stopped": 0, "_sp": []})
            direction = self._dir(v)
            d["total"] += 1
            d[direction] = d.get(direction, 0) + 1
            if direction in ("Forward", "Backward"):
                d["_sp"].append(v.avg_speed())
        for d in by_type.values():
            sp = d.pop("_sp")
            d["avg_speed_kmh"] = round(statistics.mean(sp), 1) if sp else 0.0
            d["max_speed_kmh"] = round(max(sp), 1) if sp else 0.0
        by_type = dict(sorted(by_type.items(), key=lambda kv: -kv[1]["total"]))
        moving = [v.avg_speed() for v in vehicles if self._dir(v) in ("Forward", "Backward")]
        by_dir = defaultdict(int)
        for d in by_type.values():
            for k in ("Forward", "Backward", "Stopped"):
                by_dir[k] += d.get(k, 0)
        cross = {"Forward": defaultdict(int), "Backward": defaultdict(int)}
        for _, _, vt, dr in self.crossings:
            cross[dr][vt] += 1
        return {
            "source": self.name,
            "live": self.live,
            "road_name": self.s.road_name,
            "created": time.strftime("%Y-%m-%d %H:%M"),
            "video_duration_s": round(duration, 1),
            "frames_processed": self.processed,
            "frames_skipped": self.skipped,
            "total_vehicles": len(vehicles),
            "vehicles_per_minute": round(len(vehicles) / duration * 60, 1) if duration else 0.0,
            "avg_speed_all_kmh": round(statistics.mean(moving), 1) if moving else 0.0,
            "by_direction": dict(by_dir),
            "by_type": by_type,
            "line_crossings": {k: dict(v) for k, v in cross.items()},
            "alerts": {
                "overspeed": sum(1 for a in self.alert_log if a["alert"] == "OVERSPEED"),
                "wrong_way": sum(1 for a in self.alert_log if a["alert"] == "WRONG WAY"),
                "animal": sum(1 for a in self.alert_log if a["alert"] == "ANIMAL ON ROAD"),
            },
            "traffic_study": traffic_study(self, vehicles, duration),
            "camera_moves": self.camera_moves,
            "resumed_from_s": round(self.start_frame / max(1.0, self.fps), 1) if self.start_frame else None,
            "app_version": __import__("smart_traffic").__version__,
            "people_animals": {"pedestrians": self.count_others()[0],
                               "animals": self.count_others()[1]},
            "colors": self.color_counts(),
            "congestion": {"worst": CONGESTION[max((c for _, c in self.congestion_log), default=0)],
                           "most_common": CONGESTION[statistics.mode([c for _, c in self.congestion_log])]
                           if self.congestion_log else CONGESTION[0]},
            "edge_cloud": {"messages": self.cloud.sent if self.cloud else 0,
                           "bytes": self.cloud.bytes if self.cloud else 0,
                           "delivered": self.cloud.delivered if self.cloud else 0,
                           "cloud_url_set": bool(self.cloud and self.cloud.url)},
            "processing": self.processing_stats(),
            "settings": {"speed_limit_kmh": self.s.speed_limit_kmh,
                         "wrong_way_direction": self.s.wrong_way,
                         "orientation": self.s.orientation,
                         "model": self.s.model_size, "device": self.device_name,
                         "lanes": self.s.lanes, "lane_capacity": self.s.lane_capacity},
        }

    def processing_stats(self):
        """Where the AI ran and what it cost in time and data."""
        d = {"mode": self.mode, "frames": self.processed,
             "proc_fps": round(self.processed / self.elapsed, 2) if self.elapsed else 0.0,
             "wall_time_s": round(self.elapsed, 1), "nms_slow_events": self.nms_slow,
             "json_bytes": self.cloud.bytes if self.cloud else 0,
             "json_messages": self.cloud.sent if self.cloud else 0}
        if self.remote is not None:
            d.update(self.remote.stats())
            d["ms_per_frame"] = d["avg_roundtrip_ms"]
            d["data_up_mb"] = d["upload_mb"]
        else:
            ms = self.infer_ms
            d.update({"avg_ai_ms": round(statistics.mean(ms), 1) if ms else 0.0,
                      "ms_per_frame": round(statistics.mean(ms), 1) if ms else 0.0,
                      "frames_lost": 0, "lost_pct": 0.0,
                      "data_up_mb": round((self.cloud.bytes if self.cloud else 0) / 1e6, 4)})
        return d

    # -- internals ------------------------------------------------------------
    def _load_model(self):
        """Pick the fastest engine (NVIDIA/AMD DirectML, Intel OpenVINO, CPU) and load the model.
        Returns (model, device, half). Falls back to plain CPU if anything goes wrong."""
        from . import accel, disable_tracking
        disable_tracking()
        engine, device, label = accel.resolve(self.s.device)
        if self.s.device not in ("Auto", "CPU") and label.split(" ")[0] == "CPU":
            self.warn(f"{self.s.device} not found on this computer - using the CPU.")
        if self._model is not None:
            self.device_name = label if engine == "torch" else "CPU"
            return self._model, (device if engine == "torch" else "cpu"), engine == "torch" and device == 0
        try:
            model, device, label, half = accel.load(
                self.s.device, self.s.model_size, self.s.ai_model,
                progress=lambda m: self._events.append(("info", 0.0, m)))
            self.device_name = label
            return model, device, half
        except Exception as e:
            from ultralytics import YOLO
            self.warn(f"Could not load the {self.s.ai_model} {self.s.model_size} model ({e}). "
                      "Using the standard model instead.")
            self.device_name = "CPU"
            return YOLO(model_path("Fast", "YOLOv8")), "cpu", False

    def _tracker_config(self, stride):
        fps = self.fps / stride
        cfg = (
            "tracker_type: bytetrack\n"
            "track_high_thresh: 0.2\n"
            "track_low_thresh: 0.08\n"
            "new_track_thresh: 0.3\n"
            f"track_buffer: {max(30, int(self.s.track_memory_sec * fps))}\n"
            "match_thresh: 0.8\n"
            "fuse_score: True\n"
        )
        path = os.path.join(tempfile.gettempdir(), f"stm_bytetrack_{os.getpid()}.yaml")
        with open(path, "w") as f:
            f.write(cfg)
        return path

    def _update_tracks(self, boxes, t, line, horizontal):
        now = []
        if boxes is None or boxes.id is None:
            return now
        sizes = REAL_WIDTH_M if horizontal else REAL_LENGTH_M
        confs = boxes.conf.tolist() if getattr(boxes, "conf", None) is not None else None
        for k, (xyxy, cls_id, tid) in enumerate(zip(boxes.xyxy.tolist(), boxes.cls.tolist(),
                                                    boxes.id.tolist())):
            vtype = self.s.classes.get(int(cls_id))
            x1, y1, x2, y2 = map(int, xyxy)
            tid = int(tid) + self.id_offset
            if self.traj is not None:
                self.traj.add(getattr(self, "_frame_idx", 0), t, tid,
                              vtype or OTHER_CLASSES.get(int(cls_id), "other"),
                              confs[k] if confs else 0.0, x1, y1, x2, y2)
            if vtype is None:
                other = OTHER_CLASSES.get(int(cls_id))
                if other and self.s.detect_people_animals:
                    self._update_other(int(tid), other, t, (x1, y1, x2, y2))
                continue
            if (x2 - x1) < self.s.min_box_frac * self.w:
                continue
            cx, cy = (x1 + x2) / 2.0, float(y2)              # bottom-centre = road contact
            m_per_px = sizes.get(vtype, 1.8) / max(x2 - x1, 1)
            tid = int(tid)
            tr = self.tracks.get(tid)
            if tr is None:
                tr = self.tracks[tid] = Track(tid, vtype)
            prev = tr.last_pos
            world = self._to_world(cx, cy) if self.H is not None else None
            prev_world = tr.world
            tr.update(t, cx, cy, m_per_px, vtype, self.s, world=world)
            if world is not None and prev_world is not None:   # travel time across the area
                for edge, val in (("near", 0.0), ("far", self.cal["length_m"])):
                    if edge not in tr.gate_t and (prev_world[1] - val) * (world[1] - val) < 0:
                        tr.gate_t[edge] = t

            if tr.current_speed is not None and tr.current_speed > self.s.stopped_kmh:
                hy = min(int(cy) // 8, self.heat.shape[0] - 1)
                hx = min(int(cx) // 8, self.heat.shape[1] - 1)
                self.heat[hy, hx] += 1

            if prev is not None and tr.crossed is None:
                p, c = (prev[1], cy) if horizontal else (prev[0], cx)
                crossed = None
                if p >= line > c:
                    crossed = "Forward" if horizontal else "Backward"
                elif p < line <= c:
                    crossed = "Backward" if horizontal else "Forward"
                if crossed:
                    tr.crossed = crossed
                    self.crossings.append((round(t, 2), tr.id, tr.vtype, crossed))
                    self._events.append(("cross", t, f"#{tr.id} {tr.vtype} crossed "
                                                     f"{crossed.lower()}"))
            if self.s.detect_colors and self._frame is not None and tr.color_samples < 7 \
                    and self.processed % 4 == tid % 4:
                try:
                    c = vehicle_color(self._frame, (x1, y1, x2, y2))
                    if c:
                        tr.color_votes[c] += 1
                        tr.color_samples += 1
                except Exception:
                    pass
            self._check_alerts(tr, t)
            now.append((tr, (x1, y1, x2, y2)))
        self._update_congestion(now, t)
        for _, (x1, y1, x2, y2) in now:          # occupancy of the counting line
            if (y1 <= line <= y2) if horizontal else (x1 <= line <= x2):
                self.occupied_frames += 1
                break
        return now

    def _check_camera(self, frame, t):
        """Detect a moved / shaken camera: compare the view with the first frame."""
        g = cv2.cvtColor(cv2.resize(frame, (320, int(320 * self.h / max(1, self.w)))),
                         cv2.COLOR_BGR2GRAY).astype(np.float32)
        if self._ref_gray is None:
            self._ref_gray = g
            return
        try:
            (dx, dy), resp = cv2.phaseCorrelate(self._ref_gray, g)
        except Exception:
            return
        shift = (dx * dx + dy * dy) ** 0.5 * self.w / 320
        if shift > 0.03 * self.w and resp > 0.05:
            if not self.camera_moves or t - self.camera_moves[-1][0] > 10:
                self.camera_moves.append((round(t, 1), round(shift, 1)))
                self._events.append(("alert", t, f"Camera moved by ~{shift:.0f} px - counting "
                                                  "lines and calibration may be off after this."))
            self._ref_gray = g

    def _setup_calibration(self):
        from .calibration import homography
        try:
            self.H, self.cal = homography(self.s.calibration, self.w, self.h)
        except Exception as e:
            self.H = self.cal = None
            if self.s.calibration.get("enabled"):
                self.warn(f"Camera calibration ignored: {e}")
        if self.H is not None:
            self._events.append(("info", 0.0, f"Calibrated camera: speeds in real metres "
                                              f"({self.cal['width_m']} x {self.cal['length_m']} m area)"))

    def _to_world(self, x, y):
        p = self.H @ np.array([x, y, 1.0])
        return (float(p[0] / p[2]), float(p[1] / p[2])) if abs(p[2]) > 1e-9 else None

    def _update_other(self, tid, kind, t, box):
        o = self.others.get(tid)
        if o is None:
            o = self.others[tid] = {"type": kind, "first_t": t, "last_t": t, "alerted": False}
        o["last_t"], o["box"], o["seen_t"] = t, box, t
        if kind in ANIMALS and not o["alerted"] and t - o["first_t"] >= 1.0:
            o["alerted"] = True
            a = {"time_s": round(t, 2), "vehicle_id": tid, "type": kind, "alert": "ANIMAL ON ROAD",
                 "speed_kmh": 0.0, "direction": ""}
            self.alert_log.append(a)
            self._events.append(("alert", t, f"Animal on the road: {kind} #{tid}"))

    def _update_congestion(self, now, t):
        moving = [tr.recent_speed() for tr, _ in now if tr.duration >= self.s.min_track_sec]
        n = len(now)
        speed = statistics.median(moving) if moving else 99.0
        if n >= 10 and speed < 5:
            level = 3
        elif n >= 7 and speed < 15:
            level = 2
        elif n >= 4 and speed < 30:
            level = 1
        else:
            level = 0
        # smooth: move one step at a time so the label does not flicker
        if level > self.congestion:
            self.congestion += 1 if t - getattr(self, "_cong_t", -9) > 2 else 0
        elif level < self.congestion:
            self.congestion -= 1 if t - getattr(self, "_cong_t", -9) > 2 else 0
        if not self.congestion_log or t - self.congestion_log[-1][0] >= 1.0:
            self.congestion_log.append((t, self.congestion))
            self._cong_t = t

    def _check_alerts(self, tr, t):
        if tr.duration < self.s.min_track_sec:
            return
        speed = tr.recent_speed()
        if "OVERSPEED" not in tr.alerts and self.s.speed_limit_kmh > 0 \
                and speed > self.s.speed_limit_kmh and len(tr.speeds) >= 10:
            tr.alerts.add("OVERSPEED")
            self._log_alert(tr, t, "OVERSPEED", speed)
        if "WRONG WAY" not in tr.alerts and self.s.wrong_way in ("Forward", "Backward") \
                and self._dir(tr) == self.s.wrong_way and tr.duration >= 1.0:
            tr.alerts.add("WRONG WAY")
            self._log_alert(tr, t, "WRONG WAY", speed)

    def _log_alert(self, tr, t, kind, speed):
        a = {"time_s": round(t, 2), "vehicle_id": tr.id, "type": tr.vtype, "alert": kind,
             "speed_kmh": round(speed, 1), "direction": self._dir(tr)}
        self.alert_log.append(a)
        self._events.append(("alert", t, f"{kind.title()}: #{tr.id} {tr.vtype} "
                                         f"{speed:.0f} km/h"))

    def _publish_summary(self, t, since_index, final=False):
        if not self.cloud:
            return
        new = self.crossings[since_index:]
        counts = defaultdict(lambda: {"Forward": 0, "Backward": 0})
        for _, _, vt, dr in new:
            counts[vt][dr] += 1
        moving = [v.avg_speed() for v in self.vehicles()
                  if self._dir(v) in ("Forward", "Backward")]
        self.cloud.publish("final_summary" if final else "summary", {
            "video_time_s": round(t, 1),
            "new_crossings": dict(counts),
            "total_crossings": len(self.crossings),
            "avg_speed_kmh": round(statistics.mean(moving), 1) if moving else 0.0,
            "alerts_total": len(self.alert_log),
        })

    def _draw(self, frame, now, line, horizontal, t):
        k = max(self.w, self.h) / 1920.0
        fs, th = 0.62 * k + 0.12, max(1, int(round(2 * k)))
        lw = max(2, int(3 * k))
        if horizontal:
            cv2.line(frame, (0, line), (self.w, line), LINE_COLOR, lw)
        else:
            cv2.line(frame, (line, 0), (line, self.h), LINE_COLOR, lw)

        for tr, (x1, y1, x2, y2) in now:
            alert = bool(tr.alerts)
            color = ALERT_COLOR if alert else CLASS_COLORS.get(tr.vtype, (255, 255, 255))
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, lw)
            speed = f" {tr.current_speed:.0f}km/h" if tr.current_speed is not None else ""
            arrow = {"Forward": " FWD", "Backward": " BWD"}.get(self._dir(tr), "")
            col = f" {tr.color}" if tr.color else ""
            label = f"{tr.vtype} #{tr.id}{col}{speed}{arrow}"
            if alert:
                label += "  " + " + ".join(sorted(tr.alerts))
            (tw, tht), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, th)
            pad = int(6 * k) + 2
            cv2.rectangle(frame, (x1, max(0, y1 - tht - 2 * pad)), (x1 + tw + 2 * pad, y1),
                          color, -1)
            cv2.putText(frame, label, (x1 + pad, y1 - pad), cv2.FONT_HERSHEY_SIMPLEX, fs,
                        (255, 255, 255) if alert else (15, 15, 15), th, cv2.LINE_AA)

        for oid, o in self.others.items():
            if o.get("seen_t") != t:
                continue
            ox1, oy1, ox2, oy2 = o["box"]
            oc = OTHER_COLORS["person" if o["type"] == "person" else "animal"]
            cv2.rectangle(frame, (ox1, oy1), (ox2, oy2), oc, max(1, lw - 1))
            cv2.putText(frame, f"{o['type']} #{oid}", (ox1, max(12, oy1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, fs * 0.9, oc, th, cv2.LINE_AA)
        fwd = sum(1 for c in self.crossings if c[3] == "Forward")
        bwd = len(self.crossings) - fwd
        head = f"{self.name}   {_clock(t)}   FWD {fwd}   BWD {bwd}"
        if self.alert_log:
            head += f"   ALERTS {len(self.alert_log)}"
        hfs = 0.7 * k + 0.15
        (tw, tht), _ = cv2.getTextSize(head, cv2.FONT_HERSHEY_SIMPLEX, hfs, th)
        pad = int(12 * k) + 4
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, 0), (tw + 2 * pad, tht + 2 * pad), (20, 20, 20), -1)
        cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)
        cv2.putText(frame, head, (pad, tht + pad), cv2.FONT_HERSHEY_SIMPLEX, hfs,
                    (255, 255, 255), th, cv2.LINE_AA)


def _clock(t):
    m, s = divmod(int(t), 60)
    h, m = divmod(m, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def default_output_dir(source, preferred=""):
    stamp = time.strftime("%Y%m%d_%H%M%S")
    if is_live(normalise(source)):
        folder = preferred or documents_dir()
        base = "camera" if str(source).isdigit() else "stream"
    else:
        folder = preferred or os.path.dirname(os.path.abspath(str(source)))
        base = os.path.splitext(os.path.basename(str(source)))[0]
    return os.path.join(folder, f"results_{base}_{stamp}")


def first_frame(source):
    cap = cv2.VideoCapture(normalise(source))
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise VideoError(f"Could not read video {describe_source(source)}")
    return frame
