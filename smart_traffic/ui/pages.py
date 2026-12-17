"""The app's pages: Analyze, Results, Settings, Feedback, About (+ benchmark dialog)."""

import csv
import json
import os
import threading
import time
import traceback
import webbrowser
from tkinter import filedialog

import customtkinter as ctk
import cv2
from PIL import Image

from .. import APP_NAME, LINKS, __author__, __version__
from ..analyzer import TrafficAnalyzer, first_frame
from ..config import (DEFAULT_PCU, MODEL_SIZES, VEHICLE_CLASSES, Settings, app_data_dir,
                      resource_path)
from ..sources import describe_source
from . import theme as T
from .widgets import (Card, DataTable, ImageView, Kpi, Pill, Row, danger_button,
                      ghost_button, primary_button)

VIDEO_TYPES = [("Video files", "*.mp4 *.avi *.mov *.mkv *.m4v *.wmv *.webm"),
               ("All files", "*.*")]
MODES = ["Video file", "Laptop camera", "CCTV camera"]
OLD_MODES = {"Camera": "Laptop camera", "CCTV / stream": "CCTV camera"}


def open_path(path):
    if not path or not os.path.exists(path):
        return False
    try:
        if os.name == "nt":
            os.startfile(path)
        else:
            import subprocess
            import sys
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def clock(t):
    m, s = divmod(int(t), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class Page(ctk.CTkFrame):
    def __init__(self, master, app, title, subtitle=""):
        super().__init__(master, fg_color="transparent")
        self.app = app
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(22, 12))
        ctk.CTkLabel(head, text=title, font=T.font(24, "bold"), anchor="w").pack(side="left")
        if subtitle:
            ctk.CTkLabel(head, text=subtitle, font=T.font(13), text_color=T.SUB,
                         anchor="w").pack(side="left", padx=14, pady=(8, 0))
        self.head = head

    def on_show(self):
        pass


