"""Video sources: files, webcams and live CCTV streams (RTSP / HTTP)."""

import os
import threading
import time

import cv2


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
        if isinstance(self.source, int) and os.name == "nt":
            cap = cv2.VideoCapture(self.source, cv2.CAP_DSHOW)   # faster on Windows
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
        kind = "camera" if isinstance(self.source, int) else "stream"
        raise IOError(f"No picture from {kind}: {describe_source(self.source)}")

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
