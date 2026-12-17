"""Edge -> cloud sync (preview).

An edge camera should send only small JSON messages, never video:
  * a "summary" every few seconds (counts, flow, speeds)
  * an "alert" immediately when a violation happens
Every message is saved to edge_payloads.jsonl. If a cloud URL is set, messages
are also POSTed there in the background, so tracking is never slowed down.
"""

import json
import os
import queue
import threading
import time
import urllib.request

from . import __version__


class CloudSync:
    def __init__(self, output_dir, camera_name="Camera 1", url="", warn=None, key=""):
        self.path = os.path.join(output_dir, "edge_payloads.jsonl")
        self.camera = camera_name or "Camera 1"
        self.url = (url or "").strip()
        self.warn = warn or (lambda m: None)
        self.sent = 0
        self.bytes = 0
        self.failed = 0
        self.delivered = 0
        self.key = key or ""
        self._q = queue.Queue(maxsize=500)
        self._stop = False
        self._worker = None
        if self.url:
            self._worker = threading.Thread(target=self._send_loop, daemon=True)
            self._worker.start()

    def publish(self, kind, data):
        msg = {**data, "type": kind, "camera": self.camera,
               "sent_at": round(time.time(), 2), "app_version": __version__}
        line = json.dumps(msg, separators=(",", ":"))
        self.bytes += len(line.encode())
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        self.sent += 1
        if self._worker:
            try:
                self._q.put_nowait(line)
            except queue.Full:
                pass

    def _send_loop(self):
        warned = False
        while not self._stop or not self._q.empty():
            try:
                line = self._q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                headers = {"Content-Type": "application/json"}
                if self.key:
                    headers["X-Key"] = self.key
                req = urllib.request.Request(self.url, data=line.encode(), method="POST",
                                             headers=headers)
                urllib.request.urlopen(req, timeout=5).read()
                self.delivered += 1
                warned = False
            except Exception as e:
                self.failed += 1
                if not warned:
                    self.warn(f"Cloud sync failed ({type(e).__name__}). "
                              "Data is still saved locally.")
                    warned = True

    def close(self):
        self._stop = True
        if self._worker:
            self._worker.join(timeout=3)