# =============================================================== ANALYZE ====
class AnalyzePage(Page):
    def __init__(self, master, app):
        super().__init__(master, app, "Home", "Count traffic from a video, your laptop camera or CCTV")
        self.source = None
        self.preview = None
        self.analyzer = None
        self.worker = None
        self.latest = None
        self.shown = None
        self.paused = False
        self.events = []
        self._last_kpi = 0

        # -- source bar --
        bar = Card(self, corner_radius=14)
        bar.pack(fill="x", padx=28)
        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=12)
        self.mode = ctk.CTkSegmentedButton(inner, values=MODES, command=self._mode_changed,
                                           font=T.font(12), height=34)
        self.mode.set(MODES[0])
        self.mode.pack(side="left")
        # one of three source panels is shown, depending on the mode
        self.src_box = ctk.CTkFrame(inner, fg_color="transparent")
        self.src_box.pack(side="left", fill="x", expand=True, padx=10)
        self.file_row = ctk.CTkFrame(self.src_box, fg_color="transparent")
        self.entry = ctk.CTkEntry(self.file_row, height=34, font=T.font(12),
                                  placeholder_text="Choose a traffic video...")
        self.entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry.bind("<Return>", lambda e: self.use_entry())
        self.browse_btn = ghost_button(self.file_row, "Browse", self.browse, width=86)
        self.browse_btn.pack(side="left")
        self.cam_row = ctk.CTkFrame(self.src_box, fg_color="transparent")
        self.cam_menu = ctk.CTkOptionMenu(self.cam_row, values=["Press 'Find cameras'"],
                                          height=34, font=T.font(12), dynamic_resizing=False,
                                          command=lambda v: self.use_entry())
        self.cam_menu.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.find_btn = ghost_button(self.cam_row, "Find cameras", self.find_cameras, width=120)
        self.find_btn.pack(side="left")
        self._cam_map = {}
        self.cctv_row = ctk.CTkFrame(self.src_box, fg_color="transparent")
        self.cctv_menu = ctk.CTkOptionMenu(self.cctv_row, values=["No CCTV camera added yet"],
                                           height=34, font=T.font(12), dynamic_resizing=False,
                                           command=lambda v: self.use_entry())
        self.cctv_menu.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.add_cctv_btn = primary_button(self.cctv_row, "+  Add CCTV camera", self.add_cctv,
                                           width=150)
        self.add_cctv_btn.pack(side="left")
        self.edit_cctv_btn = ghost_button(self.cctv_row, "Edit", self.edit_cctv, width=60)
        self.edit_cctv_btn.pack(side="left", padx=(8, 0))
        self.file_row.pack(fill="x")
        self.recent_menu = ctk.CTkOptionMenu(inner, values=["Recent"], width=110, height=34,
                                             command=self._pick_recent, font=T.font(12))
        self.recent_menu.set("Recent")
        self.recent_menu.pack(side="left", padx=(8, 16))
        self.snap_btn = ghost_button(inner, "Snapshot", self.snapshot, width=84, height=38)
        self.snap_btn.pack(side="right", padx=(8, 0))
        self.stop_btn = danger_button(inner, "Stop", self.stop, width=78, state="disabled")
        self.stop_btn.pack(side="right")
        self.pause_btn = ghost_button(inner, "Pause", self.toggle_pause, width=78, height=38,
                                      state="disabled")
        self.pause_btn.pack(side="right", padx=8)
        self.start_btn = primary_button(inner, "▶  Start", self.start, width=110,
                                        state="disabled")
        self.start_btn.pack(side="right")

        # -- body --
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=28, pady=(14, 18))
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)

        vcard = Card(body)
        vcard.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        self.view = ImageView(vcard, empty_text="Open a traffic video, connect a camera,\n"
                                                "or paste a CCTV stream link to begin.\n\n"
                                                "Ctrl+O  open video      F5  start")
        self.view.pack(fill="both", expand=True, padx=10, pady=10)
        self.view.bind("<Button-1>", self._click_line)
        self.view.bind("<B1-Motion>", self._click_line)

        side = ctk.CTkScrollableFrame(body, width=300, fg_color="transparent")
        side.grid(row=0, column=1, sticky="ns")
        grid = ctk.CTkFrame(side, fg_color="transparent")
        grid.pack(fill="x")
        grid.grid_columnconfigure((0, 1), weight=1, uniform="k")
        self.k = {}
        specs = [("counted", "Counted", None), ("flow", "Flow", None),
                 ("forward", "Forward", T.BLUE), ("backward", "Backward", T.ORANGE),
                 ("speed", "Avg speed", None), ("alerts", "Alerts", T.RED),
                 ("people", "Pedestrians", T.TEAL), ("animals", "Animals", T.YELLOW)]
        for i, (key, title, color) in enumerate(specs):
            k = Kpi(grid, title, color=color)
            k.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0 if i % 2 == 0 else 5,
                                                                 5 if i % 2 == 0 else 0), pady=5)
            self.k[key] = k

        live = Card(side, title="Live details")
        live.pack(fill="x", pady=(8, 0))
        crow = ctk.CTkFrame(live, fg_color="transparent")
        crow.pack(fill="x", padx=18, pady=(0, 6))
        ctk.CTkLabel(crow, text="Congestion", font=T.font(12), anchor="w").pack(side="left")
        self.cong = ctk.CTkLabel(crow, text="  –  ", font=T.font(11, "bold"), corner_radius=10,
                                 fg_color=T.CARD_HI, height=22)
        self.cong.pack(side="right")
        self.types_lbl = ctk.CTkLabel(live, text="Vehicle types appear here.", font=T.font(11),
                                      text_color=T.SUB, anchor="w", justify="left",
                                      wraplength=270)
        self.types_lbl.pack(fill="x", padx=18, pady=(0, 4))
        self.colors_lbl = ctk.CTkLabel(live, text="", font=T.font(11), text_color=T.SUB,
                                       anchor="w", justify="left", wraplength=270)
        self.colors_lbl.pack(fill="x", padx=18, pady=(0, 14))

        q = Card(side, title="Quick controls")
        q.pack(fill="x", pady=(12, 0))
        self.proc = ctk.CTkSegmentedButton(q, values=["Edge", "Cloud", "Hybrid"],
                                           command=self._proc_changed, font=T.font(12))
        self._labeled(q, "Process on", self.proc)
        self.proc_hint = ctk.CTkLabel(q, text="", font=T.font(11), text_color=T.MUTED,
                                      anchor="w", justify="left", wraplength=260)
        self.proc_hint.pack(fill="x", padx=18, pady=(2, 4))
        self.orient = ctk.CTkSegmentedButton(q, values=["Horizontal", "Vertical"],
                                             command=self._orient_changed, font=T.font(12))
        self._labeled(q, "Counting line", self.orient)
        self.line_slider = ctk.CTkSlider(q, from_=0.05, to=0.95, number_of_steps=90,
                                         command=self._line_changed)
        self.line_slider.pack(fill="x", padx=18, pady=(2, 2))
        ctk.CTkLabel(q, text="Tip: click on the video to place the line", font=T.font(11),
                     text_color=T.MUTED, anchor="w").pack(fill="x", padx=18)
        self.limit_lbl = ctk.CTkLabel(q, text="", font=T.font(12), text_color=T.SUB)
        self._labeled(q, "Speed limit", self.limit_lbl)
        self.limit_slider = ctk.CTkSlider(q, from_=0, to=120, number_of_steps=24,
                                          command=self._limit_changed)
        self.limit_slider.pack(fill="x", padx=18, pady=(2, 8))
        self.wrong = ctk.CTkSegmentedButton(q, values=["Off", "Forward", "Backward"],
                                            command=self._wrong_changed, font=T.font(12))
        self._labeled(q, "Wrong-way alert", None)
        self.wrong.pack(fill="x", padx=18, pady=(2, 8))
        crow = ctk.CTkFrame(q, fg_color="transparent")
        crow.pack(fill="x", padx=18, pady=(4, 16))
        self.cal_btn = ghost_button(crow, "Calibrate camera", self.calibrate, width=140)
        self.cal_btn.pack(side="left")
        self.cal_lbl = ctk.CTkLabel(crow, text="", font=T.font(11), text_color=T.SUB, anchor="w")
        self.cal_lbl.pack(side="left", padx=8)

        log = Card(side, title="Activity")
        log.pack(fill="both", expand=True, pady=(12, 0))
        self.log = ctk.CTkTextbox(log, height=220, font=T.font(11, mono=True), wrap="word",
                                  fg_color=T.PANEL, border_width=0)
        self.log.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        tb = self.log._textbox
        tb.tag_configure("alert", foreground=T.RED)
        tb.tag_configure("cross", foreground=T.SUB)
        tb.tag_configure("info", foreground=T.AMBER)
        self.log.configure(state="disabled")
        self.refresh_controls()

    def _labeled(self, parent, text, widget):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(6, 0))
        ctk.CTkLabel(row, text=text, font=T.font(12), anchor="w").pack(side="left")
        if widget is not None:
            widget.pack(in_=row, side="right")
            widget.lift(row)

    # -- controls bound to app.settings --
    def refresh_controls(self):
        s = self.app.settings
        self.orient.set(s.orientation)
        self.line_slider.set(s.line_position)
        self.limit_slider.set(s.speed_limit_kmh)
        self.limit_lbl.configure(text="Off" if s.speed_limit_kmh < 1 else
                                 f"{s.speed_limit_kmh:.0f} km/h")
        self.wrong.set(s.wrong_way)
        self.proc.set(s.processing)
        cal = s.calibration or {}
        self.cal_lbl.configure(text=(f"On · {cal.get('width_m')} x {cal.get('length_m')} m"
                                     if cal.get("enabled") and cal.get("points") else "Off (estimates)"),
                               text_color=T.GREEN if cal.get("enabled") and cal.get("points") else T.SUB)
        self.proc_hint.configure(text={
            "Edge": "AI on this device (fastest, private).",
            "Cloud": "Frames uploaded to the cloud server, AI runs there. See the Cloud page.",
            "Hybrid": "AI here + live JSON summaries to the cloud server.",
        }.get(s.processing, ""))
        self.refresh_recent()

    def _orient_changed(self, v):
        self.app.set_setting("orientation", v)
        self._draw_preview()

    def _line_changed(self, v):
        self.app.set_setting("line_position", round(float(v), 3))
        self._draw_preview()

    def _limit_changed(self, v):
        v = 0.0 if v < 1 else float(v)
        self.limit_lbl.configure(text="Off" if v < 1 else f"{v:.0f} km/h")
        self.app.set_setting("speed_limit_kmh", v)

    def _wrong_changed(self, v):
        self.app.set_setting("wrong_way", v)

    def _proc_changed(self, v):
        if self.busy:
            self.proc.set(self.app.settings.processing)
            self.app.toast("Stop the current analysis to change where it runs.", "info")
            return
        self.app.set_setting("processing", v)
        self.refresh_controls()

    def calibrate(self):
        frame = self.latest.frame if (self.latest is not None and self.busy) else self.preview
        if frame is None and self.latest is not None:
            frame = self.latest.frame
        if frame is None:
            self.app.toast("Open a video (or start the camera) first - calibration needs a picture "
                           "of the road.", "info")
            return
        from .v1_pages import CalibrationDialog
        CalibrationDialog(self.app, frame)

    def snapshot(self):
        frame = self.latest.frame if self.latest is not None else self.preview
        if frame is None:
            self.app.toast("Nothing to save yet - open a video first.", "info")
            return
        from ..config import documents_dir
        folder = os.path.join(self.analyzer.output_dir if self.analyzer and self.busy
                              else documents_dir(), "snapshots")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, time.strftime("snapshot_%Y%m%d_%H%M%S.png"))
        cv2.imwrite(path, frame)
        self.app.toast(f"Snapshot saved: {path}", "success")

    def _click_line(self, e):
        if self.busy or self.preview is None:
            return
        f = self.view.to_image_fraction(e.x, e.y)
        if not f:
            return
        pos = f[1] if self.app.settings.orientation == "Horizontal" else f[0]
        pos = min(0.95, max(0.05, pos))
        self.line_slider.set(pos)
        self._line_changed(pos)

    # -- source selection --
    def _mode_changed(self, mode):
        mode = OLD_MODES.get(mode, mode)
        self.entry.delete(0, "end")
        for row in (self.file_row, self.cam_row, self.cctv_row):
            row.pack_forget()
        {"Video file": self.file_row, "Laptop camera": self.cam_row,
         "CCTV camera": self.cctv_row}[mode].pack(fill="x")
        if mode == "Laptop camera" and not self._cam_map:
            self.find_cameras()
        if mode == "CCTV camera":
            self.refresh_cctv()
        self.app.focus()

    # -- laptop cameras --
    def find_cameras(self):
        if self.busy:
            return
        self.find_btn.configure(state="disabled", text="Searching...")
        self.cam_menu.configure(values=["Looking for cameras..."])
        self.cam_menu.set("Looking for cameras...")

        def work():
            from ..sources import find_cameras
            try:
                found = find_cameras()
            except Exception:
                found = []
            self.app.post(("call", lambda: self._cameras_found(found)))
        threading.Thread(target=work, daemon=True).start()

    def _cameras_found(self, found):
        self.find_btn.configure(state="normal", text="Find cameras")
        self._cam_map = {f"{name}  (#{i})": i for i, name in found}
        if not found:
            self.cam_menu.configure(values=["No camera found"])
            self.cam_menu.set("No camera found")
            from ..sources import CAMERA_HELP
            from ..errors import show_error
            show_error("No working camera was found on this computer.", CAMERA_HELP,
                       parent=self.app)
            return
        self.cam_menu.configure(values=list(self._cam_map))
        self.cam_menu.set(list(self._cam_map)[0])
        self.app.toast(f"{len(found)} camera(s) found.", "success")
        if self.mode.get() == "Laptop camera":
            self.use_entry()

    # -- CCTV cameras --
    def refresh_cctv(self, select=None):
        from .. import cctv
        names = [c["name"] for c in cctv.saved()]
        self.cctv_menu.configure(values=names or ["No CCTV camera added yet"])
        self.cctv_menu.set(select if select in names else (names[0] if names else
                                                           "No CCTV camera added yet"))
        self.edit_cctv_btn.configure(state="normal" if names else "disabled")

    def add_cctv(self):
        from .v1_pages import CctvDialog
        CctvDialog(self.app, on_save=self._cctv_saved)

    def edit_cctv(self):
        from .. import cctv
        from .v1_pages import CctvDialog
        cam = next((c for c in cctv.saved() if c["name"] == self.cctv_menu.get()), None)
        if cam:
            CctvDialog(self.app, cam=cam, on_save=self._cctv_saved)

    def _cctv_saved(self, name):
        self.mode.set("CCTV camera")
        self._mode_changed("CCTV camera")
        self.refresh_cctv(select=name)
        self.use_entry()

    def browse(self):
        if self.busy:
            return
        path = filedialog.askopenfilename(title="Choose a traffic video", filetypes=VIDEO_TYPES)
        if path:
            self.mode.set(MODES[0])
            self._mode_changed(MODES[0])
            self.entry.insert(0, path)
            self.use_entry()

    def use_entry(self):
        mode = self.mode.get()
        recent_value = None
        if mode == "Laptop camera":
            idx = self._cam_map.get(self.cam_menu.get())
            if idx is None:
                self.app.toast("Press 'Find cameras' and pick your camera first.", "warning")
                return False
            value = str(idx)
            recent_value = value
        elif mode == "CCTV camera":
            from .. import cctv
            cam = next((c for c in cctv.saved() if c["name"] == self.cctv_menu.get()), None)
            if cam is None:
                self.app.toast("Add your CCTV camera first (+ Add CCTV camera).", "warning")
                return False
            value = cctv.camera_url(cam)
            recent_value = "cam:" + cam["name"]
        else:
            value = self.entry.get().strip().strip('"')
            if not value:
                self.app.toast("Choose a traffic video first (Browse).", "warning")
                return False
            if not os.path.exists(value):
                self.app.toast("That video file was not found.", "error")
                return False
            recent_value = value
        self.source = value
        self.preview = None
        if mode == "Video file":
            try:
                self.preview = first_frame(value)
                info = TrafficAnalyzer(value, Settings())
                dur = info.frame_count / info.fps if info.fps else 0
                self.app.status(f"{os.path.basename(value)}  ·  {info.w}×{info.h}  ·  "
                                f"{info.fps:.0f} fps  ·  {clock(dur)}")
            except Exception as e:
                from ..errors import show_error
                show_error(str(e), traceback.format_exc(), parent=self.app)
                return False
            self._draw_preview()
        else:
            self.view.clear()
            from ..cctv import hide_password
            label = self.cam_menu.get() if mode == "Laptop camera" else self.cctv_menu.get()
            self.view.empty_text = (f"Ready:  {label}\n\nPress Start to connect.")
            self.view._render()
            self.app.status(f"Live source: {label}  ·  {hide_password(describe_source(value))}"
                            if mode == "CCTV camera" else f"Live source: {label}")
        self.start_btn.configure(state="normal")
        self.app.add_recent(mode, recent_value)
        self.refresh_recent()
        return True

    def load_path(self, path):
        self.mode.set(MODES[0])
        self._mode_changed(MODES[0])
        self._mode_changed(MODES[0])
        self.entry.insert(0, path)
        self.use_entry()

    def refresh_recent(self):
        def show(m, v):
            m = OLD_MODES.get(m, m)
            if str(v).startswith("cam:"):
                return f"CCTV: {v[4:]}"
            if m == "Laptop camera":
                return f"Laptop camera #{v}"
            from ..cctv import hide_password
            return f"{m}: {hide_password(describe_source(v))}"
        items = [show(m, v) for m, v in self.app.recent]
        self._recent_map = dict(zip(items, self.app.recent))
        self.recent_menu.configure(values=items or ["Nothing yet"])
        self.recent_menu.set("Recent")

    def _pick_recent(self, label):
        self.recent_menu.set("Recent")
        item = self._recent_map.get(label)
        if not item or self.busy:
            return
        mode, value = item
        mode = OLD_MODES.get(mode, mode)
        if str(value).startswith("cam:"):
            self.mode.set("CCTV camera")
            self._mode_changed("CCTV camera")
            self.refresh_cctv(select=value[4:])
        elif mode == "Laptop camera":
            self.mode.set(mode)
            self._mode_changed(mode)
            match = [k for k, i in self._cam_map.items() if str(i) == str(value)]
            if match:
                self.cam_menu.set(match[0])
            else:
                return
        elif "://" in str(value):
            self.app.toast("Old stream links are not kept - add the camera with "
                           "'+ Add CCTV camera'.", "info")
            self.mode.set("CCTV camera")
            self._mode_changed("CCTV camera")
            return
        else:
            self.mode.set("Video file")
            self._mode_changed("Video file")
            self.entry.insert(0, value)
        self.use_entry()

    def _draw_preview(self):
        if self.preview is None or self.busy:
            return
        frame = self.preview.copy()
        h, w = frame.shape[:2]
        k = max(w, h) / 1920
        s = self.app.settings
        if s.orientation == "Horizontal":
            y = int(h * s.line_position)
            cv2.line(frame, (0, y), (w, y), (1, 179, 245), max(2, int(4 * k)))
        else:
            x = int(w * s.line_position)
            cv2.line(frame, (x, 0), (x, h), (1, 179, 245), max(2, int(4 * k)))
        self.view.show(frame)

    # -- run control --
    @property
    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def start(self):
        if self.busy:
            return
        if self.source is None and not self.use_entry():
            return
        settings = Settings.from_json(self.app.settings.to_json())
        if not settings.classes:
            self.app.toast("Select at least one vehicle type in Settings.", "warning")
            return
        try:
            self.analyzer = TrafficAnalyzer(self.source, settings, warn=self._warn)
        except Exception as e:
            from ..errors import show_error
            show_error(str(e), traceback.format_exc(), parent=self.app)
            return
        self.latest = self.shown = None
        self.paused = False
        self.events = []
        self._clear_log()
        from ..cctv import hide_password
        self._log("info", 0, f"Started: {hide_password(self.analyzer.name)}")
        for k in self.k.values():
            k.set("–", "")
        self.start_btn.configure(state="disabled")
        self.pause_btn.configure(state="normal", text="Pause")
        self.stop_btn.configure(state="normal")
        self.app.set_progress(0, indeterminate=self.analyzer.live)
        mode = settings.processing
        if mode in ("Cloud", "Hybrid"):
            self.app.status("Connecting to the cloud server...")
            self.worker = threading.Thread(target=lambda: time.sleep(30), daemon=True)  # busy
            self.worker.start()
            self.app.pages["cloud"].ensure_server(lambda ok, err=None: self._server_ready(ok, err))
            return
        self.app.status("Loading AI model...")
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    def _server_ready(self, ok, err=None):
        mode = self.analyzer.mode
        if not ok and mode == "Cloud":
            self.worker = None
            self.finished(error=err)
            from ..errors import show_error
            show_error(f"Cloud server not available: {err}", "", parent=self.app)
            return
        if not ok:
            self.app.toast("Cloud server not reachable - the JSON is still saved on this PC.",
                           "warning")
        self._log("info", 0, f"Processing on: {mode}")
        self.app.status("Uploading frames to the cloud..." if mode == "Cloud" else "Loading AI model...")
        self.worker = threading.Thread(target=self._work, daemon=True)
        self.worker.start()

    def toggle_pause(self):
        if not self.busy:
            return
        self.paused = not self.paused
        self.pause_btn.configure(text="Resume" if self.paused else "Pause")
        self.app.status("Paused" if self.paused else "Resumed")

    def stop(self):
        if self.analyzer and self.busy:
            self.paused = False
            self.analyzer.stop()
            self.app.status("Stopping - saving results so far...")

    def _warn(self, msg):
        self.app.post(("toast", msg, "warning"))

    def _work(self):
        an = self.analyzer
        try:
            for up in an.run():
                self.latest = up
                self.events.extend(up.events)
                while self.paused and not an._stop:
                    time.sleep(0.05)
            self.app.post(("status", "Saving results and building the report..."))
            res = an.finish()
            self.app.post(("done", res))
        except Exception as e:
            traceback.print_exc()
            self.app.post(("failed", str(e), traceback.format_exc()))

    def tick(self):
        """Called by the app ~30 times per second."""
        up = self.latest
        if up is not None and up is not self.shown:
            self.shown = up
            self.view.show(up.frame)
            st = up.stats
            if up.total:
                self.app.set_progress((up.index + 1) / up.total)
            now = time.time()
            if now - self._last_kpi > 0.2:
                self._last_kpi = now
                self.k["counted"].set(str(st["forward"] + st["backward"]),
                                      f"{st['tracked']} tracked")
                self.k["flow"].set(f"{st['flow_vph']:,.0f}" if st["flow_vph"] else "–",
                                   "veh/h")
                self.k["forward"].set(str(st["forward"]), "crossed line")
                self.k["backward"].set(str(st["backward"]), "crossed line")
                self.k["speed"].set(f"{st['avg_speed']:.0f}", "km/h (est.)")
                self.k["alerts"].set(str(st["alerts"]), "speed · wrong way · animal")
                self.k["people"].set(str(st.get("pedestrians", 0)), "seen")
                self.k["animals"].set(str(st.get("animals", 0)), "on the road")
                cg = st.get("congestion", "Free flow")
                self.cong.configure(text=f"  {cg}  ", text_color="#111111" if cg != "Jammed" else "#ffffff",
                                    fg_color=T.CONGESTION_COLORS.get(cg, T.CARD_HI))
                bt = st.get("by_type") or {}
                self.types_lbl.configure(text="Counted: " + ("  ·  ".join(
                    f"{n} {t}{'s' if n != 1 else ''}" for t, n in bt.items()) or "none yet"))
                cl = st.get("colors") or {}
                tot = sum(cl.values())
                self.colors_lbl.configure(text=("Colours: " + "  ·  ".join(
                    f"{c} {n * 100 // tot}%" for c, n in list(cl.items())[:5])) if tot else "")
                frames = f"{up.index + 1}/{up.total}" if up.total else f"{up.index + 1}"
                if st.get("net"):
                    n = st["net"]
                    right = (f"☁ Cloud  ·  {n['last_roundtrip_ms']:.0f} ms/frame  ·  "
                             f"{n['upload_mb']:.1f} MB up  ·  {n['lost_pct']:.0f}% lost"
                             + ("  ·  INTERNET CUT" if n["outage"] else ""))
                else:
                    right = (f"{st.get('mode', 'Edge')}  ·  {st['device']}  ·  "
                             f"{st['proc_fps']:.1f} fps  ·  {st['cloud_msgs']} JSON msgs")
                self.app.status(("Paused  ·  " if self.paused else "") +
                                f"{clock(st['time_s'])}  ·  frame {frames}", right=right)
        while self.events:
            kind, t, text = self.events.pop(0)
            self._log(kind, t, text)
            if kind == "alert" and self.app.settings.alert_sound:
                try:
                    import winsound
                    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                except Exception:
                    self.app.bell()

    def _clear_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _log(self, kind, t, text):
        self.log.configure(state="normal")
        self.log._textbox.insert("end", f"{clock(t)}  {text}\n", kind)
        lines = int(self.log._textbox.index("end-1c").split(".")[0])
        if lines > 300:
            self.log._textbox.delete("1.0", f"{lines - 300}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def finished(self, res=None, error=None):
        self.app.status(self.app.status_lbl.cget("text"), right="")
        self.start_btn.configure(state="normal")
        self.pause_btn.configure(state="disabled", text="Pause")
        self.stop_btn.configure(state="disabled")
        self.app.set_progress(1 if res else 0)
        if res:
            self._log("info", res.summary["video_duration_s"], "Finished - report ready")


# =============================================================== RESULTS ====
class ResultsPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app, "Results")
        self.folder = None
        self.summary = None
        self.sub = ctk.CTkLabel(self.head, text="Run an analysis, or open a previous one.",
                                font=T.font(13), text_color=T.SUB)
        self.sub.pack(side="left", padx=14, pady=(8, 0))
        btns = ctk.CTkFrame(self.head, fg_color="transparent")
        btns.pack(side="right")
        self.b_video = primary_button(btns, "▶  Check your result video", self.play_video,
                                      width=210, state="disabled")
        self.b_report = ghost_button(btns, "Full report", lambda: self._open("report.html"),
                                     width=100, state="disabled")
        self.b_copy = ghost_button(btns, "Copy summary", self.copy_summary, width=110,
                                   state="disabled")
        self.b_folder = ghost_button(btns, "Folder", lambda: self._open(""), width=70,
                                     state="disabled")
        self.recent_res = ctk.CTkOptionMenu(btns, values=["Open previous..."], width=150,
                                            height=34, command=self._pick_result, font=T.font(12))
        self.recent_res.set("Open previous...")
        for b in (self.recent_res, self.b_folder, self.b_copy, self.b_report, self.b_video):
            b.pack(side="right", padx=(8, 0))

        # banner shown after a run: result video + try sending the JSON to the cloud
        self.banner = ctk.CTkFrame(self, fg_color="transparent")
        self.banner.grid_columnconfigure((0, 1), weight=1, uniform="b")
        vb = ctk.CTkFrame(self.banner, fg_color="#1c2230", corner_radius=12, border_width=1,
                          border_color=T.BORDER)
        vb.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ctk.CTkLabel(vb, text="🎬  Your result video is ready", font=T.font(14, "bold"),
                     anchor="w").pack(fill="x", padx=16, pady=(12, 0))
        ctk.CTkLabel(vb, text="Watch every vehicle with its ID, speed and direction - right here, "
                              "no need to open folders.", font=T.font(12), text_color=T.SUB,
                     anchor="w", justify="left", wraplength=480).pack(fill="x", padx=16)
        primary_button(vb, "▶  Check your result video", self.play_video, width=220,
                       height=34).pack(anchor="w", padx=16, pady=(8, 12))
        self.json_card = ctk.CTkFrame(self.banner, fg_color="#1d2417", corner_radius=12,
                                      border_width=1, border_color="#3a5a2a")
        self.json_card.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        top = ctk.CTkFrame(self.json_card, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(12, 0))
        Pill(top, "NEW", color=T.GREEN, bg="#12301f").pack(side="left")
        ctk.CTkLabel(top, text="Try our new feature!", font=T.font(14, "bold")).pack(
            side="left", padx=8)
        ctk.CTkLabel(self.json_card, text="Send this run's JSON (structured data - counts, "
                                          "speeds, alerts) to the cloud server now for testing, "
                                          "and watch it arrive on the server dashboard.",
                     font=T.font(12), text_color=T.SUB, anchor="w", justify="left",
                     wraplength=480).pack(fill="x", padx=16)
        jrow = ctk.CTkFrame(self.json_card, fg_color="transparent")
        jrow.pack(fill="x", padx=16, pady=(8, 12))
        self.json_btn = primary_button(jrow, "☁  Send JSON to cloud", self.send_json, width=190,
                                       height=34)
        self.json_btn.pack(side="left")
        self.json_lbl = ctk.CTkLabel(jrow, text="", font=T.font(11), text_color=T.SUB)
        self.json_lbl.pack(side="left", padx=10)
        self.json_state = None

        kpis = ctk.CTkFrame(self, fg_color="transparent")
        kpis.pack(fill="x", padx=28)
        for i in range(6):
            kpis.grid_columnconfigure(i, weight=1, uniform="r")
        self.los = ctk.CTkFrame(kpis, fg_color=T.CARD, corner_radius=12)
        self.los.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        ctk.CTkLabel(self.los, text="LEVEL OF SERVICE", font=T.font(10, "bold"),
                     text_color=T.MUTED, anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        row = ctk.CTkFrame(self.los, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(2, 10))
        self.los_badge = ctk.CTkLabel(row, text="–", width=44, height=44, corner_radius=10,
                                      fg_color=T.CARD_HI, font=T.font(24, "bold"))
        self.los_badge.pack(side="left")
        self.los_text = ctk.CTkLabel(row, text="", font=T.font(11), text_color=T.SUB,
                                     justify="left", anchor="w", wraplength=120)
        self.los_text.pack(side="left", padx=8)
        self.k = {}
        for i, (key, title) in enumerate([("count", "Vehicles counted"), ("flow", "Flow"),
                                          ("pcu", "Flow (PCU)"), ("speed", "Space-mean speed"),
                                          ("alerts", "Alerts")], start=1):
            k = Kpi(kpis, title, color=T.RED if key == "alerts" else None)
            k.grid(row=0, column=i, sticky="nsew", padx=6 if i < 5 else (6, 0))
            self.k[key] = k

        self.tabs = ctk.CTkTabview(self, fg_color=T.CARD, corner_radius=14,
                                   segmented_button_selected_color=T.AMBER_DIM,
                                   segmented_button_selected_hover_color="#4a3b0d",
                                   segmented_button_fg_color=T.PANEL,
                                   segmented_button_unselected_color=T.PANEL)
        self.tabs.pack(fill="both", expand=True, padx=28, pady=(12, 18))
        for name in ("Overview", "Traffic study", "Vehicles", "Alerts", "Heatmap", "Edge data",
                     "Edge vs Cloud"):
            self.tabs.add(name)
        self.chart = ImageView(self.tabs.tab("Overview"), "Charts appear here.", bg=T.CARD)
        self.chart.pack(fill="both", expand=True)
        self.heat = ImageView(self.tabs.tab("Heatmap"), "Heatmap appears here.", bg=T.CARD)
        self.heat.pack(fill="both", expand=True)

        st = self.tabs.tab("Traffic study")
        st.grid_columnconfigure(1, weight=1)
        st.grid_rowconfigure(0, weight=1)
        self.study = DataTable(st)
        self.study.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.counts = DataTable(st)
        self.counts.grid(row=0, column=1, sticky="nsew")
        self.notes = ctk.CTkLabel(st, text="", font=T.font(11), text_color=T.MUTED,
                                  justify="left", anchor="w", wraplength=1000)
        self.notes.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.vehicles = DataTable(self.tabs.tab("Vehicles"))
        self.vehicles.pack(fill="both", expand=True)
        self.alerts = DataTable(self.tabs.tab("Alerts"))
        self.alerts.pack(fill="both", expand=True)

        ed = self.tabs.tab("Edge data")
        ctk.CTkLabel(ed, text="What this edge camera would send to the cloud: small JSON "
                              "messages instead of video.", font=T.font(12), text_color=T.SUB,
                     anchor="w").pack(fill="x", pady=(2, 6))
        self.edge_info = ctk.CTkLabel(ed, text="", font=T.font(13, "bold"), anchor="w")
        self.edge_info.pack(fill="x")
        self.edge_box = ctk.CTkTextbox(ed, font=T.font(11, mono=True), wrap="none")
        self.edge_box.pack(fill="both", expand=True, pady=(8, 0))
        erow = ctk.CTkFrame(ed, fg_color="transparent")
        erow.pack(fill="x", pady=(8, 0))
        ghost_button(erow, "☁  Send this JSON to the cloud server", self.send_json,
                     width=260).pack(side="left")
        ghost_button(erow, "Open server dashboard ↗",
                     lambda: webbrowser.open(self.app.settings.server_url() + "/"),
                     width=180).pack(side="left", padx=8)

        ec = self.tabs.tab("Edge vs Cloud")
        ec.grid_columnconfigure(0, weight=1)
        ec.grid_rowconfigure(2, weight=1)
        self.ec_info = ctk.CTkLabel(ec, text="", font=T.font(12), text_color=T.SUB, anchor="w",
                                    justify="left", wraplength=1100)
        self.ec_info.grid(row=0, column=0, sticky="ew", pady=(2, 6))
        self.ec_table = DataTable(ec)
        self.ec_table.auto_height = True
        self.ec_table.grid(row=1, column=0, sticky="ew")
        self.ec_chart = ImageView(ec, "", bg=T.CARD)
        self.ec_chart.grid(row=2, column=0, sticky="nsew", pady=(8, 0))
        ghost_button(ec, "⇄  Run a new Edge vs Cloud comparison",
                     lambda: self.app.show_page("cloud_lab"), width=260).grid(row=3, column=0,
                                                                         sticky="w", pady=(8, 0))
        self.after(800, self._tick)

    def choose_folder(self):
        folder = filedialog.askdirectory(title="Open a results_... folder")
        if folder:
            self.load(folder)

    def _recent_list(self):
        from ..config import load_json
        return [f for f in (load_json("recent_results.json", []) or []) if os.path.isdir(f)]

    def refresh_recent(self):
        items = self._recent_list()[:10]
        self._recent_map = {f"{os.path.basename(f)[:40]}": f for f in items}
        self.recent_res.configure(values=list(self._recent_map) + ["Browse..."])
        self.recent_res.set("Open previous...")

    def _pick_result(self, label):
        self.recent_res.set("Open previous...")
        if label == "Browse...":
            self.choose_folder()
        elif label in getattr(self, "_recent_map", {}):
            self.load(self._recent_map[label])

    def play_video(self):
        path = os.path.join(self.folder or "", "annotated_video.mp4")
        if not self.folder or not os.path.exists(path):
            self.app.toast("This result has no saved video (turn on 'Save annotated video' in "
                           "Settings).", "warning")
            return
        from .player import VideoPlayer
        VideoPlayer(self.app, path)

    def copy_summary(self):
        s = self.summary or {}
        ts = s.get("traffic_study", {})
        lines = [f"Smart Traffic Monitor - {s.get('road_name') or s.get('source', '')}",
                 f"Analysed: {s.get('video_duration_s', 0)} s  ({s.get('created', '')})",
                 f"Vehicles counted: {ts.get('volume_counted', 0)}  |  Flow: "
                 f"{ts.get('flow_vph', 0):,.0f} veh/h  |  {ts.get('pcu_per_hour', 0):,.0f} PCU/h",
                 f"V/C: {ts.get('vc_ratio', 0)}  |  Level of Service: {ts.get('los', '-')} "
                 f"({ts.get('los_meaning', '')})",
                 f"Space-mean speed: {ts.get('space_mean_speed_kmh', 0)} km/h",
                 f"Processed on: {s.get('processing', {}).get('mode', 'Edge')}"]
        for t, d in (s.get("by_type") or {}).items():
            lines.append(f"  {t}: {d['total']} (avg {d['avg_speed_kmh']} km/h)")
        self.app.clipboard_clear()
        self.app.clipboard_append("\n".join(lines))
        self.app.toast("Summary copied - paste it into your report or chat.", "success")

    def show_banner(self, fresh=True):
        has_video = self.folder and os.path.exists(os.path.join(self.folder, "annotated_video.mp4"))
        mode = (self.summary or {}).get("processing", {}).get("mode", "Edge")
        if fresh and (has_video or mode != "Cloud"):
            self.banner.pack(fill="x", padx=28, pady=(0, 10), after=self.head)
            if mode == "Cloud":
                self.json_card.grid_remove()
            else:
                self.json_card.grid()
                self.json_lbl.configure(text="")
                self.json_btn.configure(state="normal", text="☁  Send JSON to cloud")
        else:
            self.banner.pack_forget()

    def send_json(self):
        path = os.path.join(self.folder or "", "edge_payloads.jsonl")
        if not self.folder or not os.path.exists(path):
            self.app.toast("This result has no JSON messages.", "warning")
            return
        self.json_btn.configure(state="disabled", text="Connecting...")
        self.json_lbl.configure(text="Starting the cloud server...")
        s = self.app.settings

        def go(ok, err=None):
            if not ok:
                self.json_btn.configure(state="normal", text="☁  Send JSON to cloud")
                self.json_lbl.configure(text="Cloud server not available")
                self.app.toast(f"Cloud server not available: {err}", "error")
                return
            webbrowser.open(s.server_url() + "/")
            self.json_btn.configure(text="Sending...")

            def work():
                from ..cloud_client import send_json_lines
                try:
                    n, b = send_json_lines(s.server_url(), path, s.cloud_api_key.strip(),
                                           progress=lambda i, t: setattr(self, "json_state",
                                                                         ("prog", i, t)))
                    self.json_state = ("done", n, b)
                except Exception as e:
                    self.json_state = ("err", str(e))
            threading.Thread(target=work, daemon=True).start()
        self.app.pages["cloud"].ensure_server(go)

    def _tick(self):
        st, self.json_state = self.json_state, None
        if st:
            if st[0] == "prog":
                self.json_lbl.configure(text=f"Sending message {st[1]} of {st[2]}...")
            elif st[0] == "done":
                self.json_btn.configure(state="normal", text="☁  Send again")
                m = "message" if st[1] == 1 else "messages"
                self.json_lbl.configure(text=f"✓ {st[1]} {m} · {st[2]:,} bytes delivered")
                self.app.toast(f"{st[1]} JSON {m} ({st[2]:,} bytes) delivered to the cloud. "
                               "Check the server dashboard.", "success")
            else:
                self.json_btn.configure(state="normal", text="☁  Send JSON to cloud")
                self.json_lbl.configure(text="Failed")
                self.app.toast(f"Sending failed: {st[1]}", "error")
        self.after(300, self._tick)

    def _fill_compare(self, folder, s):
        cmp_ = s.get("comparison")
        if cmp_ is None:
            try:
                with open(os.path.join(folder, "edge_vs_cloud.json"), encoding="utf-8") as f:
                    cmp_ = json.load(f)
            except Exception:
                cmp_ = None
        if cmp_:
            from ..cloud_compare import table_rows
            self.ec_info.configure(text=f"Measured comparison on the first {cmp_.get('seconds')} s "
                                        f"of {cmp_.get('video')} - same video, AI on this device vs "
                                        "AI in the cloud.")
            self.ec_table.set(["Measured", "Edge", "Cloud"], table_rows(cmp_),
                              widths={"Measured": 260, "Edge": 260, "Cloud": 300})
            img = cv2.imread(os.path.join(folder, "edge_vs_cloud.png"))
            self.ec_chart.show(img) if img is not None else self.ec_chart.clear()
            return
        p = s.get("processing") or {"mode": "Edge"}
        mode = p.get("mode", "Edge")
        rows = [("Processed on", mode), ("Frames processed", str(p.get("frames", s.get("frames_processed", 0)))),
                ("Time per frame", f"{p.get('ms_per_frame', 0):.0f} ms"),
                ("Frames per second", f"{p.get('proc_fps', 0):.1f}")]
        if mode == "Cloud":
            rows += [("  of which network", f"{p.get('avg_network_ms', 0):.0f} ms"),
                     ("  of which AI on the server", f"{p.get('avg_server_ms', 0):.0f} ms"),
                     ("Slowest 5% of frames", f"{p.get('p95_roundtrip_ms', 0):.0f} ms"),
                     ("Frames lost on the way", f"{p.get('frames_lost', 0)} ({p.get('lost_pct', 0)} %)"),
                     ("Uploaded", f"{p.get('upload_mb', 0)} MB  ({p.get('avg_frame_kb', 0)} KB per frame)"),
                     ("Server", f"{p.get('server', '')}  ({p.get('server_device', '')})")]
        else:
            ec = s.get("edge_cloud", {})
            rows += [("Data that would leave the camera", f"{ec.get('bytes', 0):,} bytes of JSON"),
                     ("JSON messages", str(ec.get("messages", 0))),
                     ("Delivered to a cloud server", str(ec.get("delivered", 0)))]
        self.ec_info.configure(text="This run only. Run a comparison to measure Edge and Cloud "
                                    "side by side on the same video.")
        self.ec_table.set(["", "This run"], rows, widths={"": 260, "This run": 420})
        self.ec_chart.clear()

    def _open(self, name):
        if self.folder and not open_path(os.path.join(self.folder, name) if name else self.folder):
            self.app.toast(f"{name or 'Folder'} not found.", "warning")

    def load(self, folder):
        path = os.path.join(folder, "summary.json")
        try:
            with open(path, encoding="utf-8") as f:
                s = json.load(f)
        except Exception:
            self.app.toast("That folder has no summary.json - choose a results_... folder.",
                           "error")
            return
        self.folder, self.summary = folder, s
        from ..config import load_json, save_json
        rec = [folder] + [f for f in (load_json("recent_results.json", []) or []) if f != folder]
        save_json("recent_results.json", rec[:15])
        self.refresh_recent()
        self.show_banner(fresh=False)
        ts = s.get("traffic_study", {})
        title = s.get("road_name") or s.get("source", "")
        self.sub.configure(text=f"{title}  ·  {s.get('video_duration_s', 0)} s analysed  ·  "
                                f"{s.get('created', '')}")
        for b in (self.b_report, self.b_video, self.b_folder, self.b_copy):
            b.configure(state="normal")
        grade = ts.get("los", "–")
        self.los_badge.configure(text=grade, fg_color=T.LOS_COLORS.get(grade, T.CARD_HI),
                                 text_color="#ffffff")
        self.los_text.configure(text=f"{ts.get('los_meaning', '')}\nV/C {ts.get('vc_ratio', 0)}")
        self.k["count"].set(str(ts.get("volume_counted", 0)),
                            f"{s.get('total_vehicles', 0)} tracked")
        self.k["flow"].set(f"{ts.get('flow_vph', 0):,.0f}", "veh/h")
        self.k["pcu"].set(f"{ts.get('pcu_per_hour', 0):,.0f}", "PCU/h")
        self.k["speed"].set(f"{ts.get('space_mean_speed_kmh', 0)}", "km/h (est.)")
        al = s.get("alerts", {})
        self.k["alerts"].set(str(al.get("overspeed", 0) + al.get("wrong_way", 0)),
                             f"{al.get('overspeed', 0)} speed · {al.get('wrong_way', 0)} wrong way")

        img = cv2.imread(os.path.join(folder, "report.png"))
        self.chart.show(img) if img is not None else self.chart.clear()
        img = cv2.imread(os.path.join(folder, "heatmap.png"))
        self.heat.show(img) if img is not None else self.heat.clear()
        self._fill_study(ts)
        self._fill_csv(self.vehicles, os.path.join(folder, "vehicles.csv"), alert_col=9,
                       widths={"vehicle_id": 80, "type": 100, "alerts": 160})
        self._fill_csv(self.alerts, os.path.join(folder, "alerts.csv"))
        self._fill_edge(folder, s)
        self._fill_compare(folder, s)
        self.tabs.set("Overview")

    def on_show(self):
        self.refresh_recent()

    def _fill_study(self, ts):
        if not ts:
            return
        fd, bd = ts["flow_vph_by_direction"], ts["volume_by_direction"]
        rows = [
            ("Vehicles counted", f"{ts['volume_counted']}  (F {bd['Forward']} / B {bd['Backward']})"),
            ("Flow rate q", f"{ts['flow_vph']:,.0f} veh/h"),
            ("  Forward / Backward", f"{fd['Forward']:,.0f} / {fd['Backward']:,.0f} veh/h"),
            ("Flow in PCU", f"{ts['pcu_per_hour']:,.0f} PCU/h"),
            ("Capacity", f"{ts['capacity_pcu_h']:,} PCU/h"),
            ("V/C ratio", f"{ts['vc_ratio']:.2f}"),
            ("Level of Service", f"{ts['los']}  ({ts['los_meaning']})"),
            ("Time-mean speed", f"{ts['time_mean_speed_kmh']} km/h"),
            ("Space-mean speed", f"{ts['space_mean_speed_kmh']} km/h"),
            ("Density k = q / vs", f"{ts['density_veh_per_km']} veh/km"),
            ("Peak flow rate", f"{ts['peak_flow_rate_vph']:,} veh/h"),
            ("Heavy vehicles", f"{ts['heavy_vehicle_pct']} %"),
            ("Two-wheelers", f"{ts['two_wheeler_pct']} %"),
        ]
        self.study.set(["Measure", "Value"], rows, widths={"Measure": 170, "Value": 280})
        types = sorted({k.split("|")[0] for r in ts["intervals"] for k in r["counts"]})
        short = {"motorcycle": "moto", "bicycle": "bike"}
        cols = ["Interval"] + [f"{short.get(t, t)} {d[0]}" for d in ("Forward", "Backward")
                               for t in types] + ["Total", "PCU"]
        data = []
        for r in ts["intervals"]:
            data.append([f"{clock(r['start_s'])}–{clock(r['end_s'])}"] +
                        [r["counts"].get(f"{t}|{d}", 0) for d in ("Forward", "Backward")
                         for t in types] + [r["total"], r["pcu"]])
        self.counts.set(cols, data, widths={c: 70 for c in cols} | {"Interval": 120})
        self.notes.configure(text="   ".join(ts.get("notes", [])))

    def _fill_csv(self, table, path, alert_col=None, widths=None):
        try:
            with open(path, encoding="utf-8") as f:
                rows = list(csv.reader(f))
        except Exception:
            rows = []
        nice = {"vehicle_id": "ID", "type": "Type", "direction": "Direction",
                "avg_speed_kmh": "Avg km/h", "top_speed_kmh": "Top km/h",
                "first_seen_s": "First seen (s)", "last_seen_s": "Last seen (s)",
                "time_on_screen_s": "On screen (s)", "crossed_line": "Crossed",
                "alerts": "Alerts", "time_s": "Time (s)", "alert": "Alert",
                "speed_kmh": "Speed km/h"}
        if rows:
            head = [nice.get(h, h) for h in rows[0]]
            table.set(head, rows[1:], widths={nice.get(k, k): v for k, v in (widths or {}).items()},
                      alert_col=alert_col)

    def _fill_edge(self, folder, s):
        ec = s.get("edge_cloud", {})
        video = os.path.join(folder, "annotated_video.mp4")
        vsize = os.path.getsize(video) if os.path.exists(video) else 0
        n = ec.get("messages", 0)
        info = f"{n} message{'s' if n != 1 else ''}  ·  {ec.get('bytes', 0):,} bytes in total"
        if vsize:
            info += f"   vs   {vsize / 1e6:,.1f} MB of video  (≈{vsize / max(ec.get('bytes', 1), 1):,.0f}× less data)"
        self.edge_info.configure(text=info)
        self.edge_box.configure(state="normal")
        self.edge_box.delete("1.0", "end")
        path = os.path.join(folder, "edge_payloads.jsonl")
        try:
            with open(path, encoding="utf-8") as f:
                for i, line in enumerate(f):
                    if i >= 25:
                        self.edge_box.insert("end", "...\n")
                        break
                    self.edge_box.insert("end", json.dumps(json.loads(line), indent=2) + "\n\n")
        except Exception:
            self.edge_box.insert("end", "No edge messages in this result.")
        self.edge_box.configure(state="disabled")


# ============================================================== SETTINGS ====
class SettingsPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app, "Settings", "Saved automatically")
        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self.w = {}
        sc = self.scroll

        c = Card(sc, "Updates", "New versions install in one click - no reinstalling.")
        c.pack(fill="x", padx=12, pady=8)
        urow = ctk.CTkFrame(c, fg_color="transparent")
        urow.pack(fill="x", padx=18, pady=(0, 4))
        ctk.CTkLabel(urow, text=f"Installed: v{__version__}", font=T.font(13, "bold")).pack(
            side="left")
        self.upd_state = ctk.CTkLabel(urow, text="", font=T.font(12), text_color=T.SUB)
        self.upd_state.pack(side="left", padx=14)
        self.upd_notes = ctk.CTkTextbox(c, height=120, font=T.font(12), wrap="word",
                                        fg_color=T.PANEL)
        self.upd_notes.insert("end", "Press 'Check for updates' to see the latest release.")
        self.upd_notes.configure(state="disabled")
        self.upd_notes.pack(fill="x", padx=18, pady=(4, 6))
        brow = ctk.CTkFrame(c, fg_color="transparent")
        brow.pack(fill="x", padx=18, pady=(2, 4))
        self.upd_check = primary_button(brow, "Check for updates", self.check_updates, width=160,
                                        height=34)
        self.upd_check.pack(side="left")
        self.upd_install = ghost_button(brow, "Update now", self.install_update, width=110,
                                        state="disabled")
        self.upd_install.pack(side="left", padx=8)
        from ..updater import RELEASES_PAGE
        ghost_button(brow, "All releases ↗", lambda: webbrowser.open(RELEASES_PAGE),
                     width=120).pack(side="left")
        self._switch(c, "auto_update_check", "Check for updates when the app starts")
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()
        self.upd_info = None
        self.upd_result = None
        self.after(500, self._upd_tick)
        self.after(600, self._speed_tick)

        c = Card(sc, "Detection", "Choose speed vs accuracy for your computer.")
        c.pack(fill="x", padx=12, pady=8)
        self._seg(c, "ai_model", "AI model", ["YOLOv8", "YOLO11"],
                  "YOLO11 is newer and a little more accurate at the same speed. YOLOv8 is the "
                  "classic model the app used before.")
        self._seg(c, "model_size", "Model size", list(MODEL_SIZES),
                  "Fast runs on any laptop and on graphics cards. Balanced/Accurate download once "
                  "(22-52 MB) and run on the CPU or Intel chips.")
        self._seg(c, "image_size", "Detail level", ["480", "640", "960", "1280"],
                  "Higher finds small, far-away vehicles: 960 finds ~20% more than 640, 1280 "
                  "~30% more, but each step is about 2× slower. 640 for slow laptops.", cast=int)
        self._seg(c, "device", "Processor", ["Auto", "CPU", "Intel GPU", "Intel NPU",
                                              "NVIDIA GPU", "AMD GPU"],
                  "Auto picks the fastest chip (press 'Test speed' once). NVIDIA and AMD graphics "
                  "cards run through DirectML, Intel chips through OpenVINO.")
        r = Row(c, "Your hardware", "")
        self.hw_lbl = ctk.CTkLabel(r.right, text="Detecting...", font=T.font(11),
                                   text_color=T.SUB, wraplength=520, justify="right")
        self.hw_lbl.pack(side="left", padx=(0, 10))
        self.speed_btn = ghost_button(r.right, "Test speed", self.test_speed, width=100)
        self.speed_btn.pack(side="left")
        self.speed_box = ctk.CTkLabel(c, text="", font=T.font(11, mono=True), text_color=T.TEXT,
                                      justify="left", anchor="w")
        self.speed_box.pack(fill="x", padx=18)
        self.speed_result = None
        threading.Thread(target=self._detect_hw, daemon=True).start()
        self._slider(c, "confidence", "Detection confidence", 0.05, 0.8, 15,
                     lambda v: f"{v:.2f}", "Low values work best with tracking (default 0.10).")
        r = Row(c, "Vehicle types", "Untick types you don't want to track.")
        self.class_vars = {}
        for cid, name in VEHICLE_CLASSES.items():
            var = ctk.BooleanVar()
            cb = ctk.CTkCheckBox(r.right, text=name.capitalize(), variable=var, width=20,
                                 font=T.font(12), command=self._classes_changed)
            cb.pack(side="left", padx=(10, 0))
            self.class_vars[cid] = var
        self._switch(c, "detect_people_animals", "Also count pedestrians and animals",
                     "People, cows, dogs, horses, sheep and cats - counted separately from vehicles, "
                     "with an alert when an animal is on the road.")
        self._switch(c, "detect_colors", "Name the colour of each vehicle")
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

        c = Card(sc, "Counting & alerts")
        c.pack(fill="x", padx=12, pady=8)
        self._seg(c, "orientation", "Counting line", ["Horizontal", "Vertical"],
                  "Horizontal when traffic moves up/down the screen, vertical when left/right.")
        self._slider(c, "line_position", "Line position", 0.05, 0.95, 90,
                     lambda v: f"{v * 100:.0f}%")
        self._slider(c, "speed_limit_kmh", "Speed limit alert", 0, 150, 30,
                     lambda v: "Off" if v < 1 else f"{v:.0f} km/h")
        self._seg(c, "wrong_way", "Wrong-way alert", ["Off", "Forward", "Backward"],
                  "Forward = away from the camera (up) or to the right.")
        self._slider(c, "speed_calibration", "Speed calibration", 0.5, 2.0, 30,
                     lambda v: f"×{v:.2f}", "If a car you know drove 30 km/h shows 20, use ×1.50.")
        self._slider(c, "min_track_sec", "Minimum time on screen", 0.3, 2.0, 17,
                     lambda v: f"{v:.1f} s", "Ignores flickering detections shorter than this.")
        self._slider(c, "min_box_frac", "Smallest vehicle to count", 0.0, 0.05, 25,
                     lambda v: f"{v * 100:.1f}% of width",
                     "Lower counts far-away vehicles too (default 1.2%).")
        self._switch(c, "alert_sound", "Beep when an alert happens")
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

        c = Card(sc, "Traffic study", "Used for PCU, V/C ratio and Level of Service.")
        c.pack(fill="x", padx=12, pady=8)
        self._entry(c, "road_name", "Road / location name", "e.g. Jinnah Road, Quetta", width=260)
        self._entry(c, "lanes", "Number of lanes", "Total lanes on the counted section",
                    cast=int, width=80)
        self._entry(c, "lane_capacity", "Capacity per lane", "PCU per hour per lane "
                    "(urban road ≈ 1,200 · highway ≈ 1,800-2,000)", cast=int, width=80)
        r = Row(c, "PCU factors", "Passenger Car Units for each vehicle type")
        self.pcu_entries = {}
        for name in DEFAULT_PCU:
            ctk.CTkLabel(r.right, text=name[:5], font=T.font(11), text_color=T.SUB).pack(
                side="left", padx=(8, 2))
            e = ctk.CTkEntry(r.right, width=46, height=28, font=T.font(12))
            e.pack(side="left")
            e.bind("<FocusOut>", lambda ev: self._pcu_changed())
            e.bind("<Return>", lambda ev: self._pcu_changed())
            self.pcu_entries[name] = e
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

        c = Card(sc, "Performance & output")
        c.pack(fill="x", padx=12, pady=8)
        self._seg(c, "frame_stride", "Process every", ["1", "2", "3", "4"],
                  "Process every Nth frame of a video file. 2-3 is much faster.", cast=int)
        self._switch(c, "save_video", "Save annotated video")
        self._switch(c, "open_when_done", "Play the video when finished")
        r = Row(c, "Results folder", "Empty = next to the video (cameras: Documents)")
        self.out_lbl = ctk.CTkLabel(r.right, text="", font=T.font(11), text_color=T.SUB)
        self.out_lbl.pack(side="left", padx=8)
        ghost_button(r.right, "Choose", self._choose_out, width=70).pack(side="left")
        ghost_button(r.right, "Clear", lambda: self._set_out(""), width=60).pack(side="left",
                                                                                padx=(6, 0))
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

        c = Card(sc, "Cloud",
                 "Where the AI runs and where JSON goes. The Cloud page has the connect button.")
        c.pack(fill="x", padx=12, pady=8)
        self._seg(c, "processing", "Process on", ["Edge", "Cloud", "Hybrid"],
                  "Edge = this device · Cloud = upload frames · Hybrid = this device + JSON to cloud")
        self._seg(c, "cloud_server", "Cloud server", ["Built-in", "Online", "Custom"],
                  "Built-in runs a real server program on this PC.")
        self._entry(c, "cloud_server_url", "Online / custom server address",
                    "e.g. https://yourname-smart-traffic-cloud.hf.space", width=300,
                    allow_empty=True)
        self._entry(c, "server_port", "Built-in server port", "Change if 8765 is busy",
                    cast=int, width=80)
        self._entry(c, "camera_name", "Camera name", "Shown in every message", width=200)
        self._entry(c, "cloud_url", "Extra JSON destination (optional)",
                    "Also POST every edge message to this URL", width=300, allow_empty=True)
        self._slider(c, "sync_interval_sec", "Send summary every", 5, 60, 11,
                     lambda v: f"{v:.0f} s")
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

        c = Card(sc, "Advanced tools")
        c.pack(fill="x", padx=12, pady=(8, 20))
        r = Row(c, "Reset all settings")
        ghost_button(r.right, "Reset", self._reset, width=80).pack()
        r = Row(c, "Settings & logs folder")
        ghost_button(r.right, "Open", lambda: open_path(app_data_dir()), width=80).pack()
        ctk.CTkFrame(c, height=8, fg_color="transparent").pack()

    # -- control builders --
    def _seg(self, parent, attr, label, values, hint=None, cast=str):
        r = Row(parent, label, hint)
        w = ctk.CTkSegmentedButton(r.right, values=values, font=T.font(12),
                                   command=lambda v: self.app.set_setting(attr, cast(v)))
        w.pack()
        self.w[attr] = ("seg", w)

    def _slider(self, parent, attr, label, lo, hi, steps, fmt, hint=None):
        r = Row(parent, label, hint)
        val = ctk.CTkLabel(r.right, text="", font=T.font(12), text_color=T.SUB, width=70,
                           anchor="e")

        def changed(v):
            val.configure(text=fmt(v))
            self.app.set_setting(attr, round(float(v), 3))
        w = ctk.CTkSlider(r.right, from_=lo, to=hi, number_of_steps=steps, width=220,
                          command=changed)
        w.pack(side="left")
        val.pack(side="left", padx=(8, 0))
        self.w[attr] = ("slider", w, val, fmt)

    def _switch(self, parent, attr, label, hint=None):
        r = Row(parent, label, hint)
        var = ctk.BooleanVar()
        w = ctk.CTkSwitch(r.right, text="", variable=var, width=46,
                          command=lambda: self.app.set_setting(attr, bool(var.get())))
        w.pack()
        self.w[attr] = ("switch", var)

    def _entry(self, parent, attr, label, hint=None, cast=str, width=160, allow_empty=False):
        r = Row(parent, label, hint)
        e = ctk.CTkEntry(r.right, width=width, height=30, font=T.font(12))
        e.pack()

        def commit(ev=None):
            try:
                if cast is str and not allow_empty and not e.get().strip():
                    return
                v = cast(e.get().strip())
                if cast is int and v <= 0:
                    raise ValueError
                self.app.set_setting(attr, v)
            except ValueError:
                self.app.toast(f"{label}: please enter a positive number.", "warning")
        e.bind("<FocusOut>", commit)
        e.bind("<Return>", commit)
        self.w[attr] = ("entry", e)

    # -- sync with app.settings --
    def on_show(self):
        s = self.app.settings
        for attr, spec in self.w.items():
            v = getattr(s, attr)
            if spec[0] == "seg":
                spec[1].set(str(v))
            elif spec[0] == "slider":
                spec[1].set(v)
                spec[2].configure(text=spec[3](v))
            elif spec[0] == "switch":
                spec[1].set(bool(v))
            elif spec[0] == "entry":
                spec[1].delete(0, "end")
                spec[1].insert(0, str(v))
        for cid, var in self.class_vars.items():
            var.set(cid in s.classes)
        for name, e in self.pcu_entries.items():
            e.delete(0, "end")
            e.insert(0, f"{s.pcu.get(name, 1.0):g}")
        self.out_lbl.configure(text=self._short(s.output_dir) or "Default")

    @staticmethod
    def _short(p):
        return p if len(p) < 34 else "..." + p[-31:]

    def _classes_changed(self):
        self.app.set_setting("classes", {cid: VEHICLE_CLASSES[cid]
                                         for cid, var in self.class_vars.items() if var.get()})

    def _pcu_changed(self):
        pcu = {}
        for name, e in self.pcu_entries.items():
            try:
                pcu[name] = max(0.1, float(e.get()))
            except ValueError:
                pcu[name] = DEFAULT_PCU[name]
        self.app.set_setting("pcu", pcu)

    def _choose_out(self):
        d = filedialog.askdirectory(title="Where should results be saved?")
        if d:
            self._set_out(d)

    def _set_out(self, d):
        self.app.set_setting("output_dir", d)
        self.out_lbl.configure(text=self._short(d) or "Default")

    # -- hardware --
    def _detect_hw(self):
        try:
            from ..accel import hardware_summary, resolve
            text = hardware_summary()
            label = resolve(self.app.settings.device)[2]
            self.speed_result = ("hw", f"{text}\nAuto uses: {label}")
        except Exception as e:
            self.speed_result = ("hw", f"Could not detect ({e})")

    def test_speed(self):
        page = self.app.pages["analyze"]
        frame = page.preview if page.preview is not None else None
        if page.busy:
            self.app.toast("Wait for the analysis to finish first.", "info")
            return
        self.speed_btn.configure(state="disabled", text="Testing...")
        s = self.app.settings

        def work():
            import numpy as np
            from ..accel import speed_test
            f = frame if frame is not None else np.full((1080, 1920, 3), 90, np.uint8)
            try:
                res = speed_test(f, imgsz=int(s.image_size), size=s.model_size, family=s.ai_model,
                                 progress=lambda m: setattr(self, "speed_result", ("prog", m)))
                self.speed_result = ("done", res)
            except Exception as e:
                self.speed_result = ("err", str(e))
        threading.Thread(target=work, daemon=True).start()

    def _speed_tick(self):
        r, self.speed_result = self.speed_result, None
        if r:
            if r[0] == "hw":
                self.hw_lbl.configure(text=r[1])
            elif r[0] == "prog":
                self.speed_box.configure(text=r[1])
            elif r[0] == "err":
                self.speed_btn.configure(state="normal", text="Test speed")
                self.speed_box.configure(text=f"Speed test failed: {r[1][:120]}")
            else:
                self.speed_btn.configure(state="normal", text="Test speed")
                ok = [x for x in r[1] if x[1] is not None]
                best = min((x for x in ok if x[0] != "CPU (plain)"), key=lambda x: x[1],
                           default=None)
                lines = []
                for opt, ms, label in r[1]:
                    if ms is None:
                        lines.append(f"  {label}")
                    else:
                        star = "  ← fastest, Auto will use this" if best and opt == best[0] else ""
                        lines.append(f"  {label:<34}{ms:7.0f} ms/frame  ({1000 / ms:5.1f} fps){star}")
                self.speed_box.configure(text="\n".join(lines))
                if best:
                    self.app.toast(f"Fastest on this PC: {best[2]} ({best[1]:.0f} ms per frame).",
                                   "success")
                threading.Thread(target=self._detect_hw, daemon=True).start()
        self.after(300, self._speed_tick)

    # -- updates --
    def check_updates(self):
        self.upd_check.configure(state="disabled", text="Checking...")
        self.upd_state.configure(text="Asking GitHub...", text_color=T.SUB)

        def work():
            from .. import updater
            try:
                self.upd_result = ("ok", updater.latest())
            except Exception as e:
                self.upd_result = ("err", str(e))
        threading.Thread(target=work, daemon=True).start()

    def _upd_tick(self):
        r, self.upd_result = self.upd_result, None
        if r:
            self.upd_check.configure(state="normal", text="Check for updates")
            if r[0] == "err":
                self.upd_state.configure(text="Could not reach GitHub (no internet?)",
                                         text_color=T.RED)
            elif not r[1]:
                self.upd_state.configure(text="No releases published yet", text_color=T.SUB)
            else:
                i = r[1]
                self.upd_info = i
                pub = f"  ·  released {i['published']}" if i.get("published") else ""
                if i["newer"]:
                    self.upd_state.configure(text=f"Version {i['version']} is available{pub}",
                                             text_color=T.AMBER)
                    self.upd_install.configure(state="normal")
                else:
                    self.upd_state.configure(text=f"You have the latest version "
                                                  f"(newest: {i['version']}{pub}) ✓",
                                             text_color=T.GREEN)
                    self.upd_install.configure(state="disabled")
                self.upd_notes.configure(state="normal")
                self.upd_notes.delete("1.0", "end")
                self.upd_notes.insert("end", f"{i['name']}\n\n{i['notes'] or 'No release notes.'}")
                self.upd_notes.configure(state="disabled")
        self.after(400, self._upd_tick)

    def install_update(self):
        if self.upd_info and self.upd_info.get("newer"):
            self.app._on_update(self.upd_info, True, None, None)

    def _reset(self):
        self.app.settings = Settings()
        self.app.save_settings_now()
        self.on_show()
        self.app.pages["analyze"].refresh_controls()
        self.app.toast("Settings reset to defaults.", "success")


