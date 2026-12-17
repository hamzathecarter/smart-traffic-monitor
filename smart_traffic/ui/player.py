"""In-app player for the processed (annotated) result video."""

import os
import time

import customtkinter as ctk
import cv2

from . import theme as T
from .widgets import ImageView, ghost_button, primary_button

SPEEDS = ["0.25×", "0.5×", "1×", "2×", "4×"]


def _clock(t):
    m, s = divmod(int(t), 60)
    return f"{m:02d}:{s:02d}"


class VideoPlayer(ctk.CTkToplevel):
    def __init__(self, app, path, title="Result video"):
        super().__init__(app)
        self.app, self.path = app, path
        self.title(f"{title} - {os.path.basename(os.path.dirname(path))}")
        self.geometry("1180x780")
        self.minsize(720, 520)
        self.transient(app)
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            self.after(10, self.destroy)
            app.toast("Could not open the result video.", "error")
            return
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 25.0
        self.total = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
        self.pos = 0
        self.playing = True
        self.speed = 1.0
        self.frame = None
        self._seeking = False
        self._job = None

        self.view = ImageView(self, "Loading...")
        self.view.pack(fill="both", expand=True, padx=14, pady=(14, 6))
        self.view.bind("<Button-1>", lambda e: self.toggle())

        bar = ctk.CTkFrame(self, fg_color=T.CARD, corner_radius=12)
        bar.pack(fill="x", padx=14, pady=(0, 14))
        self.seek = ctk.CTkSlider(bar, from_=0, to=max(1, self.total - 1),
                                  number_of_steps=max(1, self.total - 1), command=self._seek)
        self.seek.set(0)
        self.seek.pack(fill="x", padx=16, pady=(12, 6))
        row = ctk.CTkFrame(bar, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 12))
        self.play_btn = primary_button(row, "❚❚  Pause", self.toggle, width=110, height=34)
        self.play_btn.pack(side="left")
        ghost_button(row, "◀ Frame", lambda: self.step(-1), width=80).pack(side="left", padx=(8, 0))
        ghost_button(row, "Frame ▶", lambda: self.step(1), width=80).pack(side="left", padx=6)
        ghost_button(row, "⟲ Restart", self.restart, width=90).pack(side="left")
        self.time_lbl = ctk.CTkLabel(row, text="00:00 / 00:00", font=T.font(12, mono=True),
                                     text_color=T.SUB)
        self.time_lbl.pack(side="left", padx=14)
        ghost_button(row, "Open in system player", self.open_external, width=170).pack(side="right")
        ghost_button(row, "📷 Save frame", self.snapshot, width=120).pack(side="right", padx=8)
        self.speed_btn = ctk.CTkSegmentedButton(row, values=SPEEDS, command=self._speed,
                                                font=T.font(11))
        self.speed_btn.set("1×")
        self.speed_btn.pack(side="right", padx=8)

        for key, fn in (("<space>", lambda e: self.toggle()), ("<Left>", lambda e: self.step(-1)),
                        ("<Right>", lambda e: self.step(1)), ("<Escape>", lambda e: self.close())):
            self.bind(key, fn)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(150, self.focus_force)
        self._next()

    # -- playback --
    def _read(self):
        ok, frame = self.cap.read()
        if not ok:
            return False
        self.frame = frame
        self.pos = int(self.cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1
        self.view.show(frame)
        if not self._seeking:
            self.seek.set(self.pos)
        self.time_lbl.configure(text=f"{_clock(self.pos / self.fps)} / {_clock(self.total / self.fps)}")
        return True

    def _next(self):
        if not self.winfo_exists():
            return
        t0 = time.perf_counter()
        if self.playing:
            skip = int(self.speed) - 1 if self.speed > 1 else 0
            for _ in range(skip):
                self.cap.grab()
            if not self._read():
                self.playing = False
                self.play_btn.configure(text="▶  Play")
        delay = 1000 / (self.fps * min(self.speed, 1.0)) - (time.perf_counter() - t0) * 1000
        self._job = self.after(max(1, int(delay)), self._next)

    def toggle(self):
        if self.pos >= self.total - 2 and not self.playing:
            self.restart()
            return
        self.playing = not self.playing
        self.play_btn.configure(text="❚❚  Pause" if self.playing else "▶  Play")

    def restart(self):
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        self.playing = True
        self.play_btn.configure(text="❚❚  Pause")

    def step(self, n):
        self.playing = False
        self.play_btn.configure(text="▶  Play")
        target = max(0, min(self.total - 1, self.pos + n))
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        self._read()

    def _seek(self, v):
        self._seeking = True
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, int(v))
        self._read()
        self._seeking = False

    def _speed(self, v):
        self.speed = float(v.rstrip("×"))

    # -- extras --
    def snapshot(self):
        if self.frame is None:
            return
        folder = os.path.join(os.path.dirname(self.path), "snapshots")
        os.makedirs(folder, exist_ok=True)
        out = os.path.join(folder, f"frame_{self.pos:06d}.png")
        cv2.imwrite(out, self.frame)
        self.app.toast(f"Frame saved: snapshots/{os.path.basename(out)}", "success")

    def open_external(self):
        from .pages import open_path
        self.playing = False
        open_path(self.path)

    def close(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        try:
            self.cap.release()
        except Exception:
            pass
        self.destroy()
