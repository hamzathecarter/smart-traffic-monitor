"""Settings shared by the desktop app and the command-line tool."""

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields

# COCO class IDs that YOLOv8 detects -> our vehicle names
VEHICLE_CLASSES = {
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}

# People and animals (counted separately - they are not part of the vehicle traffic study)
OTHER_CLASSES = {0: "person", 15: "cat", 16: "dog", 17: "horse", 18: "sheep", 19: "cow"}
ANIMALS = {"cat", "dog", "horse", "sheep", "cow"}

# Typical real-world size of each vehicle in metres.
# Camera looking ALONG the road (traffic moves up/down): box width ~ vehicle width.
# Camera looking ACROSS the road (traffic moves left/right): box width ~ vehicle length.
REAL_WIDTH_M = {"bicycle": 0.6, "car": 1.8, "motorcycle": 0.8, "bus": 2.5, "truck": 2.4,
                "rickshaw": 1.4, "qingqi": 1.3}
REAL_LENGTH_M = {"bicycle": 1.7, "car": 4.5, "motorcycle": 2.0, "bus": 11.0, "truck": 8.0,
                 "rickshaw": 2.6, "qingqi": 2.8}

# Passenger Car Unit factors (typical values for mixed urban traffic in South Asia)
DEFAULT_PCU = {"car": 1.0, "motorcycle": 0.5, "bicycle": 0.5, "bus": 3.0, "truck": 3.0,
               "rickshaw": 1.0, "qingqi": 1.0}

# BGR colours used when drawing each vehicle type
CLASS_COLORS = {
    "bicycle": (230, 200, 60),
    "car": (90, 210, 120),
    "motorcycle": (40, 170, 255),
    "bus": (230, 110, 230),
    "truck": (90, 120, 250),
}
OTHER_COLORS = {"person": (255, 200, 120), "animal": (60, 200, 255)}
ALERT_COLOR = (60, 60, 240)
LINE_COLOR = (1, 179, 245)          # amber (BGR)

SETTINGS_VERSION = 3                # bump to migrate old saved settings

MODEL_SIZES = {"Fast": "yolov8n.pt", "Balanced": "yolov8s.pt", "Accurate": "yolov8m.pt"}
MODEL_FAMILIES = {"YOLOv8": "yolov8", "YOLO11": "yolo11"}
_SIZE_LETTER = {"Fast": "n", "Balanced": "s", "Accurate": "m"}


def model_file(size="Fast", family="YOLOv8"):
    """'Fast', 'YOLO11' -> 'yolo11n.pt'"""
    return f"{MODEL_FAMILIES.get(family, 'yolov8')}{_SIZE_LETTER.get(size, 'n')}.pt"


