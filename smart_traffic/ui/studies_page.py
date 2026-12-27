"""Studies: draw lines and zones on the road, then recount and analyse in seconds from the
saved vehicle paths - no need to run the AI again."""

import json
import os
import threading
import traceback

import customtkinter as ctk
import cv2
import numpy as np

from .. import studies as S
from . import theme as T
from .icons import icon
from .widgets import Card, DataTable, ImageView, ghost_button, primary_button

TOOLS = {"Counting line": ("lines", 2, (0, 214, 255)),
         "Approach zone": ("zones", 0, (10, 132, 255)),
         "Stop line": ("stop", 2, (58, 69, 255)),
         "Crosswalk": ("crossings", 0, (88, 209, 48))}
RELABEL = ["ok", "car", "motorcycle", "rickshaw", "qingqi", "bus", "truck", "bicycle", "ignore"]


def _lbl(parent, text, size=12, color=None, wrap=0, **pk):
    w = ctk.CTkLabel(parent, text=text, font=T.font(size), text_color=color or T.TEXT,
                     anchor="w", justify="left", wraplength=wrap)
    w.pack(fill="x", **pk)
    return w


def _table(parent):
    t = DataTable(parent)
    t.auto_height = True
    t.pack(fill="x", padx=14, pady=(0, 12))
    return t


class StudiesPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.folder = None
        self.bg = None
        self.geo = {"lines": [], "zones": [], "crossings": [], "settings": {}}
        self.pending = []
        self.result = None
        self.busy = False
        self._q = None

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=28, pady=(22, 10))
        ctk.CTkLabel(head, text="Studies", font=T.font(26, "bold", display=True)).pack(side="left")
        self.sub = ctk.CTkLabel(head, text="Open a result to start.", font=T.font(13),
                                text_color=T.SUB)
        self.sub.pack(side="left", padx=14, pady=(8, 0))
        self.report_btn = primary_button(head, "Create Word report", self.make_report, width=170,
                                         state="disabled")
        self.report_btn.pack(side="right")
        self.run_btn = ghost_button(head, "Recalculate", self.recalc, width=120, state="disabled",
                                    image=icon("refresh", 14), compound="left")
        self.run_btn.pack(side="right", padx=8)
        self.open_menu = ctk.CTkOptionMenu(head, values=["Open result..."], width=170, height=34,
                                           command=self._pick, font=T.font(12),
                                           dynamic_resizing=False)
        self.open_menu.set("Open result...")
        self.open_menu.pack(side="right")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=20, pady=(0, 14))
        body.grid_columnconfigure(0, weight=5)
        body.grid_columnconfigure(1, weight=6)
        body.grid_rowconfigure(0, weight=1)

        # ---- left: road picture + drawing tools
        left = Card(body)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tb = ctk.CTkFrame(left, fg_color="transparent")
        tb.pack(fill="x", padx=12, pady=(12, 6))
        self.tool = ctk.CTkSegmentedButton(tb, values=list(TOOLS), command=self._tool_changed,
                                           font=T.font(12))
        self.tool.set("Counting line")
        self.tool.pack(side="left")
        tb2 = ctk.CTkFrame(left, fg_color="transparent")
        tb2.pack(fill="x", padx=12, pady=(0, 6))
        self.name = ctk.CTkEntry(tb2, width=130, height=30, font=T.font(12),
                                 placeholder_text="Name (e.g. North)")
        self.name.pack(side="left")
        self.finish_btn = ghost_button(tb2, "Finish zone", self.finish_shape, width=100)
        self.finish_btn.pack(side="left", padx=6)
        ghost_button(tb2, "Undo", self.undo, width=60).pack(side="left")
        ghost_button(tb2, "Clear all", self.clear, width=80).pack(side="left", padx=6)
        self.hint = _lbl(left, "", 11, T.SUB, wrap=520, padx=14)
        self.view = ImageView(left, "Open a result. Its first frame appears here so you can draw "
                                    "lines and zones on the road.")
        self.view.pack(fill="both", expand=True, padx=8, pady=8)
        self.view.bind("<Button-1>", self._click)
        self.legend = _lbl(left, "", 11, T.MUTED, wrap=520, padx=14, pady=(0, 10))

        # ---- right: results tabs
        self.tabs = ctk.CTkTabview(body, fg_color=T.CARD, corner_radius=T.R_CARD,
                                   segmented_button_selected_color="#5a5a5e",
                                   segmented_button_fg_color="#1c1c1e",
                                   segmented_button_unselected_color="#1c1c1e")
        self.tabs.grid(row=0, column=1, sticky="nsew")
        self.t = {}
        for name in ["Counts", "Turning", "Queues", "Signal", "Pedestrians", "Heatmaps",
                     "Verify", "Compare"]:
            self.tabs.add(name)
            fr = ctk.CTkScrollableFrame(self.tabs.tab(name), fg_color="transparent")
            fr.pack(fill="both", expand=True)
            self.t[name] = fr
        self._build_tabs()
        self._tool_changed("Counting line")
        self.after(300, self._tick)

    # ================================================================ tabs ==
    def _build_tabs(self):
        c = self.t["Counts"]
        _lbl(c, "Counts at each line (recounted from the saved vehicle paths).", 12, T.SUB,
             wrap=560, padx=12, pady=(6, 4))
        self.counts = _table(c)
        _lbl(c, "Headways", 14, padx=12, pady=(8, 2))
        self.hw = _table(c)
        self.conf_lbl = _lbl(c, "", 11, T.MUTED, wrap=560, padx=12)

        c = self.t["Turning"]
        _lbl(c, "Draw one Approach zone per road arm (2 or more), then Recalculate.", 12, T.SUB,
             wrap=560, padx=12, pady=(6, 4))
        self.tmc = _table(c)
        self.mv = _table(c)
        self.tmc_img = ImageView(c, "", bg=T.CARD)
        self.tmc_img.configure(height=300)
        self.tmc_img.pack(fill="x", padx=10, pady=6)

        c = self.t["Queues"]
        _lbl(c, "Draw a Stop line, then click inside the matching Approach zone to link them. "
                "Queue = vehicles slower than 5 km/h in the zone; spillback = queue reaches the "
                "far end of the zone.", 12, T.SUB, wrap=560, padx=12, pady=(6, 4))
        self.qt = _table(c)
        self.spill = _lbl(c, "", 12, T.TEXT, wrap=560, padx=12)

        c = self.t["Signal"]
        _lbl(c, "Fixed-time signal check (Webster cycle + HCM delay). Flows come from the "
                "approach zones; set the lanes and saturation flow measured on site.", 12, T.SUB,
             wrap=560, padx=12, pady=(6, 6))
        r = ctk.CTkFrame(c, fg_color="transparent")
        r.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(r, text="Lost time per phase (s)", font=T.font(12)).pack(side="left")
        self.lost = ctk.CTkEntry(r, width=60, height=28, font=T.font(12))
        self.lost.insert(0, "4")
        self.lost.pack(side="left", padx=8)
        ctk.CTkLabel(r, text="Current cycle (s, optional)", font=T.font(12)).pack(side="left", padx=(10, 0))
        self.cycle = ctk.CTkEntry(r, width=60, height=28, font=T.font(12))
        self.cycle.pack(side="left", padx=8)
        self.phase_box = ctk.CTkFrame(c, fg_color="transparent")
        self.phase_box.pack(fill="x", padx=12, pady=4)
        self.phase_rows = []
        primary_button(c, "Analyse signal", self.signal, width=150).pack(anchor="w", padx=12, pady=6)
        self.sig_lbl = _lbl(c, "", 12, T.TEXT, wrap=560, padx=12)
        self.sig = _table(c)

        c = self.t["Pedestrians"]
        _lbl(c, "Draw a Crosswalk zone. Near-pass = a vehicle faster than 10 km/h passes within "
                "about 2 m of a pedestrian in the crossing.", 12, T.SUB, wrap=560, padx=12, pady=(6, 4))
        self.ped = _table(c)
        self.ped_ev = _table(c)

        c = self.t["Heatmaps"]
        self.hm1 = ImageView(c, "", bg=T.CARD)
        self.hm1.configure(height=380)
        _lbl(c, "Where vehicles drive", 13, padx=12, pady=(6, 0))
        self.hm1.pack(fill="x", padx=10, pady=4)
        _lbl(c, "Where vehicles are slow (under 10 km/h) - congestion", 13, padx=12, pady=(6, 0))
        self.hm2 = ImageView(c, "", bg=T.CARD)
        self.hm2.configure(height=380)
        self.hm2.pack(fill="x", padx=10, pady=4)

        c = self.t["Verify"]
        _lbl(c, "Check vehicles the AI was unsure about (lowest confidence first). Fix the type, "
                "e.g. rickshaw or qingqi, or mark false detections. Results update on Recalculate.",
             12, T.SUB, wrap=560, padx=12, pady=(6, 6))
        vr = ctk.CTkFrame(c, fg_color="transparent")
        vr.pack(fill="x", padx=12)
        self.v_img = ImageView(vr, "", bg=T.PANEL)
        self.v_img.configure(width=260, height=200)
        self.v_img.pack(side="left")
        vs = ctk.CTkFrame(vr, fg_color="transparent")
        vs.pack(side="left", fill="both", expand=True, padx=12)
        self.v_info = _lbl(vs, "", 13, wrap=300)
        self.v_btns = ctk.CTkFrame(vs, fg_color="transparent")
        self.v_btns.pack(fill="x", pady=6)
        for i, lab in enumerate(RELABEL):
            txt = {"ok": "Correct", "ignore": "Not a vehicle"}.get(lab, lab.title())
            b = (primary_button if lab == "ok" else ghost_button)(
                self.v_btns, txt, lambda v=lab: self.verify(v), width=96, height=30)
            b.grid(row=i // 3, column=i % 3, padx=3, pady=3, sticky="w")
        nav = ctk.CTkFrame(vs, fg_color="transparent")
        nav.pack(fill="x")
        ghost_button(nav, "Previous", lambda: self._v_move(-1), width=90).pack(side="left")
        ghost_button(nav, "Skip", lambda: self._v_move(1), width=90).pack(side="left", padx=6)
        self.v_prog = _lbl(c, "", 11, T.MUTED, padx=12, pady=(6, 0))
        self.v_list, self.v_i = [], 0

        c = self.t["Compare"]
        _lbl(c, "Before and after: compare this result with an earlier study of the same road "
                "(for example before and after a road improvement).", 12, T.SUB, wrap=560,
             padx=12, pady=(6, 6))
        self.cmp_menu = ctk.CTkOptionMenu(c, values=["Choose the 'before' result..."], width=300,
                                          command=self._compare, font=T.font(12),
                                          dynamic_resizing=False)
        self.cmp_menu.pack(anchor="w", padx=12, pady=4)
        self.cmp = _table(c)
        self.cmp_folder = None

    # ============================================================ loading ==
    def on_show(self):
        self._refresh_menu()

    def _recent(self):
        from ..config import load_json
        return [f for f in (load_json("recent_results.json", []) or [])
                if os.path.exists(os.path.join(f, "trajectories.csv.gz"))][:12]

    def _refresh_menu(self):
        rec = self._recent()
        self._map = {os.path.basename(f)[:42]: f for f in rec}
        self.open_menu.configure(values=list(self._map) + ["Browse..."])
        others = [k for k, f in self._map.items() if f != self.folder]
        self.cmp_menu.configure(values=others or ["No other results yet"])

    def _pick(self, label):
        self.open_menu.set("Open result...")
        if label == "Browse...":
            from tkinter import filedialog
            f = filedialog.askdirectory(title="Open a results_... folder")
            if f:
                self.load(f)
        elif label in self._map:
            self.load(self._map[label])

    def load(self, folder):
        if not os.path.exists(os.path.join(folder, "trajectories.csv.gz")):
            self.sub.configure(text="This result was made with an older version - run the video "
                                    "again to use Studies.")
            return
        self.folder = folder
        self.geo = S.load_geometry(folder)
        img = cv2.imread(os.path.join(folder, "background.jpg"))
        if img is None:
            from .. import trajectories
            m = trajectories.meta(folder)
            img = np.full((m["h"], m["w"], 3), 30, np.uint8)
        self.bg = img
        if not self.geo["lines"]:
            from .. import trajectories
            m = trajectories.meta(folder)
            p = float(m.get("line_pos", 0.55))
            self.geo["lines"] = [{"name": "Main line", "p1": [0.0, p], "p2": [1.0, p]} if m.get("horizontal", True)
                                 else {"name": "Main line", "p1": [p, 0.0], "p2": [p, 1.0]}]
        self.sub.configure(text=os.path.basename(folder))
        self.run_btn.configure(state="normal")
        self.report_btn.configure(state="normal")
        self.v_list, self.v_i = [], 0
        self._refresh_menu()
        self._render()
        self.recalc()

    # ============================================================ drawing ==
    def _tool_changed(self, tool):
        self.pending = []
        kind, npts, _ = TOOLS[tool]
        self.finish_btn.configure(state="normal" if npts == 0 else "disabled")
        hints = {"Counting line": "Click 2 points across the road. Vehicles crossing it are counted "
                                  "(A to B / B to A).",
                 "Approach zone": "Click the corners of one road arm (4+ points), type its name "
                                  "(North, Airport Road...) and press Finish zone.",
                 "Stop line": "Click 2 points on the stop line, then click inside its approach zone.",
                 "Crosswalk": "Click the corners of the crossing area, then press Finish zone."}
        self.hint.configure(text=hints[tool])
        self._render()

    def _click(self, e):
        if self.bg is None:
            return
        f = self.view.to_image_fraction(e.x, e.y)
        if not f:
            return
        tool = self.tool.get()
        kind, npts, _ = TOOLS[tool]
        if tool == "Stop line" and len(self.pending) == 2:
            for z in self.geo["zones"]:
                if S.in_poly((f[0] * 1000, f[1] * 1000), [(x * 1000, y * 1000) for x, y in z["poly"]]):
                    z["stop"] = [list(p) for p in self.pending]
                    self.pending = []
                    self._save()
                    self.app.toast(f"Stop line linked to {z['name']}.", "success")
                    return self._render()
            self.app.toast("Click inside an Approach zone to link this stop line.", "info")
            return
        self.pending.append([round(f[0], 4), round(f[1], 4)])
        if tool == "Counting line" and len(self.pending) == 2:
            n = self.name.get().strip() or f"Line {len(self.geo['lines']) + 1}"
            self.geo["lines"].append({"name": n, "p1": self.pending[0], "p2": self.pending[1]})
            self.pending = []
            self._save()
        self._render()

    def finish_shape(self):
        tool = self.tool.get()
        if len(self.pending) < 3:
            self.app.toast("Click at least 3 corners first.", "info")
            return
        key = TOOLS[tool][0]
        default = ("Approach " if key == "zones" else "Crossing ") + str(len(self.geo[key]) + 1)
        self.geo[key].append({"name": self.name.get().strip() or default, "poly": self.pending})
        self.pending = []
        self.name.delete(0, "end")
        self._save()
        self._render()

    def undo(self):
        if self.pending:
            self.pending.pop()
        else:
            key = TOOLS[self.tool.get()][0]
            if key == "stop":
                for z in reversed(self.geo["zones"]):
                    if z.get("stop"):
                        z.pop("stop")
                        break
            elif self.geo[key]:
                self.geo[key].pop()
            self._save()
        self._render()

    def clear(self):
        self.geo = {"lines": [], "zones": [], "crossings": [], "settings": self.geo.get("settings", {})}
        self.pending = []
        self._save()
        self._render()

    def _save(self):
        if self.folder:
            S.save_geometry(self.folder, self.geo)

    def _render(self):
        if self.bg is None:
            return
        img = self.bg.copy()
        h, w = img.shape[:2]
        k = max(w, h) / 1280
        th = max(2, int(2.5 * k))

        def P(p):
            return int(p[0] * w), int(p[1] * h)

        def label(text, at, col):
            cv2.putText(img, text, (at[0] + 6, at[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * k + 0.2,
                        (0, 0, 0), th + 2, cv2.LINE_AA)
            cv2.putText(img, text, (at[0] + 6, at[1] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * k + 0.2,
                        col, th, cv2.LINE_AA)
        over = img.copy()
        for z in self.geo["zones"]:
            cv2.fillPoly(over, [np.int32([P(p) for p in z["poly"]])], TOOLS["Approach zone"][2])
        for z in self.geo["crossings"]:
            cv2.fillPoly(over, [np.int32([P(p) for p in z["poly"]])], TOOLS["Crosswalk"][2])
        img = cv2.addWeighted(over, 0.25, img, 0.75, 0)
        for z in self.geo["zones"]:
            pts = np.int32([P(p) for p in z["poly"]])
            cv2.polylines(img, [pts], True, TOOLS["Approach zone"][2], th, cv2.LINE_AA)
            label(z["name"], tuple(pts.min(0)), (255, 255, 255))
            if z.get("stop"):
                cv2.line(img, P(z["stop"][0]), P(z["stop"][1]), TOOLS["Stop line"][2], th + 2, cv2.LINE_AA)
        for z in self.geo["crossings"]:
            pts = np.int32([P(p) for p in z["poly"]])
            cv2.polylines(img, [pts], True, TOOLS["Crosswalk"][2], th, cv2.LINE_AA)
            label(z["name"], tuple(pts.min(0)), (255, 255, 255))
        for ln in self.geo["lines"]:
            a, b = P(ln["p1"]), P(ln["p2"])
            cv2.line(img, a, b, TOOLS["Counting line"][2], th + 1, cv2.LINE_AA)
            label(f"{ln['name']}  (A)", a, TOOLS["Counting line"][2])
            label("(B)", b, TOOLS["Counting line"][2])
        col = TOOLS[self.tool.get()][2]
        for i, p in enumerate(self.pending):
            cv2.circle(img, P(p), max(5, int(6 * k)), col, -1, cv2.LINE_AA)
            if i:
                cv2.line(img, P(self.pending[i - 1]), P(p), col, th, cv2.LINE_AA)
        self.view.show(img)
        self.legend.configure(text=f"{len(self.geo['lines'])} counting line(s) · "
                                   f"{len(self.geo['zones'])} approach zone(s) · "
                                   f"{sum(1 for z in self.geo['zones'] if z.get('stop'))} stop line(s) · "
                                   f"{len(self.geo['crossings'])} crosswalk(s)")

    # =========================================================== analysis ==
    def recalc(self, signal_inputs=None):
        if not self.folder or self.busy:
            return
        self.busy = True
        self.run_btn.configure(state="disabled", text="Working...")
        geo, folder, cmpf = json.loads(json.dumps(self.geo)), self.folder, self.cmp_folder

        def work():
            try:
                self._q = ("ok", S.run_all(folder, geo, signal_inputs, cmpf))
            except Exception as e:
                self._q = ("err", f"{e}", traceback.format_exc())
        threading.Thread(target=work, daemon=True).start()

    def _tick(self):
        q, self._q = self._q, None
        if q:
            self.busy = False
            self.run_btn.configure(state="normal", text="Recalculate")
            if q[0] == "ok":
                self.result = q[1]
                self._show(q[1])
            else:
                from ..errors import show_error
                show_error("Could not calculate the studies: " + q[1], q[2], parent=self.app)
        self.after(250, self._tick)

    def _show(self, r):
        lines = r.get("lines") or {}
        self.counts.set(["Line", "Vehicles", "PCU", "A to B", "B to A", "By type"],
                        [(n, v["total"], v["pcu"], v["by_dir"].get("A to B", 0), v["by_dir"].get("B to A", 0),
                          ", ".join(f"{c} {t}" for t, c in sorted(v["by_type"].items(), key=lambda x: -x[1])))
                         for n, v in lines.items()],
                        widths={"Line": 110, "Vehicles": 70, "PCU": 60, "A to B": 70, "B to A": 70, "By type": 260})
        self.hw.set(["Line", "Direction", "n", "Mean (s)", "Min (s)", "< 2 s", "Space (m)"],
                    [(n, d, h["n"], h["mean_s"], h["min_s"], f"{h['under_2s_pct']}%",
                      h["space_mean_m"] if h["space_mean_m"] is not None else "-")
                     for n, v in lines.items() for d, h in v["headway"].items()],
                    widths={"Line": 100, "Direction": 80})
        c = r.get("confidence") or {}
        sc = r["_scene"]
        calib = "measured in metres (calibrated)" if sc.H is not None else "estimated (camera not calibrated)"
        self.conf_lbl.configure(text=f"{c.get('n', 0)} vehicles · average confidence {c.get('avg', 0)} · "
                                     f"{c.get('low', 0)} below 0.6 · {c.get('verified', 0)} checked by hand · "
                                     f"speeds {calib}")
        tm = r.get("turning")
        if tm:
            names = list(tm["matrix"])
            self.tmc.set(["From \\ To"] + names, [[o] + [tm["matrix"][o][d] for d in names] for o in names])
            self.mv.set(["Approach", "Left", "Through", "Right", "U-turn"],
                        [(n, *(tm["movements"].get(n, {}).get(k, 0) for k in ("Left", "Through", "Right", "U-turn")))
                         for n in names])
            img = cv2.imread(os.path.join(self.folder, "tmc.png"))
            self.tmc_img.show(img) if img is not None else None
        qs = r.get("queues") or {}
        self.qt.set(["Approach", "Max queue", "Avg", "Max length", "Spillback", "Stop delay"],
                    [(n, f"{q['max_queue_veh']} veh", q["avg_queue_veh"],
                      f"{q['max_queue_m']} m" + ("" if q["measured_m"] else " est."),
                      f"{q['spillback_s']} s", f"{q['avg_stop_delay_s']} s") for n, q in qs.items()])
        ev = [f"{n}: spillback at {t} s for {d} s" for n, q in qs.items() for t, d in q["spillback_events"]]
        self.spill.configure(text="\n".join(ev[:10]) if ev else ("No spillback detected." if qs else ""))
        peds = r.get("pedestrians") or {}
        self.ped.set(["Crossing", "Pedestrians", "Avg time", "Avg speed", "15th %ile", "Near-pass"],
                     [(n, p["pedestrians"], f"{p['avg_time_s']} s",
                       f"{p['avg_speed_ms']} m/s" if p["avg_speed_ms"] else "needs calibration",
                       f"{p['p15_speed_ms']} m/s" if p["p15_speed_ms"] else "-",
                       len(p["near_pass_events"])) for n, p in peds.items()])
        self.ped_ev.set(["Crossing", "Time", "Vehicle", "Gap", "Speed"],
                        [(n, f"{e['t']} s", f"{e['type']} #{e['vehicle']}", f"{e['gap']} m",
                          f"{e['speed_kmh']:.0f} km/h") for n, p in peds.items() for e in p["near_pass_events"]])
        hm = r.get("heatmaps") or {}
        for view, key in ((self.hm1, "paths"), (self.hm2, "congestion")):
            img = cv2.imread(hm.get(key, ""))
            view.show(img) if img is not None else None
        if r.get("compare"):
            self.cmp.set(["Measure", "Before", "After", "Change", "Result"],
                         [(a, b, c_, "-" if d is None else f"{d:+}%",
                           "-" if e is None else ("Better" if e else "Worse")) for a, b, c_, d, e in r["compare"]],
                         widths={"Measure": 220})
        self._phases(r)
        if r.get("signal"):
            self._show_signal(r["signal"])
        if not self.v_list:
            self.v_list = sorted(sc.vehicles(), key=lambda tr: tr["confidence"])
            self.v_i = 0
            self._v_show()

    # ---- signal
    def _phases(self, r):
        for w in self.phase_box.winfo_children():
            w.destroy()
        self.phase_rows = []
        tm = r.get("turning")
        sc = r["_scene"]
        dur = max(1.0, max((float(t["t"][-1]) for t in sc.tracks.values()), default=1.0))
        if not tm:
            _lbl(self.phase_box, "Draw approach zones first - each approach becomes one phase.",
                 12, T.MUTED)
            return
        by_origin = {}
        for vid, vt, o, d, mv, t0 in tm["detail"]:
            by_origin[o] = by_origin.get(o, 0) + S.PCU.get(vt, 1.0)
        hdr = ctk.CTkFrame(self.phase_box, fg_color="transparent")
        hdr.pack(fill="x")
        for txt, wd in (("Phase / approach", 150), ("Flow PCU/h", 90), ("Lanes", 60), ("Sat. flow /lane", 110)):
            ctk.CTkLabel(hdr, text=txt, width=wd, font=T.font(11), text_color=T.SUB, anchor="w").pack(side="left")
        for name in tm["matrix"]:
            row = ctk.CTkFrame(self.phase_box, fg_color="transparent")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=name, width=150, anchor="w", font=T.font(12)).pack(side="left")
            ents = []
            for val, wd in ((round(by_origin.get(name, 0) * 3600 / dur), 90), (1, 60), (1800, 110)):
                e = ctk.CTkEntry(row, width=wd - 8, height=28, font=T.font(12))
                e.insert(0, str(val))
                e.pack(side="left", padx=(0, 8))
                ents.append(e)
            self.phase_rows.append((name, ents))

    def signal(self):
        try:
            phases = [{"name": n, "flow_pcu_h": float(e[0].get()), "lanes": int(float(e[1].get())),
                       "sat_per_lane": float(e[2].get())} for n, e in self.phase_rows]
            lost = float(self.lost.get())
            cyc = float(self.cycle.get()) if self.cycle.get().strip() else None
        except ValueError:
            self.app.toast("Use numbers for flows, lanes, saturation flow and times.", "warning")
            return
        if len(phases) < 2:
            self.app.toast("Need at least 2 approach zones (phases).", "info")
            return
        from ..signal_timing import analyse
        sig = analyse(phases, lost, cycle=cyc)
        if self.result is not None:
            self.result["signal"] = sig
            self.result["signal_inputs"] = {"phases": phases, "lost_per_phase": lost, "cycle": cyc}
        self._show_signal(sig)

    def _show_signal(self, sig):
        txt = (f"Y = {sig['Y']}  ·  lost time {sig['lost_time_s']} s  ·  Webster cycle "
               f"{sig['webster_cycle_s'] if sig['webster_cycle_s'] else 'not possible (over capacity)'} s  ·  "
               f"cycle used {sig['cycle_s']} s\nAverage delay {sig['avg_delay_s']} s/veh  ·  LOS {sig['los']}")
        self.sig_lbl.configure(text=txt, text_color=T.RED if sig["oversaturated"] else T.TEXT)
        self.sig.set(["Phase", "Flow", "y", "Green (s)", "Capacity", "X", "Delay (s)", "LOS"],
                     [(p["name"], p["flow_pcu_h"], p["y"], p["green_s"], p["capacity_pcu_h"], p["X"],
                       p["delay_s"], p["los"]) for p in sig["phases"]], widths={"Phase": 120})

    # ---- verification
    def _v_show(self):
        if not self.v_list:
            self.v_info.configure(text="No vehicles to check.")
            return
        self.v_i = max(0, min(self.v_i, len(self.v_list) - 1))
        tr = self.v_list[self.v_i]
        ver = S.load_verification(self.folder)
        self.v_info.configure(text=f"{tr['type'].title()} #{tr['id']}  ·  confidence {tr['confidence']}\n"
                                   f"seen {tr['t'][0]:.1f}-{tr['t'][-1]:.1f} s"
                                   + (f"\nYour check: {ver[tr['id']]}" if tr["id"] in ver else ""))
        self.v_prog.configure(text=f"{self.v_i + 1} of {len(self.v_list)}  ·  {len(ver)} checked")
        threading.Thread(target=self._v_crop, args=(tr,), daemon=True).start()

    def _v_crop(self, tr):
        from .. import trajectories
        try:
            m = trajectories.meta(self.folder)
            i = int(np.argmax((tr["x2"] - tr["x1"]) * (tr["y2"] - tr["y1"])))
            cap = cv2.VideoCapture(m["source"])
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(tr["frame"][i]))
            ok, fr = cap.read()
            cap.release()
            if not ok:
                return
            x1, y1, x2, y2 = (int(tr[k][i]) for k in ("x1", "y1", "x2", "y2"))
            pad = int(0.25 * max(x2 - x1, y2 - y1))
            crop = fr[max(0, y1 - pad):y2 + pad, max(0, x1 - pad):x2 + pad].copy()
            cv2.rectangle(crop, (min(pad, x1), min(pad, y1)),
                          (min(pad, x1) + x2 - x1, min(pad, y1) + y2 - y1), (10, 132, 255), 2)
            self.app.post(("call", lambda: self.v_img.show(crop)))
        except Exception:
            pass

    def verify(self, value):
        if not self.v_list or not self.folder:
            return
        ver = S.load_verification(self.folder)
        ver[self.v_list[self.v_i]["id"]] = value
        S.save_verification(self.folder, ver)
        self._v_move(1)

    def _v_move(self, d):
        self.v_i += d
        self._v_show()

    # ---- compare + report
    def _compare(self, label):
        f = self._map.get(label)
        if f:
            self.cmp_folder = f
            self.recalc()

    def make_report(self):
        if not self.folder or self.result is None:
            return
        from .. import eng_report
        try:
            with open(os.path.join(self.folder, "summary.json"), encoding="utf-8") as f:
                summary = json.load(f)
            st = {k: v for k, v in self.result.items() if k != "_scene"}
            path = eng_report.build(self.folder, summary, st)
        except Exception as e:
            from ..errors import show_error
            show_error(f"Could not create the report: {e}", traceback.format_exc(), parent=self.app)
            return
        from .pages import open_path
        self.app.toast("Word report created - you can edit it in Word.", "success")
        open_path(path)
