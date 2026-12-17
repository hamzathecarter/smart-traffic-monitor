"""v1.0 screens: CCTV setup, camera calibration, How to, Results, Cloud, and the locked Extras."""

import hashlib
import json
import os
import threading
import webbrowser

import customtkinter as ctk
import cv2

from .. import cctv
from . import theme as T
from .icons import icon
from .widgets import Card, DataTable, ImageView, Kpi, ghost_button, primary_button


def _label(parent, text, size=12, color=None, weight="normal", wrap=0, **pack):
    lbl = ctk.CTkLabel(parent, text=text, font=T.font(size, weight), text_color=color or T.TEXT,
                       anchor="w", justify="left", wraplength=wrap)
    if pack is not None:
        lbl.pack(fill="x", **(pack or {}))
    return lbl


def _head(page, title, subtitle=""):
    head = ctk.CTkFrame(page, fg_color="transparent")
    head.pack(fill="x", padx=28, pady=(22, 12))
    ctk.CTkLabel(head, text=title, font=T.font(26, "bold", display=True), anchor="w").pack(side="left")
    if subtitle:
        ctk.CTkLabel(head, text=subtitle, font=T.font(13), text_color=T.SUB, anchor="w").pack(
            side="left", padx=14, pady=(8, 0))
    return head


def _modal(win, parent, title, size):
    win.title(title)
    win.geometry(size)
    win.transient(parent)
    win.configure(fg_color=T.BG)
    win.after(120, lambda: (win.grab_set(), win.focus_force(), T.dark_title_bar(win)))