# ============================================================== FEEDBACK ====
class FeedbackPage(Page):
    def __init__(self, master, app):
        super().__init__(master, app, "Feedback", "Goes straight to the developer")
        wrap = ctk.CTkScrollableFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        c = Card(wrap, "Tell me what you think",
                 "Found a bug? Have an idea for a feature or for your city's roads? "
                 "Every message is read.")
        c.pack(fill="x", padx=12, pady=8)
        r = Row(c, "Type")
        self.kind = ctk.CTkSegmentedButton(r.right, values=["Bug", "Idea", "Question", "Praise"],
                                           font=T.font(12))
        self.kind.set("Idea")
        self.kind.pack()
        r = Row(c, "Rating")
        self.rating = 0
        self.stars = []
        for i in range(5):
            b = ctk.CTkLabel(r.right, text="★", font=T.font(22), text_color=T.BORDER,
                             cursor="hand2", width=28)
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, n=i + 1: self._rate(n))
            self.stars.append(b)
        r = Row(c, "Your name", "Optional")
        self.name = ctk.CTkEntry(r.right, width=260, height=32)
        self.name.pack()
        r = Row(c, "Your email", "Optional - only if you'd like a reply")
        self.email = ctk.CTkEntry(r.right, width=260, height=32)
        self.email.pack()
        ctk.CTkLabel(c, text="Message", font=T.font(13), anchor="w").pack(fill="x", padx=18,
                                                                         pady=(8, 4))
        self.msg = ctk.CTkTextbox(c, height=170, font=T.font(13), wrap="word")
        self.msg.pack(fill="x", padx=18)
        self.sysinfo = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(c, text="Include app version and Windows/OS version (helps fix bugs)",
                        variable=self.sysinfo, font=T.font(12)).pack(anchor="w", padx=18,
                                                                     pady=12)
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 18))
        self.send_btn = primary_button(row, "Send feedback", self.send, width=150)
        self.send_btn.pack(side="left")
        ghost_button(row, "Use my email app instead", self.mailto, width=200).pack(
            side="left", padx=10)
        ghost_button(row, "Report on GitHub", self.github, width=140).pack(side="left")

    def _rate(self, n):
        self.rating = n
        for i, s in enumerate(self.stars):
            s.configure(text_color=T.AMBER if i < n else T.BORDER)

    def _data(self):
        from ..feedback import build_message
        return build_message(self.kind.get(), self.rating or "-", self.msg.get("1.0", "end"),
                             self.name.get(), self.email.get(), self.sysinfo.get())

    def send(self):
        text = self.msg.get("1.0", "end").strip()
        if len(text) < 3:
            self.app.toast("Please write a short message first.", "warning")
            return
        data = self._data()
        self.send_btn.configure(state="disabled", text="Sending...")

        def work():
            from ..feedback import send
            ok, msg = send(data)
            self.app.post(("feedback", ok, msg))
        threading.Thread(target=work, daemon=True).start()

    def sent(self, ok, msg):
        self.send_btn.configure(state="normal", text="Send feedback")
        self.app.toast(msg, "success" if ok else "warning", duration=7)
        if ok:
            self.msg.delete("1.0", "end")
            self._rate(0)

    def mailto(self):
        from ..feedback import mailto_link
        webbrowser.open(mailto_link(self._data()))

    def github(self):
        from ..feedback import github_issue_link
        webbrowser.open(github_issue_link(self._data()))