@dataclass
class Settings:
    """All tunable options. The GUI edits and saves an instance of this."""

    # detection
    model_size: str = "Fast"            # Fast / Balanced / Accurate
    confidence: float = 0.10            # ByteTrack works best with low-confidence input
    image_size: int = 960               # 640 = faster, 960/1280 = finds small, far vehicles
    device: str = "Auto"                # Auto / CPU / Intel GPU / Intel NPU / NVIDIA GPU / AMD GPU
    ai_model: str = "YOLOv8"            # YOLOv8 (classic) / YOLO11 (newer, a bit more accurate)
    detect_people_animals: bool = True  # also count pedestrians and animals
    detect_colors: bool = True          # name the colour of each vehicle
    classes: dict = field(default_factory=lambda: dict(VEHICLE_CLASSES))

    # counting & alerts
    orientation: str = "Horizontal"     # Horizontal line (traffic moves up/down) or Vertical
    line_position: float = 0.55         # fraction of frame height (or width)
    speed_limit_kmh: float = 60.0       # 0 = off
    wrong_way: str = "Off"              # Off / Forward / Backward
    speed_calibration: float = 1.0

    # camera calibration: 4 road points (fractions of the frame) forming a real rectangle
    # near-left, near-right, far-right, far-left; width across the road, length along it
    calibration: dict = field(default_factory=dict)

    # traffic study (civil engineering)
    road_name: str = ""
    lanes: int = 4                      # total lanes on the counted section
    lane_capacity: int = 1200           # PCU per hour per lane
    pcu: dict = field(default_factory=lambda: dict(DEFAULT_PCU))

    # where the AI runs: Edge (this device), Cloud (frames uploaded to a server),
    # Hybrid (AI on this device + small JSON summaries sent to the cloud server)
    processing: str = "Edge"
    cloud_server: str = "Built-in"      # Built-in (this PC) / Online / Custom
    cloud_server_url: str = ""          # Online / Custom server address
    cloud_api_key: str = ""
    server_port: int = 8765
    show_server_console: bool = False

    # simulated internet between the camera and the cloud
    net_delay_ms: float = 80.0          # extra round-trip delay
    net_loss_pct: float = 2.0           # frames lost on the way
    net_bandwidth_mbps: float = 10.0    # upload speed (0 = unlimited)
    net_jpeg_quality: int = 80
    net_upload_width: int = 960         # frames are resized to this width (0 = full size)
    compare_seconds: float = 20.0       # length of the Edge vs Cloud comparison

    # edge -> cloud sync
    camera_name: str = "Camera 1"
    cloud_url: str = ""                 # POST JSON here ("" = only save locally)
    sync_interval_sec: float = 10.0     # send a summary every N seconds

    # updates
    auto_update_check: bool = True      # look for a newer version on GitHub at start

    # performance & output
    frame_stride: int = 1               # process every Nth frame of a video file
    max_frames: int | None = None
    save_video: bool = True
    open_when_done: bool = False
    alert_sound: bool = False           # beep when an alert happens
    output_dir: str = ""                # "" = next to the video

    # advanced
    min_track_sec: float = 0.7
    min_box_frac: float = 0.012         # ignore boxes narrower than this part of the frame
    track_memory_sec: float = 2.0
    speed_window_sec: float = 0.5
    stopped_kmh: float = 3.0
    min_move_frac: float = 0.013
    max_reasonable_kmh: float = 160.0
    settings_version: int = SETTINGS_VERSION

    # -- persistence --------------------------------------------------------
    def to_json(self):
        d = asdict(self)
        d["classes"] = {str(k): v for k, v in self.classes.items()}
        return d

    @classmethod
    def from_json(cls, d):
        s = cls()
        names = {f.name for f in fields(cls)}
        for k, v in (d or {}).items():
            if k in names:
                setattr(s, k, v)
        if isinstance(s.classes, dict):
            s.classes = {int(k): v for k, v in s.classes.items()}
        s.pcu = {**DEFAULT_PCU, **(s.pcu or {})}
        if int((d or {}).get("settings_version", 1)) < 2:
            s.min_box_frac = 0.012          # v0.3 ignored small/far vehicles
            if int(s.image_size) == 640:    # v0.3 default missed far vehicles
                s.image_size = 960
            s.settings_version = SETTINGS_VERSION
        if int((d or {}).get("settings_version", 1)) < 3:
            s.settings_version = SETTINGS_VERSION
        if s.device in ("NVIDIA", "GPU"):
            s.device = "NVIDIA GPU"
        if s.ai_model not in MODEL_FAMILIES:
            s.ai_model = "YOLOv8"
        if s.processing not in ("Edge", "Cloud", "Hybrid"):
            s.processing = "Edge"
        return s

    def server_url(self):
        """Base address of the cloud server chosen in Settings."""
        if self.cloud_server == "Built-in" or not self.cloud_server_url.strip():
            return f"http://127.0.0.1:{int(self.server_port)}"
        url = self.cloud_server_url.strip().rstrip("/")
        if "://" not in url:
            url = "https://" + url
        return url


def app_data_dir():
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    path = os.path.join(base, "SmartTrafficMonitor")
    os.makedirs(path, exist_ok=True)
    return path


def documents_dir():
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    path = os.path.join(docs if os.path.isdir(docs) else os.path.expanduser("~"),
                        "SmartTrafficMonitor")
    os.makedirs(path, exist_ok=True)
    return path


def load_json(name, default=None):
    try:
        with open(os.path.join(app_data_dir(), name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(name, data):
    try:
        with open(os.path.join(app_data_dir(), name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def resource_path(name):
    """Find a bundled file both when running from source and from the .exe."""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(getattr(sys, "_MEIPASS", ""), name))
        candidates.append(os.path.join(os.path.dirname(sys.executable), name))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(os.path.dirname(here), name))
    candidates.append(os.path.join(os.getcwd(), name))
    for path in candidates:
        if os.path.exists(path):
            return path
    return name


def model_path(size="Fast", family="YOLOv8"):
    name = model_file(size, family)
    for cand in (resource_path(name), resource_path(os.path.join("models", name))):
        if os.path.exists(cand):
            return cand
    # not bundled: ultralytics downloads it into the app data folder
    return os.path.join(app_data_dir(), name) if os.path.isdir(app_data_dir()) else name