# ================================================================ CCTV setup ==
class CctvDialog(ctk.CTkToplevel):
    """Add or edit a CCTV camera: brand -> link, find on network, test, save."""

    def __init__(self, app, cam=None, on_save=None):
        super().__init__(app)
        self.app, self.cam, self.on_save = app, cam, on_save
        _modal(self, app, "CCTV camera", "980x680")
        self.minsize(900, 620)
        self.state_q = None
        self.found = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.grid_columnconfigure(0, weight=0, minsize=470)
        left = ctk.CTkScrollableFrame(self, fg_color="transparent", width=440)
        left.grid(row=0, column=0, sticky="nsew", padx=(20, 10), pady=20)
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 20), pady=20)

        _label(left, "Add a CCTV camera" if cam is None else "Edit CCTV camera", 20, weight="bold",
               pady=(0, 2))
        _label(left, "Works with IP cameras and DVR/NVR recorders on the same network as this PC.",
               12, T.SUB, wrap=400, pady=(0, 12))

        f = Card(left)
        f.pack(fill="x")
        self.name = self._entry(f, "Name", "e.g. Main gate, Jinnah Road")
        self.brand = ctk.CTkOptionMenu(self._row(f, "Brand"), values=list(cctv.BRANDS),
                                       command=self._brand_changed, width=270, height=32,
                                       dynamic_resizing=False, font=T.font(12))
        self.brand.pack(side="right")
        self.note = _label(f, "", 11, T.SUB, wrap=380, padx=16, pady=(0, 6))
        frow = ctk.CTkFrame(f, fg_color="transparent")
        frow.pack(fill="x", padx=16, pady=(0, 8))
        self.find_btn = ghost_button(frow, "Find cameras on my network", self.find, width=210,
                                     image=icon("search", 14), compound="left")
        self.find_btn.pack(side="left")
        self.found_menu = ctk.CTkOptionMenu(frow, values=["-"], width=180, height=32,
                                            command=self._pick_found, font=T.font(12),
                                            dynamic_resizing=False)
        self.ip = self._entry(f, "IP address", "192.168.1.64")
        self.port = self._entry(f, "Port", "554", width=90)
        self.user = self._entry(f, "Username", "admin")
        self.pw = self._entry(f, "Password", "camera password", show="•")
        r = self._row(f, "Channel", "1 for a single camera. DVR/NVR: the camera's number.")
        self.channel = ctk.CTkOptionMenu(r, values=[str(i) for i in range(1, 33)], width=80,
                                         height=32, font=T.font(12))
        self.channel.pack(side="right")
        r = self._row(f, "Quality", "Sub stream is smaller - better on Wi-Fi and slow PCs.")
        self.stream = ctk.CTkSegmentedButton(r, values=["Main", "Sub"], font=T.font(12))
        self.stream.set("Main")
        self.stream.pack(side="right")
        self.full_row = self._row(f, "Full link")
        self.full = ctk.CTkEntry(self.full_row, width=300, height=32, font=T.font(12),
                                 placeholder_text="rtsp://user:pass@ip:554/...")
        self.full.pack(side="right")
        ctk.CTkFrame(f, height=8, fg_color="transparent").pack()

        # right: preview + test
        _label(right, "Preview", 15, weight="bold", pady=(0, 6))
        pv = Card(right)
        pv.pack(fill="both", expand=True)
        self.view = ImageView(pv, "Press 'Test connection' to see the camera here.")
        self.view.pack(fill="both", expand=True, padx=8, pady=8)
        self.link_lbl = _label(right, "", 11, T.MUTED, wrap=420, pady=(8, 2))
        self.status = _label(right, "", 12, T.SUB, wrap=420, pady=(0, 8))
        btns = ctk.CTkFrame(right, fg_color="transparent")
        btns.pack(fill="x")
        self.test_btn = ghost_button(btns, "Test connection", self.test, width=140)
        self.test_btn.pack(side="left")
        primary_button(btns, "Save camera", self.save, width=130).pack(side="right")
        if cam is not None:
            ghost_button(btns, "Delete", self.delete, width=80, text_color=T.RED).pack(
                side="right", padx=8)

        self._load(cam)
        for e in (self.ip, self.port, self.user, self.pw, self.full):
            e.bind("<KeyRelease>", lambda ev: self._show_link())
        self.after(200, self._tick)

    # -- building blocks --
    def _row(self, parent, label, hint=None):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=6)
        left = ctk.CTkFrame(row, fg_color="transparent")
        left.pack(side="left")
        ctk.CTkLabel(left, text=label, font=T.font(13), anchor="w").pack(anchor="w")
        if hint:
            ctk.CTkLabel(left, text=hint, font=T.font(10), text_color=T.MUTED, anchor="w",
                         wraplength=200, justify="left").pack(anchor="w")
        return row

    def _entry(self, parent, label, placeholder, width=220, show=None):
        e = ctk.CTkEntry(self._row(parent, label), width=width, height=32, font=T.font(12),
                         placeholder_text=placeholder, show=show)
        e.pack(side="right")
        return e

    def _load(self, cam):
        brand = (cam or {}).get("brand", list(cctv.BRANDS)[0])
        self.brand.set(brand)
        self._brand_changed(brand, fill_defaults=cam is None)
        if cam:
            self.name.insert(0, cam.get("name", ""))
            self.ip.insert(0, cam.get("ip", ""))
            self.port.delete(0, "end")
            self.port.insert(0, str(cam.get("port", "")))
            self.user.delete(0, "end")
            self.user.insert(0, cam.get("user", ""))
            self.pw.configure(placeholder_text="saved - leave empty to keep")
            self.channel.set(str(cam.get("channel", 1)))
            self.stream.set(cam.get("stream", "Main"))
        self._show_link()

    def _brand_changed(self, brand, fill_defaults=True):
        port, _, _, user, note = cctv.BRANDS[brand]
        self.note.configure(text=note)
        full = brand == cctv.FULL_LINK
        if full:
            self.full_row.pack(fill="x", padx=16, pady=6)
        else:
            self.full_row.pack_forget()
        if fill_defaults:
            self.port.delete(0, "end")
            self.port.insert(0, str(port))
            if not self.user.get():
                self.user.insert(0, user)
        self._show_link()

    def _url(self, password=None):
        pw = self.pw.get() if password is None else password
        if not pw and self.cam is not None and self.cam.get("password"):
            pw = cctv._unprotect(self.cam["password"])
        return cctv.build_url(self.brand.get(), self.ip.get(), self.port.get() or None,
                              self.user.get().strip(), pw, int(self.channel.get()),
                              self.stream.get(), self.full.get())

    def _show_link(self):
        try:
            self.link_lbl.configure(text="Link: " + cctv.hide_password(self._url()))
        except Exception:
            self.link_lbl.configure(text="")

    # -- actions --
    def find(self):
        self.find_btn.configure(state="disabled", text="Searching (3 s)...")

        def work():
            try:
                self.state_q = ("found", cctv.discover(3.0))
            except Exception as e:
                self.state_q = ("found_err", str(e))
        threading.Thread(target=work, daemon=True).start()

    def _pick_found(self, label):
        for d in self.found:
            if label.startswith(d["ip"]):
                self.ip.delete(0, "end")
                self.ip.insert(0, d["ip"])
                if d.get("brand"):
                    self.brand.set(d["brand"])
                    self._brand_changed(d["brand"])
                if not self.name.get():
                    self.name.insert(0, d["name"][:30])
        self._show_link()

    def test(self):
        if self.brand.get() != cctv.FULL_LINK and not self.ip.get().strip():
            self.status.configure(text="Enter the camera's IP address first.", text_color=T.ORANGE)
            return
        url = self._url()
        self.test_btn.configure(state="disabled", text="Connecting...")
        self.status.configure(text="Connecting to the camera (up to 12 s)...", text_color=T.SUB)

        def work():
            frame, err = cctv.test_url(url)
            self.state_q = ("test", frame, err)
        threading.Thread(target=work, daemon=True).start()

    def save(self):
        name = self.name.get().strip() or f"Camera {self.ip.get().strip() or 1}"
        if self.brand.get() != cctv.FULL_LINK and not self.ip.get().strip():
            self.status.configure(text="Enter the camera's IP address first.", text_color=T.ORANGE)
            return
        if self.brand.get() == cctv.FULL_LINK and "://" not in self.full.get():
            self.status.configure(text="Paste the full link (rtsp://... or http://...).",
                                  text_color=T.ORANGE)
            return
        pw = self.pw.get()
        if not pw and self.cam is not None:
            pw = cctv._unprotect(self.cam.get("password", ""))
        if self.cam is not None and self.cam["name"] != name:
            cctv.delete_camera(self.cam["name"])
        cctv.save_camera({"name": name, "brand": self.brand.get(), "ip": self.ip.get().strip(),
                          "port": self.port.get().strip(), "user": self.user.get().strip(),
                          "channel": int(self.channel.get()), "stream": self.stream.get(),
                          "full": cctv.protect(self.full.get().strip()) if self.full.get().strip() else ""},
                         pw)
        self.app.toast(f"Camera '{name}' saved. The password is stored encrypted on this PC.",
                       "success")
        self.destroy()
        if self.on_save:
            self.on_save(name)

    def delete(self):
        cctv.delete_camera(self.cam["name"])
        self.app.toast(f"Camera '{self.cam['name']}' deleted.", "info")
        self.destroy()
        if self.on_save:
            self.app.pages["analyze"].refresh_cctv()

    def _tick(self):
        if not self.winfo_exists():
            return
        st, self.state_q = self.state_q, None
        if st:
            if st[0] == "found":
                self.found = st[1]
                self.find_btn.configure(state="normal", text="Find cameras on my network")
                if self.found:
                    labels = [f"{d['ip']}  {d['name'][:22]}" for d in self.found]
                    self.found_menu.configure(values=labels)
                    self.found_menu.set("Pick a camera")
                    self.found_menu.pack(side="left", padx=8)
                    self.status.configure(text=f"{len(self.found)} camera(s) found. Pick one, then "
                                               "enter the password.", text_color=T.GREEN)
                else:
                    self.status.configure(
                        text="No camera answered. Some cameras have ONVIF switched off - enter the "
                             "IP address by hand (find it in the DVR menu or your router's list).",
                        text_color=T.ORANGE)
            elif st[0] == "found_err":
                self.find_btn.configure(state="normal", text="Find cameras on my network")
                self.status.configure(text=f"Search failed: {st[1]}", text_color=T.RED)
            elif st[0] == "test":
                self.test_btn.configure(state="normal", text="Test connection")
                if st[1] is not None:
                    self.view.show(st[1])
                    h, w = st[1].shape[:2]
                    self.status.configure(text=f"Connected - {w}x{h}. Press Save camera.",
                                          text_color=T.GREEN)
                else:
                    self.status.configure(text=st[2], text_color=T.RED)
        self.after(200, self._tick)