# ================================================================= ABOUT ====
ROADMAP = [
    ("Available", "Vehicle detection & tracking in videos, laptop cameras and CCTV (Hikvision, "
                  "Dahua, CP Plus, Tapo, Reolink, EZVIZ and more)"),
    ("Available", "Speed, direction, line counting, overspeed, wrong-way and animal-on-road alerts"),
    ("Available", "Pedestrians and animals, vehicle colours and a live congestion level"),
    ("Available", "Camera calibration: measured speeds, headways and travel time in real metres"),
    ("Available", "Traffic study: flow, PCU/h, V/C, Level of Service, PHF, 85th percentile speed, "
                  "headways, occupancy, density and a printable report"),
    ("Available", "NVIDIA and AMD graphics cards (DirectML), Intel GPU / NPU (OpenVINO), "
                  "YOLOv8 and YOLO11 models"),
    ("Available", "Edge, Cloud and Hybrid processing with a built-in or free online server"),
    ("Next - v1.1", "Intersections: turning movement counts and diagram, lane-wise volume, queue "
                    "length, intersection delay and signal timing advice"),
    ("Next - v1.2", "Safety and environment: near-miss conflict analysis, pedestrian crossing "
                    "times, trajectory heatmaps, emission estimates, growth forecasting"),
    ("Next - v1.3", "Several CCTV cameras at once with combined statistics, and export to the "
                    "SUMO traffic simulator"),
    ("Planned", "Number plates, helmet detection and Pakistani vehicle types "
                "(rickshaw, qingqi) with a local dataset"),
]



