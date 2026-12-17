"""Video sources: files, webcams and live CCTV streams (RTSP / HTTP)."""

import os
import subprocess
import threading
import time

# RTSP over TCP is far more reliable than UDP on Wi-Fi and through routers; give up after 8 s
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;8000000")

import cv2  # noqa: E402

CAMERA_HELP = (
    "No picture from the laptop camera. Things to check:\n"
    "1. Windows Settings > Privacy & security > Camera: turn ON 'Camera access' and "
    "'Let desktop apps access your camera'.\n"
    "2. Close other apps that use the camera (Zoom, Teams, WhatsApp, the Camera app).\n"
    "3. Some laptops have a camera switch or an F-key (with a camera icon) - make sure it is on.\n"
    "4. Press 'Find cameras' again and pick another camera from the list.")
STREAM_HELP = (
    "Could not connect to the CCTV camera. Check:\n"
    "1. This PC and the camera/DVR are on the same network (same Wi-Fi or router).\n"
    "2. The IP address, port (usually 554), username and password are right.\n"
    "3. RTSP is turned ON in the camera/DVR settings (some brands have it off by default).\n"
    "4. Try the 'Sub stream' - it is smaller and works on slow networks.")


def _backends():
    if os.name == "nt":
        return [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]
    return [cv2.CAP_ANY]


def open_camera(index, want_hd=True):
    """Open a local camera, trying every Windows camera system until one gives a picture."""
    last = None
    for api in _backends():
        try:
            cap = cv2.VideoCapture(int(index), api)
            if not cap.isOpened():
                cap.release()
                continue
            if want_hd:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            ok = False
            for _ in range(15):                       # some cameras need a few frames to wake
                ok, frame = cap.read()
                if ok and frame is not None and frame.size:
                    break
                time.sleep(0.05)
            if ok:
                return cap
            cap.release()
        except Exception as e:
            last = e
    raise IOError(CAMERA_HELP if last is None else f"{CAMERA_HELP}\n\n({last})")


def camera_names():
    """Names of the cameras Windows knows about (in DirectShow order, usually)."""
    if os.name != "nt":
        return []
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -eq 'Camera' -or "
             "$_.PNPClass -eq 'Image' } | Select-Object -ExpandProperty Name"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return [n.strip() for n in out.stdout.splitlines() if n.strip()]
    except Exception:
        return []


def find_cameras(max_index=5):
    """[(index, name)] of cameras that really give a picture."""
    names = camera_names()
    found = []
    misses = 0
    for i in range(max_index):
        try:
            cap = open_camera(i, want_hd=False)
            cap.release()
            name = names[i] if i < len(names) else f"Camera {i}"
            found.append((i, name))
            misses = 0
        except Exception:
            misses += 1
            if misses >= 2 and i >= 1:
                break
    return found


def describe_source(source):
    if isinstance(source, int) or str(source).isdigit():
        return f"Camera {int(source)}"
    s = str(source)
    if "://" in s:
        return s.split("@")[-1][:60]          # hide user:password in stream URLs
    return os.path.basename(s)


def is_live(source):
    if isinstance(source, int) or str(source).isdigit():
        return True
    return "://" in str(source)


def normalise(source):
    return int(source) if str(source).isdigit() else source


def _open_error(source):
    if isinstance(source, int):
        return f"Could not open camera {source}"
    if "://" in str(source):
        return f"Could not connect to stream {describe_source(source)}"
    return f"Could not open video file {describe_source(source)}"


class FrameSource:
    """Uniform reader. For live sources a background thread always keeps the
    newest frame, so analysis never falls behind real time."""

    def __init__(self, source, warn=None):
        self.source = normalise(source)
        self.live = is_live(self.source)
        self.warn = warn or (lambda msg: None)
        self.cap = None
        self._latest = None
        self._seq = 0
        self._read_seq = 0
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._open()
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 0.0
        if not self.fps or self.fps > 240:
            self.fps = 25.0 if self.live else 30.0
        self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.frame_count = 0 if self.live else int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if self.live:
            self._running = True
            self._thread = threading.Thread(target=self._grab_loop, daemon=True)
            self._thread.start()
            self._wait_first_frame()

    def _open(self):
        if isinstance(self.source, int):
            cap = open_camera(self.source)
        elif "://" in str(self.source):
            cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                cap.release()
                raise IOError(f"{_open_error(self.source)}\n\n{STREAM_HELP}")
        else:
            cap = cv2.VideoCapture(self.source)
        if self.live:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not cap.isOpened():
            raise IOError(_open_error(self.source))
        self.cap = cap

    def _wait_first_frame(self, timeout=10):
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self._lock:
                if self._latest is not None:
                    h, w = self._latest.shape[:2]
                    self.width, self.height = w, h
                    return
            time.sleep(0.05)
        if isinstance(self.source, int):
            raise IOError(CAMERA_HELP)
        raise IOError(f"No picture from {describe_source(self.source)}\n\n{STREAM_HELP}")

    def _grab_loop(self):
        failures = 0
        while self._running:
            ok, frame = self.cap.read()
            if ok:
                failures = 0
                with self._lock:
                    self._latest = frame
                    self._seq += 1
                continue
            failures += 1
            if failures in (1, 10):
                self.warn("Camera signal lost - reconnecting...")  # live sources only
            time.sleep(min(2.0, 0.1 * failures))
            if failures % 10 == 0:
                try:
                    self.cap.release()
                    self._open()
                    self.warn("Camera reconnected.")
                except Exception:
                    pass
            if failures > 150:
                self._running = False

    def read(self, timeout=5.0):
        """Return (ok, frame). Live: newest unseen frame. File: next frame."""
        if not self.live:
            return self.cap.read()
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self._lock:
                if self._seq != self._read_seq and self._latest is not None:
                    self._read_seq = self._seq
                    return True, self._latest.copy()
            if not self._running:
                break
            time.sleep(0.003)
        return False, None

    def skip(self, n):
        """Skip n frames quickly (files only) without decoding them."""
        if self.live:
            return
        for _ in range(n):
            if not self.cap.grab():
                break

    def release(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        if self.cap:
            self.cap.release()