# ========================================================= calibration ==
class CalibrationDialog(ctk.CTkToplevel):
    """Click 4 road points forming a real rectangle, type its size -> measured speeds."""

    STEPS = ["1 - near-left", "2 - near-right", "3 - far-right", "4 - far-left"]

    def __init__(self, app, frame):
        super().__init__(app)
        self.app, self.frame = app, frame
        _modal(self, app, "Camera calibration", "1180x760")
        cal = dict(app.settings.calibration or {})
        self.points = list(cal.get("points") or [])
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(18, 8))
        _label(top, "Calibrate the camera", 20, weight="bold")
        _label(top, "Click 4 corners of a real rectangle on the road, in this order: near-left, "
                    "near-right, far-right, far-left. Good choices: the corners of one lane between "
                    "two dashed lines, or a zebra crossing. Then type its real size in metres.",
               12, T.SUB, wrap=1100)

        vcard = Card(self)
        vcard.grid(row=1, column=0, sticky="nsew", padx=(20, 10), pady=(0, 20))
        self.view = ImageView(vcard)
        self.view.pack(fill="both", expand=True, padx=8, pady=8)
        self.view.bind("<Button-1>", self._click)

        side = ctk.CTkFrame(self, fg_color="transparent", width=300)
        side.grid(row=1, column=1, sticky="ns", padx=(10, 20), pady=(0, 20))
        c = Card(side, "Real size")
        c.pack(fill="x")
        self.w_e = self._num(c, "Width across the road (m)", cal.get("width_m", 3.5))
        self.l_e = self._num(c, "Length along the road (m)", cal.get("length_m", 15.0))
        _label(c, "Tip: one lane is usually 3.5 m wide. Dashed lane lines in Pakistan are often "
                  "3 m long with 4.5 m gaps (check on site).", 11, T.MUTED, wrap=250,
               padx=16, pady=(0, 14))
        self.step_lbl = _label(side, "", 13, T.ACCENT, "bold", pady=(14, 4))
        ghost_button(side, "Undo last point", self._undo, width=260).pack(pady=4)
        ghost_button(side, "Clear all points", self._clear, width=260).pack(pady=4)
        ghost_button(side, "Check: top-down view", self._birdseye, width=260).pack(pady=4)
        self.enabled = ctk.BooleanVar(value=bool(cal.get("enabled", True)))
        ctk.CTkSwitch(side, text="Use calibration", variable=self.enabled,
                      font=T.font(12)).pack(anchor="w", pady=(12, 4))
        primary_button(side, "Save", self._save, width=260).pack(pady=(14, 4))
        ghost_button(side, "Remove calibration", self._remove, width=260).pack(pady=4)
        self._render()

    def _num(self, parent, label, value):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=6)
        ctk.CTkLabel(row, text=label, font=T.font(12)).pack(side="left")
        e = ctk.CTkEntry(row, width=70, height=30, font=T.font(12))
        e.insert(0, str(value))
        e.pack(side="right")
        return e

    def _render(self):
        from ..calibration import draw
        img = draw(self.frame.copy(), {"points": self.points})
        self.view.show(img)
        n = len(self.points)
        self.step_lbl.configure(text=f"Click point {self.STEPS[n]}" if n < 4 else
                                "All 4 points set ✓")

    def _click(self, e):
        if len(self.points) >= 4:
            return
        f = self.view.to_image_fraction(e.x, e.y)
        if f:
            self.points.append([round(f[0], 4), round(f[1], 4)])
            self._render()

    def _undo(self):
        if self.points:
            self.points.pop()
            self._render()

    def _clear(self):
        self.points = []
        self._render()

    def _values(self):
        try:
            w, ln = float(self.w_e.get()), float(self.l_e.get())
            if w <= 0 or ln <= 0:
                raise ValueError
            return w, ln
        except ValueError:
            self.app.toast("Width and length must be numbers above 0.", "warning")
            return None

    def _birdseye(self):
        v = self._values()
        if not v or len(self.points) != 4:
            self.app.toast("Click all 4 points first.", "info")
            return
        from ..calibration import birds_eye
        try:
            img = birds_eye(self.frame, {"points": self.points, "width_m": v[0], "length_m": v[1]})
        except Exception as e:
            self.app.toast(f"These points don't work: {e}", "error")
            return
        win = ctk.CTkToplevel(self)
        _modal(win, self, "Top-down check", "560x640")
        _label(win, "If the calibration is right, lane lines look straight and parallel here.",
               12, T.SUB, wrap=520, padx=16, pady=(12, 6))
        iv = ImageView(win)
        iv.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        win.after(200, lambda: iv.show(img))

    def _save(self):
        v = self._values()
        if not v:
            return
        if len(self.points) != 4:
            self.app.toast("Click all 4 points first.", "warning")
            return
        from ..calibration import homography
        cal = {"points": self.points, "width_m": v[0], "length_m": v[1],
               "enabled": bool(self.enabled.get())}
        try:
            h, w = self.frame.shape[:2]
            homography(dict(cal, enabled=True), w, h)
        except Exception as e:
            self.app.toast(f"Can't use these points: {e}", "error")
            return
        self.app.set_setting("calibration", cal)
        self.app.toast("Calibration saved - speeds, headways and travel time are now measured "
                       "in real metres.", "success")
        self.app.pages["analyze"].refresh_controls()
        self.destroy()

    def _remove(self):
        self.app.set_setting("calibration", {})
        self.app.toast("Calibration removed.", "info")
        self.app.pages["analyze"].refresh_controls()
        self.destroy()