class AboutPage(Page):
    def check_updates(self):
        self.upd_btn.configure(state="disabled")
        self.upd_lbl.configure(text="Checking...", text_color=T.SUB)
        self.app.check_updates(manual=True, done=self._checked)

    def _checked(self, info, error=None):
        self.upd_btn.configure(state="normal")
        if error:
            self.upd_lbl.configure(text="Could not check (no internet?)", text_color=T.RED)
        elif info:
            self.upd_lbl.configure(text=f"Version {info['version']} is available", text_color=T.AMBER)
        else:
            self.upd_lbl.configure(text=f"You have the latest version ({__version__}) ✓",
                                   text_color=T.GREEN)

    def __init__(self, master, app):
        super().__init__(master, app, "About")
        wrap = self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        hero = Card(wrap)
        hero.pack(fill="x", padx=12, pady=8)
        row = ctk.CTkFrame(hero, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=20)
        try:
            img = Image.open(resource_path(os.path.join("assets", "icon.png")))
            self._icon = ctk.CTkImage(img, img, size=(84, 84))
            ctk.CTkLabel(row, image=self._icon, text="").pack(side="left", padx=(0, 18))
        except Exception:
            pass
        col = ctk.CTkFrame(row, fg_color="transparent")
        col.pack(side="left", fill="x", expand=True)
        line = ctk.CTkFrame(col, fg_color="transparent")
        line.pack(anchor="w")
        ctk.CTkLabel(line, text=APP_NAME, font=T.font(26, "bold")).pack(side="left")
        Pill(line, "IN DEVELOPMENT").pack(side="left", padx=12, pady=(6, 0))
        ctk.CTkLabel(col, text=f"Version {__version__}  ·  AI traffic analysis on the edge, "
                               "in the cloud, or both", font=T.font(13),
                     text_color=T.SUB, anchor="w").pack(anchor="w", pady=(4, 0))
        ctk.CTkLabel(col, text="This app is still in development. Features marked “Planned” "
                               "below are coming in future versions.",
                     font=T.font(12), text_color=T.AMBER, anchor="w").pack(anchor="w", pady=(6, 0))
        urow = ctk.CTkFrame(col, fg_color="transparent")
        urow.pack(anchor="w", pady=(10, 0))
        self.upd_btn = ghost_button(urow, "Check for updates", self.check_updates, width=150)
        self.upd_btn.pack(side="left")
        self.upd_lbl = ctk.CTkLabel(urow, text="", font=T.font(12), text_color=T.SUB)
        self.upd_lbl.pack(side="left", padx=10)

        me = Card(wrap, "Made by " + __author__)
        me.pack(fill="x", padx=12, pady=8)
        ctk.CTkLabel(me, text="Civil Engineering student at NUST Balochistan Campus. "
                              "I built Smart Traffic Monitor to bring computer vision to "
                              "traffic engineering: counting, speed studies and road-safety "
                              "monitoring that normally take a team with clipboards can now "
                              "run automatically on any camera.",
                     font=T.font(13), text_color=T.SUB, justify="left", anchor="w",
                     wraplength=760).pack(fill="x", padx=18)
        links = ctk.CTkFrame(me, fg_color="transparent")
        links.pack(anchor="w", padx=18, pady=(12, 18))
        for label, handle in [("GitHub", "hamzathecarter"), ("LinkedIn", "Muhammad Hamza"),
                              ("Instagram", "@hamzaathecarter")]:
            ghost_button(links, f"{label}  ·  {handle}",
                         lambda u=LINKS[label]: webbrowser.open(u), width=190).pack(
                side="left", padx=(0, 8))

        what = Card(wrap, "What to expect",
                    "How it works today, and where it's going: each camera does the AI itself "
                    "and sends only tiny JSON messages to the cloud. The cloud combines "
                    "messages from every camera in the city.")
        what.pack(fill="x", padx=12, pady=8)
        for status, text in ROADMAP:
            r = ctk.CTkFrame(what, fg_color="transparent")
            r.pack(fill="x", padx=18, pady=4)
            ok = status == "Available"
            Pill(r, "AVAILABLE" if ok else status.upper(), color=T.GREEN if ok else T.ACCENT,
                 bg="#12301f" if ok else T.ACCENT_DIM).pack(side="left", anchor="n")
            ctk.CTkLabel(r, text=text, font=T.font(13), justify="left", anchor="w",
                         wraplength=680).pack(side="left", padx=12, fill="x")
        flow = ctk.CTkLabel(what, text="Camera (edge AI)  →  JSON message, a few hundred bytes  "
                                       "→  Cloud: sync · alerts · watchlist · dashboards  →  "
                                       "Traffic police & city planners",
                            font=T.font(12, "bold"), text_color=T.AMBER, wraplength=760,
                            justify="left", anchor="w")
        flow.pack(fill="x", padx=18, pady=(12, 18))

        how = Card(wrap, "How it works")
        how.pack(fill="x", padx=12, pady=8)
        steps = [
            "Detect: YOLOv8 finds cars, motorcycles, buses, trucks and bicycles in each frame.",
            "Track: ByteTrack gives every vehicle an ID that follows it between frames.",
            "Measure: a vehicle's known size (a car is ~1.8 m wide) turns pixels into metres, "
            "so movement over time gives speed. Moving up/down (or left/right) gives direction.",
            "Count: vehicles crossing the line are counted by type and direction, converted to "
            "PCU, and compared with road capacity to get V/C and Level of Service.",
            "Report: annotated video, CSV tables, charts, heatmap, HTML study report and the "
            "edge JSON messages.",
        ]
        for i, s in enumerate(steps, 1):
            r = ctk.CTkFrame(how, fg_color="transparent")
            r.pack(fill="x", padx=18, pady=4)
            ctk.CTkLabel(r, text=str(i), width=26, height=26, corner_radius=13,
                         fg_color=T.AMBER_DIM, text_color=T.AMBER, font=T.font(12, "bold")).pack(
                side="left", anchor="n")
            ctk.CTkLabel(r, text=s, font=T.font(13), justify="left", anchor="w",
                         wraplength=700).pack(side="left", padx=12, fill="x")
        ctk.CTkFrame(how, height=10, fg_color="transparent").pack()

        keys = Card(wrap, "Keyboard shortcuts")
        keys.pack(fill="x", padx=12, pady=8)
        g = ctk.CTkFrame(keys, fg_color="transparent")
        g.pack(fill="x", padx=18, pady=(0, 16))
        for i, (k, d) in enumerate([("Ctrl + O", "Open a video"), ("F5", "Start"),
                                    ("Space", "Pause / resume"), ("Esc", "Stop and save"),
                                    ("Ctrl + 1…7", "Switch pages"),
                                    ("Click video", "Place the counting line")]):
            ctk.CTkLabel(g, text=k, font=T.font(12, "bold", mono=True), text_color=T.AMBER,
                         anchor="w", width=120).grid(row=i // 2, column=(i % 2) * 2, sticky="w",
                                                     pady=3)
            ctk.CTkLabel(g, text=d, font=T.font(12), text_color=T.SUB, anchor="w").grid(
                row=i // 2, column=(i % 2) * 2 + 1, sticky="w", padx=(0, 40))

        cr = Card(wrap, "Credits & license")
        self._cr = cr
        cr.pack(fill="x", padx=12, pady=(8, 20))
        ctk.CTkLabel(cr, text="Built with Python, Ultralytics YOLOv8, ByteTrack, OpenCV, "
                              "CustomTkinter and Matplotlib.\nOpen source under AGPL-3.0 - "
                              "github.com/hamzathecarter",
                     font=T.font(12), text_color=T.SUB, justify="left", anchor="w").pack(
            fill="x", padx=18, pady=(0, 16))


# ============================================================= BENCHMARK ====
class BenchmarkWindow(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Edge vs Cloud benchmark")
        self.geometry("1000x700")
        self.transient(app)
        self.result = None
        self.progress_val = None
        ctk.CTkLabel(self, text="Edge vs Cloud benchmark", font=T.font(20, "bold"),
                     anchor="w").pack(fill="x", padx=24, pady=(20, 2))
        ctk.CTkLabel(self, text="Processes the first 150 frames twice: on the device (edge) "
                                "and through a simulated cloud link with 0.15 s upload delay, "
                                "10% packet loss and a 30-frame outage.",
                     font=T.font(12), text_color=T.SUB, anchor="w", justify="left",
                     wraplength=940).pack(fill="x", padx=24)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=12)
        self.run_btn = primary_button(row, "Run benchmark", self.run, width=150)
        self.run_btn.pack(side="left")
        self.bar = ctk.CTkProgressBar(row, width=300)
        self.bar.set(0)
        self.bar.pack(side="left", padx=14)
        self.lbl = ctk.CTkLabel(row, text="", font=T.font(12), text_color=T.SUB)
        self.lbl.pack(side="left")
        self.table = DataTable(self)
        self.table.pack(fill="x", padx=24)
        self.table.configure(height=230)
        self.chart = ImageView(self, "", bg=T.BG)
        self.chart.pack(fill="both", expand=True, padx=24, pady=12)
        self.after(100, self._tick)

    def run(self):
        page = self.app.pages["analyze"]
        src = page.source
        if src is None or "://" in str(src) or str(src).isdigit():
            self.app.toast("Load a video file on the Analyze page first.", "warning")
            return
        if page.busy:
            self.app.toast("Wait for the current analysis to finish.", "warning")
            return
        self.run_btn.configure(state="disabled")
        out = os.path.join(os.path.dirname(os.path.abspath(src)), "benchmark_results")

        def work():
            from ..edge_cloud import compare
            try:
                self.result = compare(src, out, progress=lambda m, n, t:
                                      setattr(self, "progress_val", (m, n, t)))
            except Exception as e:
                self.app.post(("error", str(e), traceback.format_exc()))
                self.result = False
        threading.Thread(target=work, daemon=True).start()

    def _tick(self):
        if not self.winfo_exists():
            return
        if self.progress_val:
            m, n, t = self.progress_val
            self.bar.set(((0 if m == "Edge" else 1) + n / max(t, 1)) / 2)
            self.lbl.configure(text=f"{m} mode  ·  frame {n}/{t}")
        if self.result:
            r, self.result = self.result, None
            self.progress_val = None
            e, c = r["edge"], r["cloud"]
            rows = [("Time per frame", f"{e['avg_time_ms']:.0f} ms", f"{c['avg_time_ms']:.0f} ms"),
                    ("Data per frame", f"{e['avg_kb']:.2f} KB", f"{c['avg_kb']:,.1f} KB"),
                    ("Frames missed", f"{e['missed_pct']:.1f} %", f"{c['missed_pct']:.1f} %"),
                    ("Data per month (100 cameras)", f"{e['gb_month']:,.0f} GB",
                     f"{c['gb_month']:,.0f} GB"),
                    ("Cost per month", f"${e['cost_month']:,.2f}", f"${c['cost_month']:,.2f}"),
                    ("Privacy", "Counts only", "Full video")]
            self.table.set(["Metric", "Edge", "Cloud"], rows,
                           widths={"Metric": 260, "Edge": 200, "Cloud": 200})
            self.chart.show(cv2.imread(r["chart"]))
            self.bar.set(1)
            self.lbl.configure(text="Done")
            self.run_btn.configure(state="normal")
        elif self.result is False:
            self.result = None
            self.run_btn.configure(state="normal")
        self.after(100, self._tick)


# ================================================================ UPDATE ====
class UpdateWindow(ctk.CTkToplevel):
    """Shows a new version and installs it: small patch (restart) or full installer."""

    def __init__(self, app, info):
        super().__init__(app)
        from .. import updater
        self.app, self.info, self.updater = app, info, updater
        self.title("Update available")
        self.geometry("560x520")
        self.transient(app)
        self.state_msg = None
        self.prog_val = None
        ctk.CTkLabel(self, text=f"Version {info['version']} is available",
                     font=T.font(20, "bold"), anchor="w").pack(fill="x", padx=24, pady=(22, 2))
        kind = ("Small update - installs in seconds, no reinstall needed."
                if info.get("patch_url") else
                "Full update - the new installer will open. Your settings and results are kept.")
        ctk.CTkLabel(self, text=f"You have {__version__}.  {kind}", font=T.font(12),
                     text_color=T.SUB, anchor="w", justify="left", wraplength=500).pack(
            fill="x", padx=24)
        ctk.CTkLabel(self, text="What's new", font=T.font(13, "bold"), anchor="w").pack(
            fill="x", padx=24, pady=(14, 4))
        notes = ctk.CTkTextbox(self, height=220, font=T.font(12), wrap="word")
        notes.pack(fill="both", expand=True, padx=24)
        notes.insert("end", info.get("notes") or "Improvements and fixes.")
        notes.configure(state="disabled")
        self.bar = ctk.CTkProgressBar(self)
        self.bar.set(0)
        self.bar.pack(fill="x", padx=24, pady=(14, 4))
        self.lbl = ctk.CTkLabel(self, text="", font=T.font(11), text_color=T.SUB, anchor="w")
        self.lbl.pack(fill="x", padx=24)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=16)
        self.go = primary_button(row, "Update now", self.start, width=130)
        self.go.pack(side="right")
        ghost_button(row, "Later", self.destroy, width=80).pack(side="right", padx=8)
        ghost_button(row, "Skip this version", self.skip, width=130).pack(side="left")
        ghost_button(row, "View on GitHub", lambda: webbrowser.open(info["page"]),
                     width=120).pack(side="left", padx=8)
        self.after(150, self._tick)

    def skip(self):
        from ..config import save_json
        save_json("update.json", {"skip": self.info["version"]})
        self.destroy()

    def start(self):
        if self.updater.install_dir() is None:          # running from source code
            webbrowser.open(self.info["page"])
            self.destroy()
            return
        if not (self.info.get("patch_url") or self.info.get("setup_url")):
            webbrowser.open(self.info["page"])
            return
        self.go.configure(state="disabled", text="Downloading...")
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        prog = lambda v: setattr(self, "prog_val", v)
        try:
            if self.info.get("patch_url") and self.updater.install_patch(self.info, prog):
                self.state_msg = ("patched", None)
                return
            if self.info.get("setup_url"):
                self.updater.run_full_installer(self.info, prog)
                self.state_msg = ("installer", None)
            else:
                self.state_msg = ("page", None)
        except Exception as e:
            self.state_msg = ("error", (str(e), traceback.format_exc()))

    def _tick(self):
        if not self.winfo_exists():
            return
        if self.prog_val is not None:
            self.bar.set(self.prog_val)
            self.lbl.configure(text=f"Downloading... {self.prog_val * 100:.0f}%")
        if self.state_msg:
            kind, data = self.state_msg
            self.state_msg = None
            if kind == "patched":
                self.bar.set(1)
                self.lbl.configure(text="Update ready. Restart the app to finish.")
                self.go.configure(state="normal", text="Restart now", command=self._restart)
            elif kind == "installer":
                self.lbl.configure(text="The installer has opened. The app will now close.")
                self.after(1500, self.app._on_close)
            elif kind == "page":
                webbrowser.open(self.info["page"])
                self.destroy()
            else:
                from ..errors import show_error
                self.go.configure(state="normal", text="Try again")
                self.lbl.configure(text="Update failed.")
                show_error(*data, parent=self)
        self.after(150, self._tick)

    def _restart(self):
        self.updater.restart_app()
        self.app._on_close()