# =============================================================== HOW TO ==
HOWTO = [
    ("play", "Quick start", [
        "Open Home and pick a source: Video file, Laptop camera or CCTV camera.",
        "Click on the video to place the yellow counting line across the road.",
        "Press Start (or F5). Vehicles get a box, an ID, a speed and a colour.",
        "When it ends, Results opens with your numbers, the report and the result video.",
    ]),
    ("film", "Recording a good traffic video", [
        "Film from a rooftop, footbridge or high window, looking along the road.",
        "Landscape, steady (lean on something or use a tripod), no zoom.",
        "For a real traffic study record at least 15 minutes - ideally the peak hour.",
        "Daylight works best. At night, colours and far vehicles are less accurate.",
    ]),
    ("camera", "Laptop camera", [
        "Home > Laptop camera > Find cameras, then pick your camera from the list.",
        "Nothing found? Windows Settings > Privacy & security > Camera: turn on 'Camera access' "
        "and 'Let desktop apps access your camera'.",
        "Close Zoom, Teams, WhatsApp or the Camera app - only one app can use the camera.",
        "Some laptops have a camera switch or an F-key with a camera icon.",
    ]),
    ("cctv", "CCTV cameras (Hikvision, Dahua, CP Plus, Tapo, Reolink, EZVIZ...)", [
        "Connect this PC to the same network (Wi-Fi or router) as the camera or DVR/NVR.",
        "Home > CCTV camera > + Add CCTV camera. Pick the brand.",
        "Press 'Find cameras on my network', or type the IP address (shown in the DVR menu "
        "or your router's device list).",
        "Enter the username and password of the camera/DVR. Channel = the camera's number "
        "on a DVR (1 for a single camera).",
        "Press Test connection. When you see the picture, press Save camera.",
        "Slow or freezing? Choose Quality: Sub stream.",
        "Tapo: create a Camera Account in the Tapo app first. EZVIZ: the password is the "
        "6-letter code on the sticker. Reolink: turn on RTSP in the app.",
        "Phone as a camera: install 'IP Webcam' on Android, press Start server, and choose "
        "'Phone as camera' with the IP shown on the phone.",
        "Your camera password is stored encrypted on this PC only.",
    ]),
    ("search", "Camera calibration (measured speeds)", [
        "Home > Calibrate. Click 4 corners of a real rectangle on the road: near-left, "
        "near-right, far-right, far-left (for example one lane between two dashed lines).",
        "Type its real width and length in metres, then press Save.",
        "Use 'Top-down view' to check: lane lines should look straight and parallel.",
        "After calibrating, speeds, headways and travel time are measured in real metres.",
        "Recalibrate if the camera moves or you use a different video.",
    ]),
    ("chart", "Understanding the results", [
        "Flow: vehicles per hour. PCU/h: flow with buses/trucks counted as more than one car.",
        "V/C: how full the road is. LOS A-F: A is free flow, F is a jam.",
        "PHF (peak hour factor): close to 1 = steady traffic, lower = sharp peaks.",
        "85th percentile speed: 85% of vehicles drive at or below this speed (used to set "
        "speed limits).",
        "Headway: seconds between vehicles at the line. Occupancy: % of time the line is covered.",
        "Congestion: Free flow / Moderate / Heavy / Jammed, from vehicles on screen and their speed.",
        "Colours and speeds are good estimates, not exact measurements.",
    ]),
    ("cloud", "Cloud", [
        "Edge (default): the AI runs on this PC. Nothing leaves your computer.",
        "Cloud: frames are uploaded to a server that runs the AI. Needs a fast connection.",
        "Hybrid: AI on this PC, and small summaries are sent to the cloud server.",
        "Open the Cloud page to start the built-in server or connect an online one.",
    ]),
    ("gear", "Speed and graphics cards", [
        "Settings > Processor > Test speed picks the fastest option for your PC.",
        "NVIDIA (GeForce/RTX) and AMD (Radeon) cards work through DirectML. Intel GPUs and NPUs "
        "through OpenVINO.",
        "Still slow? Settings > Detail level 640 and Process every 2nd frame.",
        "Far-away vehicles missed? Detail level 960 or 1280.",
    ]),
]


class HowToPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        _head(self, "How to", "Everything you need, step by step")
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        body.grid_columnconfigure((0, 1), weight=1, uniform="h")
        for i, (ic, title, steps) in enumerate(HOWTO):
            c = Card(body)
            c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=8, pady=8)
            top = ctk.CTkFrame(c, fg_color="transparent")
            top.pack(fill="x", padx=16, pady=(14, 6))
            ctk.CTkLabel(top, text="", image=icon(ic, 18, T.ACCENT)).pack(side="left")
            ctk.CTkLabel(top, text=title, font=T.font(15, "bold"), anchor="w",
                         wraplength=480, justify="left").pack(side="left", padx=8)
            for n, step in enumerate(steps, 1):
                row = ctk.CTkFrame(c, fg_color="transparent")
                row.pack(fill="x", padx=16, pady=2)
                ctk.CTkLabel(row, text=f"{n}.", width=22, font=T.font(12, "medium"),
                             text_color=T.SUB, anchor="nw").pack(side="left", anchor="n")
                ctk.CTkLabel(row, text=step, font=T.font(12), anchor="w", justify="left",
                             wraplength=470).pack(side="left", fill="x")
            ctk.CTkFrame(c, height=10, fg_color="transparent").pack()
        brand = Card(body, "CCTV links by brand",
                     "The app builds these for you. Shown here for reference / other software.")
        brand.grid(row=(len(HOWTO) + 1) // 2, column=0, columnspan=2, sticky="nsew", padx=8, pady=8)
        t = DataTable(brand)
        t.auto_height = True
        t.pack(fill="x", padx=16, pady=(0, 16))
        rows = []
        for b, (port, main, sub, user, _) in cctv.BRANDS.items():
            if b == cctv.FULL_LINK:
                continue
            scheme = "http" if b == cctv.PHONE else "rtsp"
            rows.append((b, f"{scheme}://user:pass@IP:{port}{main.format(ch=1, ch2='01')}",
                         user or "-"))
        t.set(["Brand", "Main stream link", "Default user"], rows,
              widths={"Brand": 240, "Main stream link": 520, "Default user": 110})

    def on_show(self):
        pass


# ============================================================== RESULTS ==
class SimpleResultsPage(ctk.CTkFrame):
    """The plain-language results. All the detailed tables live in Extras."""

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.folder = self.summary = None
        head = _head(self, "Results")
        self.sub = ctk.CTkLabel(head, text="Run an analysis, or open a previous one.",
                                font=T.font(13), text_color=T.SUB)
        self.sub.pack(side="left", padx=14, pady=(8, 0))
        btns = ctk.CTkFrame(head, fg_color="transparent")
        btns.pack(side="right")
        self.recent = ctk.CTkOptionMenu(btns, values=["Open previous..."], width=160, height=34,
                                        command=self._pick, font=T.font(12),
                                        dynamic_resizing=False)
        self.recent.set("Open previous...")
        self.b_folder = ghost_button(btns, "Folder", lambda: self._open(""), width=72,
                                     state="disabled")
        self.b_copy = ghost_button(btns, "Copy summary", self.copy_summary, width=116,
                                   state="disabled")
        self.b_report = ghost_button(btns, "Full report", lambda: self._open("report.html"),
                                     width=100, state="disabled")
        self.b_video = primary_button(btns, "Watch result video", self.play_video, width=170,
                                      state="disabled", image=icon("play", 13, "#ffffff"),
                                      compound="left")
        for b in (self.recent, self.b_folder, self.b_copy, self.b_report, self.b_video):
            b.pack(side="right", padx=(8, 0))

        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self.empty = _label(self.body, "No results yet. Run an analysis on Home - the results "
                                       "appear here automatically.", 14, T.SUB, padx=12, pady=40)
        self.content = ctk.CTkFrame(self.body, fg_color="transparent")

        g = ctk.CTkFrame(self.content, fg_color="transparent")
        g.pack(fill="x")
        for i in range(4):
            g.grid_columnconfigure(i, weight=1, uniform="k")
        self.k = {}
        specs = [("count", "Vehicles counted", None), ("speed", "Average speed", None),
                 ("los", "Level of Service", None), ("flow", "Flow", None),
                 ("people", "Pedestrians", T.TEAL), ("animals", "Animals", T.YELLOW),
                 ("alerts", "Alerts", T.RED), ("cong", "Congestion", None)]
        for i, (key, title, color) in enumerate(specs):
            k = Kpi(g, title, color=color)
            k.grid(row=i // 4, column=i % 4, sticky="nsew", padx=8, pady=8)
            self.k[key] = k

        row = ctk.CTkFrame(self.content, fg_color="transparent")
        row.pack(fill="x", pady=4)
        row.grid_columnconfigure((0, 1), weight=1, uniform="r")
        c = Card(row, "Vehicle types")
        c.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self.types = DataTable(c)
        self.types.auto_height = True
        self.types.pack(fill="x", padx=14, pady=(0, 14))
        c = Card(row, "Vehicle colours", "Estimated from the camera picture.")
        c.grid(row=0, column=1, sticky="nsew", padx=8, pady=8)
        self.colors = DataTable(c)
        self.colors.auto_height = True
        self.colors.pack(fill="x", padx=14, pady=(0, 14))

        c = Card(self.content, "Traffic engineering", "For traffic studies and reports.")
        c.pack(fill="x", padx=8, pady=8)
        self.eng = DataTable(c)
        self.eng.auto_height = True
        self.eng.pack(fill="x", padx=14, pady=(0, 6))
        self.notes = _label(c, "", 11, T.MUTED, wrap=1100, padx=16, pady=(0, 14))

        self.cloud = Card(self.content, "Cloud")
        self.cloud.pack(fill="x", padx=8, pady=8)
        crow = ctk.CTkFrame(self.cloud, fg_color="transparent")
        crow.pack(fill="x", padx=16, pady=(0, 16))
        self.cloud_icon = ctk.CTkLabel(crow, text="", image=icon("cloud", 22, T.MUTED))
        self.cloud_icon.pack(side="left")
        self.cloud_lbl = ctk.CTkLabel(crow, text="", font=T.font(13), anchor="w", justify="left",
                                      wraplength=1000)
        self.cloud_lbl.pack(side="left", padx=10)

        c = Card(self.content, "Charts")
        c.pack(fill="x", padx=8, pady=8)
        self.chart = ImageView(c, "", bg=T.CARD)
        self.chart.configure(height=520)
        self.chart.pack(fill="x", padx=10, pady=(0, 10))
        self.empty.pack(fill="x")

    # -- data --
    def on_show(self):
        self.refresh_recent()

    def refresh_recent(self):
        from ..config import load_json
        items = [f for f in (load_json("recent_results.json", []) or []) if os.path.isdir(f)][:10]
        self._map = {os.path.basename(f)[:40]: f for f in items}
        self.recent.configure(values=list(self._map) + ["Browse..."])
        self.recent.set("Open previous...")

    def _pick(self, label):
        self.recent.set("Open previous...")
        if label == "Browse...":
            from tkinter import filedialog
            folder = filedialog.askdirectory(title="Open a results_... folder")
            if folder:
                self.load(folder)
        elif label in self._map:
            self.load(self._map[label])

    def show_banner(self, fresh=True):
        pass

    def _open(self, name):
        from .pages import open_path
        if self.folder and not open_path(os.path.join(self.folder, name) if name else self.folder):
            self.app.toast(f"{name or 'Folder'} not found.", "warning")

    def play_video(self):
        path = os.path.join(self.folder or "", "annotated_video.mp4")
        if not self.folder or not os.path.exists(path):
            self.app.toast("This result has no saved video (turn on 'Save annotated video' in "
                           "Settings).", "warning")
            return
        from .player import VideoPlayer
        VideoPlayer(self.app, path)

    def copy_summary(self):
        self.app.pages["results_detail"].summary = self.summary
        self.app.pages["results_detail"].copy_summary()

    def load(self, folder):
        try:
            with open(os.path.join(folder, "summary.json"), encoding="utf-8") as f:
                s = json.load(f)
        except Exception:
            self.app.toast("That folder has no summary.json - choose a results_... folder.", "error")
            return
        self.folder, self.summary = folder, s
        from ..config import load_json, save_json
        rec = [folder] + [x for x in (load_json("recent_results.json", []) or []) if x != folder]
        save_json("recent_results.json", rec[:15])
        self.refresh_recent()
        try:
            self.app.pages["results_detail"].load(folder)
        except Exception:
            pass
        self.empty.pack_forget()
        self.content.pack(fill="x")
        for b in (self.b_folder, self.b_copy, self.b_report, self.b_video):
            b.configure(state="normal")
        ts = s.get("traffic_study", {})
        from ..cctv import hide_password
        title = s.get("road_name") or hide_password(s.get("source", ""))
        self.sub.configure(text=f"{title}  ·  {s.get('video_duration_s', 0)} s  ·  {s.get('created', '')}")
        self.k["count"].set(str(ts.get("volume_counted", 0)),
                            f"{s.get('total_vehicles', 0)} vehicles tracked")
        self.k["speed"].set(f"{ts.get('space_mean_speed_kmh', 0)} km/h",
                            "measured (calibrated)" if ts.get("calibrated") else "estimate")
        grade = ts.get("los", "–")
        self.k["los"].set(grade, ts.get("los_meaning", ""), color=T.LOS_COLORS.get(grade, T.TEXT))
        self.k["flow"].set(f"{ts.get('flow_vph', 0):,.0f}", f"veh/h · {ts.get('pcu_per_hour', 0):,.0f} PCU/h")
        pa = s.get("people_animals") or {}
        animals = pa.get("animals") or {}
        self.k["people"].set(str(pa.get("pedestrians", 0)), "seen")
        self.k["animals"].set(str(sum(animals.values())),
                              ", ".join(f"{n} {a}" for a, n in animals.items()) or "none")
        al = s.get("alerts", {})
        self.k["alerts"].set(str(sum(al.values())),
                             f"{al.get('overspeed', 0)} speed · {al.get('wrong_way', 0)} wrong way"
                             f" · {al.get('animal', 0)} animal")
        cg = (s.get("congestion") or {}).get("most_common", "–")
        self.k["cong"].set(cg, f"worst: {(s.get('congestion') or {}).get('worst', '–')}",
                           color=T.CONGESTION_COLORS.get(cg, T.TEXT))

        rows = [(t.title(), d["total"], d.get("Forward", 0), d.get("Backward", 0),
                 f"{d.get('avg_speed_kmh', 0)} km/h") for t, d in (s.get("by_type") or {}).items()]
        self.types.set(["Type", "Total", "Forward", "Backward", "Avg speed"], rows,
                       widths={"Type": 110, "Total": 70, "Forward": 80, "Backward": 90,
                               "Avg speed": 100})
        cols = s.get("colors") or {}
        tot = sum(cols.values()) or 1
        self.colors.set(["Colour", "Vehicles", "Share"],
                        [(c.title(), n, f"{n * 100 / tot:.0f}%") for c, n in cols.items()],
                        widths={"Colour": 130})
        hw = ts.get("headway") or {}
        tt = ts.get("travel_time")
        eng = [
            ("Flow rate", f"{ts.get('flow_vph', 0):,.0f} veh/h  ({ts.get('pcu_per_hour', 0):,.0f} PCU/h)"),
            ("V/C ratio  ·  Level of Service", f"{ts.get('vc_ratio', 0)}  ·  LOS {grade}"),
            ("Peak hour factor (PHF)", f"{ts.get('phf', 0)}"),
            ("Speed: mean / 85th percentile", f"{ts.get('time_mean_speed_kmh', 0)} / "
                                              f"{ts.get('speed_85th_kmh', 0)} km/h"),
            ("Speed: 15th / 50th percentile", f"{ts.get('speed_15th_kmh', 0)} / "
                                              f"{ts.get('speed_50th_kmh', 0)} km/h"),
            ("Density", f"{ts.get('density_veh_per_km', 0)} veh/km"),
        ]
        for d in ("Forward", "Backward"):
            h = hw.get(d) or {}
            if h.get("n"):
                eng.append((f"Time headway ({d.lower()})",
                            f"mean {h['mean_s']} s · min {h['min_s']} s · median {h['median_s']} s"))
                eng.append((f"Space headway ({d.lower()})", f"{h['space_mean_m']} m"))
        eng.append(("Occupancy (counting line)", f"{ts.get('occupancy_pct', 0)} %"))
        if tt:
            eng.append((f"Travel time over {tt['section_m']} m",
                        f"mean {tt['mean_s']} s ({tt['vehicles']} vehicles) · {tt['speed_kmh']} km/h"
                        if tt["vehicles"] else "no vehicle crossed the whole calibrated area"))
        else:
            eng.append(("Travel time", "needs camera calibration (Home > Calibrate)"))
        eng.append(("Heavy vehicles  ·  two-wheelers",
                    f"{ts.get('heavy_vehicle_pct', 0)} %  ·  {ts.get('two_wheeler_pct', 0)} %"))
        self.eng.set(["Measure", "Value"], eng, widths={"Measure": 300, "Value": 620})
        self.notes.configure(text="   ".join(ts.get("notes", [])))

        p = s.get("processing") or {}
        ec = s.get("edge_cloud") or {}
        mode = p.get("mode", "Edge")
        if mode == "Cloud":
            txt = (f"Processed in the cloud: {p.get('frames', 0)} frames uploaded "
                   f"({p.get('upload_mb', 0)} MB), {p.get('ms_per_frame', 0):.0f} ms per frame, "
                   f"{p.get('lost_pct', 0)}% frames lost.")
            col = T.GREEN
        elif mode == "Hybrid" and ec.get("delivered", 0):
            txt = (f"AI ran on this PC. {ec['delivered']} summary message(s) "
                   f"({ec.get('bytes', 0):,} bytes) were sent to the cloud server.")
            col = T.GREEN
        elif mode == "Hybrid":
            txt = "Cloud not connected - no data reached the cloud. Results are saved on this PC."
            col = T.ORANGE
        else:
            txt = ("Cloud not connected - no data was processed in the cloud. Everything ran on "
                   "this PC (Edge).")
            col = T.MUTED
        self.cloud_lbl.configure(text=txt)
        self.cloud_icon.configure(image=icon("cloud", 22, col))
        img = cv2.imread(os.path.join(folder, "report.png"))
        self.chart.show(img) if img is not None else self.chart.clear()


# ================================================================ CLOUD ==
MODE_TEXT = {
    "Edge": "AI runs on this PC. Nothing leaves your computer. Fastest and private.",
    "Cloud": "Every frame is uploaded to the cloud server, which runs the AI. Needs fast internet.",
    "Hybrid": "AI runs on this PC, and small summaries (counts, speeds, alerts) are sent to the "
              "cloud server live. What real smart cities use.",
}


class CloudConnectPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.state = None
        _head(self, "Cloud", "Optional - run or share results through a server")
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 16))

        st = Card(body)
        st.pack(fill="x", padx=8, pady=8)
        row = ctk.CTkFrame(st, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=16)
        self.icon = ctk.CTkLabel(row, text="", image=icon("cloud", 34, T.MUTED))
        self.icon.pack(side="left")
        txt = ctk.CTkFrame(row, fg_color="transparent")
        txt.pack(side="left", padx=14, fill="x", expand=True)
        self.title = ctk.CTkLabel(txt, text="Cloud not connected", font=T.font(18, "bold"),
                                  anchor="w")
        self.title.pack(fill="x")
        self.detail = ctk.CTkLabel(txt, text="", font=T.font(12), text_color=T.SUB, anchor="w",
                                   justify="left", wraplength=800)
        self.detail.pack(fill="x")
        b = ctk.CTkFrame(row, fg_color="transparent")
        b.pack(side="right")
        self.connect_btn = primary_button(b, "Connect", self.connect, width=120)
        self.connect_btn.pack(side="left", padx=4)
        ghost_button(b, "Dashboard", lambda: webbrowser.open(self.app.settings.server_url() + "/"),
                     width=100).pack(side="left", padx=4)

        c = Card(body, "Where the AI runs", "Used the next time you press Start on Home.")
        c.pack(fill="x", padx=8, pady=8)
        self.mode = ctk.CTkSegmentedButton(c, values=["Edge", "Cloud", "Hybrid"],
                                           command=self._mode, font=T.font(13), height=34)
        self.mode.pack(anchor="w", padx=18)
        self.mode_txt = _label(c, "", 12, T.SUB, wrap=900, padx=18, pady=(8, 16))

        c = Card(body, "Server", "Built-in starts a real server on this PC - no account needed.")
        c.pack(fill="x", padx=8, pady=8)
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=18, pady=(0, 8))
        self.where = ctk.CTkSegmentedButton(r, values=["Built-in", "Online", "Custom"],
                                            command=self._where, font=T.font(12))
        self.where.pack(side="left")
        self.addr = ctk.CTkEntry(r, width=360, height=32, font=T.font(12),
                                 placeholder_text="https://yourname-smart-traffic-cloud.hf.space")
        self.addr.pack(side="left", padx=10)
        self.addr.bind("<FocusOut>", lambda e: self.app.set_setting("cloud_server_url",
                                                                      self.addr.get().strip()))
        self.key = ctk.CTkEntry(r, width=160, height=32, font=T.font(12), show="•",
                                placeholder_text="API key (optional)")
        self.key.pack(side="left")
        self.key.bind("<FocusOut>", lambda e: self.app.set_setting("cloud_api_key",
                                                                     self.key.get().strip()))
        _label(c, "Online: a free Hugging Face Space - see the hf_space guide on GitHub. "
                  "Custom: any computer running cloud_server.py.", 11, T.MUTED, wrap=900,
               padx=18, pady=(0, 16))
        self.after(600, self._tick)

    def on_show(self):
        s = self.app.settings
        self.mode.set(s.processing)
        self.mode_txt.configure(text=MODE_TEXT.get(s.processing, ""))
        self.where.set(s.cloud_server)
        self.addr.delete(0, "end")
        self.addr.insert(0, s.cloud_server_url)
        self.key.delete(0, "end")
        self.key.insert(0, s.cloud_api_key)
        self.addr.configure(state="disabled" if s.cloud_server == "Built-in" else "normal")
        if self.state is None:
            self._quiet_check()
        self._show()

    def _mode(self, v):
        if self.app.pages["analyze"].busy:
            self.mode.set(self.app.settings.processing)
            self.app.toast("Stop the current analysis first.", "info")
            return
        self.app.set_setting("processing", v)
        self.mode_txt.configure(text=MODE_TEXT[v])
        self.app.pages["analyze"].refresh_controls()

    def _where(self, v):
        self.app.set_setting("cloud_server", v)
        self.addr.configure(state="disabled" if v == "Built-in" else "normal")
        self.state = None
        self._quiet_check()

    def _quiet_check(self):
        s = self.app.settings

        def work():
            from ..cloud_client import health
            try:
                self.state = ("ok", health(s.server_url(), s.cloud_api_key.strip(), timeout=3))
            except Exception:
                self.state = ("off", "")
        threading.Thread(target=work, daemon=True).start()

    def connect(self):
        self.state = ("busy", "Connecting... (starting the built-in server can take ~15 s)")
        self._show()
        self.ensure_server(lambda ok, err=None: self.app.toast(
            "Cloud connected." if ok else f"Cloud not available: {err}", "success" if ok else "error"))

    def ensure_server(self, done):
        """Make sure a server answers; start the built-in one if needed. Calls done(ok[, err])."""
        s = self.app.settings

        def work():
            from .. import server_manager
            from ..cloud_client import health
            try:
                if s.cloud_server == "Built-in":
                    info = server_manager.start(s.server_port, console=s.show_server_console,
                                                key=s.cloud_api_key.strip())
                else:
                    info = health(s.server_url(), s.cloud_api_key.strip(), timeout=8)
                self.state = ("ok", info)
                self.app.post(("call", lambda: done(True)))
            except Exception as e:
                msg = str(e)
                self.state = ("err", msg)
                self.app.post(("call", lambda: done(False, msg)))
        threading.Thread(target=work, daemon=True).start()

    def _show(self):
        st = self.state
        url = self.app.settings.server_url()
        if st and st[0] == "ok":
            i = st[1]
            self.title.configure(text="Cloud connected")
            self.detail.configure(text=f"{url}  ·  AI on {i.get('device', '?')}  ·  {i.get('model', '')}")
            self.icon.configure(image=icon("cloud", 34, T.GREEN))
            self.connect_btn.configure(text="Connected", state="disabled")
        elif st and st[0] == "busy":
            self.title.configure(text="Connecting...")
            self.detail.configure(text=st[1])
            self.icon.configure(image=icon("cloud", 34, T.ORANGE))
            self.connect_btn.configure(state="disabled")
        else:
            self.title.configure(text="Cloud not connected")
            msg = st[1] if st and st[0] == "err" else ""
            self.detail.configure(text=(msg[:200] + "\n" if msg else "") +
                                  "No data is sent anywhere. Everything runs on this PC (Edge). "
                                  "Press Connect to use the cloud.")
            self.icon.configure(image=icon("cloud", 34, T.MUTED))
            self.connect_btn.configure(text="Connect", state="normal")

    def _tick(self):
        try:
            if self.winfo_ismapped():
                self._show()
        except Exception:
            pass
        self.after(800, self._tick)


# =============================================================== EXTRAS ==
_PIN_HASH = "9af15b336e6a9619928537df30b2e6a2376569fcf9d7e773eccede65606529a0"


class ExtrasPage(ctk.CTkFrame):
    """Developer area for the project work (Edge vs Cloud lab etc.), behind a PIN."""

    TABS = {"cloud_lab": "Edge vs Cloud lab", "learn": "Edge vs Cloud explained",
            "results_detail": "Detailed results"}

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.unlocked = False
        # -- lock screen --
        self.lock = ctk.CTkFrame(self, fg_color="transparent")
        self.lock.place(relx=0.5, rely=0.45, anchor="center")
        box = Card(self.lock, width=440)
        box.pack()
        ctk.CTkLabel(box, text="", image=icon("lock", 40, T.SUB)).pack(pady=(28, 8))
        ctk.CTkLabel(box, text="Extras", font=T.font(22, "bold", display=True)).pack()
        ctk.CTkLabel(box, text="This page is for developers and project work only. It has no "
                               "use for normal users and will be removed in a later update.",
                     font=T.font(12), text_color=T.SUB, wraplength=360, justify="center").pack(
            padx=30, pady=(6, 16))
        self.pin = ctk.CTkEntry(box, width=160, height=38, font=T.font(18), show="•",
                                justify="center", placeholder_text="PIN")
        self.pin.pack()
        self.pin.bind("<Return>", lambda e: self.try_unlock())
        self.msg = ctk.CTkLabel(box, text="", font=T.font(12), text_color=T.RED)
        self.msg.pack(pady=(6, 0))
        primary_button(box, "Unlock", self.try_unlock, width=160).pack(pady=(6, 28))

        # -- unlocked --
        self.area = ctk.CTkFrame(self, fg_color="transparent")
        top = ctk.CTkFrame(self.area, fg_color="transparent")
        top.pack(fill="x", padx=28, pady=(18, 0))
        ctk.CTkLabel(top, text="Extras", font=T.font(26, "bold", display=True)).pack(side="left")
        ctk.CTkLabel(top, text="Developer tools for the Edge vs Cloud project", font=T.font(13),
                     text_color=T.SUB).pack(side="left", padx=14, pady=(8, 0))
        ghost_button(top, "Lock", self.relock, width=80, image=icon("lock", 13),
                     compound="left").pack(side="right")
        self.tabs = ctk.CTkTabview(self.area, fg_color="transparent",
                                   segmented_button_selected_color="#5a5a5e",
                                   segmented_button_selected_hover_color="#636366",
                                   segmented_button_fg_color="#1c1c1e",
                                   segmented_button_unselected_color="#1c1c1e")
        self.tabs.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        for name in list(self.TABS.values()) + ["Developer"]:
            self.tabs.add(name)
        self._dev(self.tabs.tab("Developer"))

    def build_pages(self):
        """Create the lab pages inside the tabs (called by the app)."""
        from .cloud_pages import CloudPage, LearnPage
        from .pages import ResultsPage
        pages = {"cloud_lab": CloudPage(self.tabs.tab(self.TABS["cloud_lab"]), self.app),
                 "learn": LearnPage(self.tabs.tab(self.TABS["learn"]), self.app),
                 "results_detail": ResultsPage(self.tabs.tab(self.TABS["results_detail"]), self.app)}
        for p in pages.values():
            p.pack(fill="both", expand=True)
        return pages

    def _dev(self, tab):
        from ..config import app_data_dir
        c = Card(tab, "Developer", "Logs, saved files and test tools.")
        c.pack(fill="x", padx=12, pady=12)
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 16))
        from .pages import open_path
        ghost_button(row, "Open app data folder", lambda: open_path(app_data_dir()),
                     width=180).pack(side="left", padx=(0, 8))
        ghost_button(row, "Open server log", lambda: open_path(os.path.join(app_data_dir(),
                                                                           "cloud_server.log")),
                     width=150).pack(side="left", padx=8)
        ghost_button(row, "Hardware info", self._hw, width=140).pack(side="left", padx=8)
        self.hw_lbl = _label(c, "", 12, T.SUB, wrap=1000, padx=18, pady=(0, 16))

    def _hw(self):
        def work():
            from .. import accel
            txt = accel.hardware_summary() + "\nAvailable: " + ", ".join(accel.available())
            self.app.post(("call", lambda: self.hw_lbl.configure(text=txt)))
        self.hw_lbl.configure(text="Checking...")
        threading.Thread(target=work, daemon=True).start()

    def try_unlock(self):
        if hashlib.sha256(self.pin.get().encode()).hexdigest() == _PIN_HASH:
            self.unlocked = True
            self.pin.delete(0, "end")
            self.msg.configure(text="")
            self.lock.place_forget()
            self.area.pack(fill="both", expand=True)
            self.app.nav["extras"].badge.configure(image=icon("unlock", 13, T.MUTED))
        else:
            self.msg.configure(text="Wrong PIN")
            self.pin.delete(0, "end")

    def relock(self):
        self.unlocked = False
        self.area.pack_forget()
        self.lock.place(relx=0.5, rely=0.45, anchor="center")
        self.app.nav["extras"].badge.configure(image=icon("lock", 13, T.MUTED))

    def select(self, key):
        if self.unlocked and key in self.TABS:
            self.tabs.set(self.TABS[key])

    def on_show(self):
        if not self.unlocked:
            self.after(100, self.pin.focus_set)
