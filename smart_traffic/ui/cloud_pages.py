"""Cloud page (server, simulated internet, cloud runs, Edge vs Cloud comparison,
cost calculator) and the Edge vs Cloud explainer page."""

import json
import os
import threading
import time
import traceback
import webbrowser

import customtkinter as ctk
import cv2

from .. import cost_model
from ..config import load_json, save_json
from . import theme as T
from .widgets import Card, DataTable, ImageView, Pill, Row, ghost_button, primary_button

HF_GUIDE = "https://github.com/hamzathecarter/smart-traffic-monitor/tree/main/hf_space"

MODE_TEXT = {
    "Edge": "AI runs on this device. Only small JSON numbers would ever leave it.",
    "Cloud": "Every frame is compressed and uploaded to the cloud server. The server runs the "
             "AI and sends the vehicles back. Uses a lot of internet.",
    "Hybrid": "AI runs on this device AND small JSON summaries + alerts are sent to the cloud "
              "server live. The best of both - what real smart cities use.",
}


def _page_head(page, title, subtitle):
    head = ctk.CTkFrame(page, fg_color="transparent")
    head.pack(fill="x", padx=28, pady=(22, 12))
    ctk.CTkLabel(head, text=title, font=T.font(24, "bold"), anchor="w").pack(side="left")
    ctk.CTkLabel(head, text=subtitle, font=T.font(13), text_color=T.SUB, anchor="w").pack(
        side="left", padx=14, pady=(8, 0))
    return head


def _small(parent, text, color=None, wrap=520):
    lbl = ctk.CTkLabel(parent, text=text, font=T.font(11), text_color=color or T.MUTED,
                       anchor="w", justify="left", wraplength=wrap)
    lbl.pack(fill="x", padx=18, pady=(0, 6))
    return lbl


# ================================================================= CLOUD ====
class CloudPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        head = _page_head(self, "Cloud", "Run the AI on a server instead of this device")
        Pill(head, "NEW").pack(side="left", padx=8, pady=(8, 0))
        self.tabs = ctk.CTkTabview(self, fg_color="transparent", corner_radius=14,
                                   segmented_button_selected_color=T.AMBER_DIM,
                                   segmented_button_selected_hover_color="#4a3b0d",
                                   segmented_button_fg_color=T.PANEL,
                                   segmented_button_unselected_color=T.PANEL)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self.tabs.add("Cloud processing")
        self.tabs.add("Cost calculator")
        self.server_state = None          # last health result / error text
        self.compare_state = None
        self.compare_prog = None
        self.compare_stop = False
        self.remote_log = []
        self._build_processing(self.tabs.tab("Cloud processing"))
        self.cost = CostCalculator(self.tabs.tab("Cost calculator"), app)
        self.cost.pack(fill="both", expand=True)
        self.on_show()
        self.after(500, self._tick)
        self._last_poll = 0

    # ---------------------------------------------------------- layout --
    def _build_processing(self, tab):
        tab.grid_columnconfigure(0, weight=3, uniform="c")
        tab.grid_columnconfigure(1, weight=2, uniform="c")
        tab.grid_rowconfigure(0, weight=1)
        left = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ctk.CTkFrame(tab, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        s = self.app.settings

        # 1 - server
        c = Card(left, "1 · Cloud server", "Where the frames are sent and processed.")
        c.pack(fill="x", pady=(0, 10))
        r = Row(c, "Server")
        self.where = ctk.CTkSegmentedButton(r.right, values=["Built-in", "Online", "Custom"],
                                            command=self._where_changed, font=T.font(12))
        self.where.pack()
        self.where_hint = _small(c, "")
        r = Row(c, "Address", "e.g. https://yourname-smart-traffic-cloud.hf.space")
        self.addr = ctk.CTkEntry(r.right, width=300, height=30, font=T.font(12))
        self.addr.pack()
        self.addr.bind("<FocusOut>", lambda e: self._save_addr())
        self.addr.bind("<Return>", lambda e: (self._save_addr(), self.check()))
        r = Row(c, "API key", "Only if your server was started with a key")
        self.key = ctk.CTkEntry(r.right, width=200, height=30, font=T.font(12), show="•")
        self.key.pack()
        self.key.bind("<FocusOut>", lambda e: self.app.set_setting("cloud_api_key",
                                                                     self.key.get().strip()))
        srow = ctk.CTkFrame(c, fg_color="transparent")
        srow.pack(fill="x", padx=18, pady=(6, 4))
        self.dot = ctk.CTkLabel(srow, text="●", text_color=T.MUTED, font=T.font(16))
        self.dot.pack(side="left")
        self.state_lbl = ctk.CTkLabel(srow, text="Not checked yet", font=T.font(12),
                                      text_color=T.SUB, anchor="w")
        self.state_lbl.pack(side="left", padx=8)
        brow = ctk.CTkFrame(c, fg_color="transparent")
        brow.pack(fill="x", padx=18, pady=(4, 6))
        self.start_btn = primary_button(brow, "Start server", self.start_server, width=120,
                                        height=34)
        self.start_btn.pack(side="left")
        self.stop_btn = ghost_button(brow, "Stop", self.stop_server, width=70)
        self.stop_btn.pack(side="left", padx=8)
        ghost_button(brow, "Check connection", self.check, width=140).pack(side="left")
        ghost_button(brow, "Open server dashboard ↗", self.open_dashboard, width=180).pack(
            side="left", padx=8)
        self.console_var = ctk.BooleanVar(value=s.show_server_console)
        ctk.CTkCheckBox(c, text="Also show the server in a terminal window (Windows)",
                        variable=self.console_var, font=T.font(12),
                        command=lambda: self.app.set_setting("show_server_console",
                                                             bool(self.console_var.get()))).pack(
            anchor="w", padx=18, pady=(4, 14))

        # 2 - simulated internet
        c = Card(left, "2 · Internet between the camera and the cloud",
                 "Real cameras upload over 4G or fibre. These settings make the link "
                 "behave like one - try them during a cloud run.")
        c.pack(fill="x", pady=10)
        self._slider(c, "net_bandwidth_mbps", "Upload speed", 0, 50, 50,
                     lambda v: "Unlimited" if v < 0.5 else f"{v:.0f} Mbps",
                     "4G upload is often 2-10 Mbps; fibre 20+ Mbps.")
        self._slider(c, "net_delay_ms", "Extra delay (ping)", 0, 600, 60, lambda v: f"{v:.0f} ms",
                     "Distance to the data centre. Pakistan to Europe/US ≈ 120-250 ms.")
        self._slider(c, "net_loss_pct", "Frames lost on the way", 0, 30, 30,
                     lambda v: f"{v:.0f} %", "Weak signal, busy network, packet loss.")
        self._slider(c, "net_jpeg_quality", "Image quality", 30, 95, 13, lambda v: f"{v:.0f}",
                     "Lower = smaller uploads but harder for the AI.", cast=int)
        r = Row(c, "Upload size", "Frames are shrunk to this width before upload.")
        self.upw = ctk.CTkSegmentedButton(r.right, values=["480", "720", "960", "Full"],
                                          font=T.font(12), command=self._upw)
        self.upw.pack()
        brow = ctk.CTkFrame(c, fg_color="transparent")
        brow.pack(fill="x", padx=18, pady=(6, 14))
        ghost_button(brow, "✂  Cut the internet for 10 s", self.cut_internet, width=210).pack(
            side="left")
        ghost_button(brow, "Reset to a normal 4G link", self.reset_net, width=190).pack(
            side="left", padx=8)

        # 3 - run
        c = Card(left, "3 · Run")
        c.pack(fill="x", pady=10)
        r = Row(c, "Process on")
        self.mode = ctk.CTkSegmentedButton(r.right, values=["Edge", "Cloud", "Hybrid"],
                                           command=self._mode_changed, font=T.font(12))
        self.mode.pack()
        self.mode_hint = _small(c, "", color=T.SUB)
        brow = ctk.CTkFrame(c, fg_color="transparent")
        brow.pack(fill="x", padx=18, pady=(4, 10))
        primary_button(brow, "▶  Analyze the loaded video", self.analyze, width=220).pack(
            side="left")
        ctk.CTkLabel(brow, text="Uses the video / camera chosen on the Analyze page.",
                     font=T.font(11), text_color=T.MUTED).pack(side="left", padx=10)

        ctk.CTkFrame(c, height=1, fg_color=T.BORDER).pack(fill="x", padx=18, pady=8)
        ctk.CTkLabel(c, text="Edge vs Cloud comparison", font=T.font(14, "bold"),
                     anchor="w").pack(fill="x", padx=18)
        _small(c, "Processes the start of the loaded video twice - on this device and in the "
                  "cloud through the internet settings above - and measures the real difference.")
        r = Row(c, "Length")
        self.cmp_len_lbl = ctk.CTkLabel(r.right, text="", font=T.font(12), text_color=T.SUB,
                                        width=60)
        self.cmp_len = ctk.CTkSlider(r.right, from_=5, to=60, number_of_steps=11, width=200,
                                     command=self._cmp_len)
        self.cmp_len.pack(side="left")
        self.cmp_len_lbl.pack(side="left", padx=8)
        brow = ctk.CTkFrame(c, fg_color="transparent")
        brow.pack(fill="x", padx=18, pady=(4, 6))
        self.cmp_btn = primary_button(brow, "⇄  Compare Edge vs Cloud", self.compare, width=210)
        self.cmp_btn.pack(side="left")
        self.cmp_stop = ghost_button(brow, "Stop", self._stop_compare, width=70, state="disabled")
        self.cmp_stop.pack(side="left", padx=8)
        self.cmp_bar = ctk.CTkProgressBar(c, height=6)
        self.cmp_bar.set(0)
        self.cmp_bar.pack(fill="x", padx=18, pady=(4, 2))
        self.cmp_lbl = _small(c, "")
        self.cmp_table = DataTable(c, empty="")
        self.cmp_table.auto_height = True
        self.cmp_chart = ImageView(c, "", bg=T.CARD)
        self.cmp_chart.configure(height=260)
        self.cmp_open = ghost_button(c, "Open full comparison in Results", self._open_cmp,
                                     width=240)
        self._cmp_widgets_shown = False
        self.last_cmp = None

        # right: terminal + live link
        term = Card(right, "Server terminal", "Live log of the cloud server.")
        term.pack(fill="both", expand=True)
        self.term = ctk.CTkTextbox(term, font=T.font(11, mono=True), wrap="word",
                                   fg_color="#07090c", text_color="#9ef0b0", border_width=0)
        self.term.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.term.insert("end", "Start the server to see its log here.\n")
        self.term.configure(state="disabled")
        live = Card(right, "Live cloud link")
        live.pack(fill="x", pady=(10, 0))
        self.live = ctk.CTkLabel(live, text="No cloud run in progress.", font=T.font(12, mono=True),
                                 text_color=T.SUB, justify="left", anchor="w")
        self.live.pack(fill="x", padx=18, pady=(0, 16))

    def _slider(self, parent, attr, label, lo, hi, steps, fmt, hint=None, cast=float):
        r = Row(parent, label, hint)
        val = ctk.CTkLabel(r.right, text="", font=T.font(12), text_color=T.SUB, width=84,
                           anchor="e")

        def changed(v):
            val.configure(text=fmt(v))
            self.app.set_setting(attr, cast(round(float(v), 2)))
        w = ctk.CTkSlider(r.right, from_=lo, to=hi, number_of_steps=steps, width=200,
                          command=changed)
        w.pack(side="left")
        val.pack(side="left", padx=(8, 0))
        setattr(self, "_s_" + attr, (w, val, fmt))

    # ---------------------------------------------------------- state --
    def on_show(self):
        s = self.app.settings
        self.where.set(s.cloud_server)
        self.addr.delete(0, "end")
        self.addr.insert(0, s.cloud_server_url)
        self.key.delete(0, "end")
        self.key.insert(0, s.cloud_api_key)
        for attr in ("net_bandwidth_mbps", "net_delay_ms", "net_loss_pct", "net_jpeg_quality"):
            w, val, fmt = getattr(self, "_s_" + attr)
            w.set(getattr(s, attr))
            val.configure(text=fmt(getattr(s, attr)))
        self.upw.set("Full" if not s.net_upload_width else str(s.net_upload_width))
        self.mode.set(s.processing)
        self.mode_hint.configure(text=MODE_TEXT[s.processing])
        self.cmp_len.set(s.compare_seconds)
        self.cmp_len_lbl.configure(text=f"{s.compare_seconds:.0f} s")
        self._where_changed(s.cloud_server, save=False)
        self.cost.on_show()

    def _where_changed(self, v, save=True):
        if save:
            self.app.set_setting("cloud_server", v)
        builtin = v == "Built-in"
        self.addr.configure(state="disabled" if builtin else "normal")
        self.start_btn.configure(state="normal" if builtin else "disabled")
        self.stop_btn.configure(state="normal" if builtin else "disabled")
        self.where_hint.configure(text={
            "Built-in": "A real server program started on this PC. Frames travel over the "
                        "network to it like to a data centre - no account or setup needed.",
            "Online": "A free server on the internet (Hugging Face Spaces). Follow the 5-minute "
                      "guide in the hf_space folder on GitHub, then paste its address below.",
            "Custom": "Any computer running cloud_server.py - e.g. a friend's PC or a VPS.",
        }[v])
        if save:
            self.server_state = None
        self._show_state()
        if self.server_state is None:
            self.after(200, self._quiet_check)

    def _quiet_check(self):
        """Look for a running server without bothering the user."""
        if self.server_state is not None:
            return
        s = self.app.settings

        def work():
            from ..cloud_client import health
            try:
                self.server_state = ("ok", health(s.server_url(), s.cloud_api_key.strip(), timeout=3))
            except Exception:
                self.server_state = ("err", "Offline - press Start server" if
                                     s.cloud_server == "Built-in" else "Not reachable")
        threading.Thread(target=work, daemon=True).start()

    def _save_addr(self):
        self.app.set_setting("cloud_server_url", self.addr.get().strip())

    def _upw(self, v):
        self.app.set_setting("net_upload_width", 0 if v == "Full" else int(v))

    def _mode_changed(self, v):
        self.app.set_setting("processing", v)
        self.mode_hint.configure(text=MODE_TEXT[v])
        self.app.pages["analyze"].refresh_controls()

    def _cmp_len(self, v):
        self.cmp_len_lbl.configure(text=f"{v:.0f} s")
        self.app.set_setting("compare_seconds", float(v))

    def reset_net(self):
        for attr, v in (("net_bandwidth_mbps", 10.0), ("net_delay_ms", 80.0), ("net_loss_pct", 2.0),
                        ("net_jpeg_quality", 80), ("net_upload_width", 960)):
            self.app.set_setting(attr, v)
        self.on_show()
        self.app.toast("Internet set to a typical 4G link: 10 Mbps, +80 ms, 2% loss.", "info")

    # ---------------------------------------------------------- server --
    def start_server(self):
        s = self.app.settings
        self.start_btn.configure(state="disabled", text="Starting...")
        self.server_state = ("busy", "Starting the server and loading the AI model...")
        self._show_state()

        def work():
            from .. import server_manager
            try:
                info = server_manager.start(s.server_port, console=s.show_server_console,
                                            key=s.cloud_api_key.strip())
                self.server_state = ("ok", info)
            except Exception as e:
                self.server_state = ("err", str(e))
        threading.Thread(target=work, daemon=True).start()

    def stop_server(self):
        from .. import server_manager
        if not server_manager.owned():
            self.app.toast("The server wasn't started by this app (or is already stopped).", "info")
        server_manager.stop()
        self.server_state = ("err", "Stopped")
        self._show_state()

    def ensure_server(self, done):
        """Make sure a server answers; start the built-in one if needed. Calls done(ok)."""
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
                self.server_state = ("ok", info)
                self.app.post(("call", lambda: done(True)))
            except Exception as e:
                msg = str(e)
                self.server_state = ("err", msg)
                self.app.post(("call", lambda: done(False, msg)))
        threading.Thread(target=work, daemon=True).start()

    def check(self):
        self._save_addr()
        self.server_state = ("busy", "Checking...")
        self._show_state()
        s = self.app.settings

        def work():
            from ..cloud_client import health
            try:
                t0 = time.perf_counter()
                info = health(s.server_url(), s.cloud_api_key.strip(), timeout=8)
                info["ping_ms"] = round((time.perf_counter() - t0) * 1000)
                self.server_state = ("ok", info)
            except Exception as e:
                self.server_state = ("err", str(e))
        threading.Thread(target=work, daemon=True).start()

    def open_dashboard(self):
        webbrowser.open(self.app.settings.server_url() + "/")

    def _show_state(self):
        st = self.server_state
        if st is None:
            self.dot.configure(text_color=T.MUTED)
            self.state_lbl.configure(text=f"{self.app.settings.server_url()}  ·  not checked")
        elif st[0] == "busy":
            self.dot.configure(text_color=T.AMBER)
            self.state_lbl.configure(text=st[1])
        elif st[0] == "ok":
            i = st[1]
            ping = f"  ·  ping {i['ping_ms']} ms" if "ping_ms" in i else ""
            self.dot.configure(text_color=T.GREEN)
            self.state_lbl.configure(text=f"Online  ·  {i.get('device', '?')}  ·  "
                                          f"{i.get('model', '')}{ping}")
        else:
            self.dot.configure(text_color=T.RED)
            self.state_lbl.configure(text=st[1][:110])
        if self.app.settings.cloud_server == "Built-in":
            self.start_btn.configure(state="normal" if not (st and st[0] == "busy") else "disabled",
                                     text="Start server")

    def cut_internet(self):
        an = self.app.pages["analyze"].analyzer
        rem = getattr(an, "remote", None) if an else None
        if rem is None or not self.app.pages["analyze"].busy:
            self.app.toast("Start a Cloud run first - then cut the internet to see what happens.",
                           "info")
            return
        rem.cut_internet(10)
        self.app.toast("Internet cut for 10 seconds - the cloud can't see the road now.", "warning")

    # ---------------------------------------------------------- runs --
    def analyze(self):
        page = self.app.pages["analyze"]
        if page.source is None:
            self.app.toast("Choose a video or camera on the Analyze page first.", "warning")
            self.app.show_page("analyze")
            return
        self.app.show_page("analyze")
        page.start()

    def compare(self):
        page = self.app.pages["analyze"]
        src = page.source
        if src is None or "://" in str(src) or str(src).isdigit():
            self.app.toast("Load a video file on the Analyze page first.", "warning")
            return
        if page.busy or (self.compare_state == "running"):
            self.app.toast("Wait for the current analysis to finish.", "warning")
            return
        self.cmp_btn.configure(state="disabled", text="Starting server...")
        self.compare_state = "running"
        self.compare_stop = False

        def go(ok, err=None):
            if not ok:
                self.compare_state = None
                self.cmp_btn.configure(state="normal", text="⇄  Compare Edge vs Cloud")
                from ..errors import show_error
                show_error(f"Cloud server not available: {err}", "", parent=self.app)
                return
            self.cmp_btn.configure(text="Comparing...")
            self.cmp_stop.configure(state="normal")
            settings = type(self.app.settings).from_json(self.app.settings.to_json())
            threading.Thread(target=self._compare_work, args=(src, settings), daemon=True).start()
        self.ensure_server(go)

    def _compare_work(self, src, settings):
        from ..cloud_compare import run_compare
        try:
            r = run_compare(src, settings, settings.compare_seconds,
                            warn=lambda m: self.app.post(("toast", m, "warning")),
                            progress=lambda m, n, t, st: setattr(self, "compare_prog", (m, n, t, st)),
                            stop=lambda: self.compare_stop)
            save_json("last_compare.json", r)
            self.compare_state = ("done", r)
        except Exception as e:
            self.compare_state = ("err", str(e), traceback.format_exc())

    def _stop_compare(self):
        self.compare_stop = True
        self.cmp_lbl.configure(text="Stopping...")

    def show_comparison(self, r):
        from ..cloud_compare import table_rows
        if not self._cmp_widgets_shown:
            self.cmp_table.pack(fill="x", padx=18, pady=(8, 6))
            self.cmp_chart.pack(fill="x", padx=18, pady=6)
            self.cmp_open.pack(anchor="w", padx=18, pady=(4, 16))
            self._cmp_widgets_shown = True
        self.cmp_table.set(["Measured", "Edge", "Cloud"], table_rows(r),
                           widths={"Measured": 230, "Edge": 200, "Cloud": 230})
        img = cv2.imread(r.get("chart", ""))
        if img is not None:
            self.cmp_chart.show(img)
        self.last_cmp = r
        self.app.pages["learn"].refresh_measured()

    def _open_cmp(self):
        if self.last_cmp and self.last_cmp.get("folder"):
            rp = self.app.pages["results_detail"]
            rp.load(self.last_cmp["folder"])
            self.app.show_page("results_detail")
            self.after(150, lambda: rp.tabs.set("Edge vs Cloud"))

    # ---------------------------------------------------------- loop --
    def _tick(self):
        try:
            self._tick_inner()
        except Exception:
            traceback.print_exc()
        self.after(500, self._tick)

    def _tick_inner(self):
        self._show_state()
        # compare progress
        cs = self.compare_state
        if self.compare_prog and cs == "running":
            m, n, t, st = self.compare_prog
            self.cmp_bar.set(((0 if m == "Edge" else 1) + n / max(t, 1)) / 2)
            extra = ""
            if st.get("net"):
                extra = f"  ·  {st['net']['last_roundtrip_ms']:.0f} ms per frame"
            self.cmp_lbl.configure(text=f"{m} run  ·  frame {n}/{t}{extra}")
        if isinstance(cs, tuple):
            self.compare_state = None
            self.compare_prog = None
            self.cmp_btn.configure(state="normal", text="⇄  Compare Edge vs Cloud")
            self.cmp_stop.configure(state="disabled")
            if cs[0] == "done":
                self.cmp_bar.set(1)
                self.cmp_lbl.configure(text=f"Done - saved in {cs[1]['folder']}")
                self.show_comparison(cs[1])
                self.app.toast("Edge vs Cloud comparison finished.", "success")
            else:
                self.cmp_bar.set(0)
                self.cmp_lbl.configure(text="Comparison stopped.")
                if "stopped" not in cs[1].lower():
                    from ..errors import show_error
                    show_error(cs[1], cs[2], parent=self.app)
        # terminal
        if not self.winfo_ismapped():
            return
        lines = []
        s = self.app.settings
        if s.cloud_server == "Built-in":
            from .. import server_manager
            lines = server_manager.read_log(150)
        elif time.time() - self._last_poll > 2 and self.server_state and self.server_state[0] == "ok":
            self._last_poll = time.time()

            def poll():
                from ..cloud_client import http
                try:
                    code, body = http("GET", s.server_url() + "/api/stats", timeout=5)
                    self.remote_log = [x + "\n" for x in json.loads(body.decode()).get("log", [])]
                except Exception:
                    pass
            threading.Thread(target=poll, daemon=True).start()
        if not lines:
            lines = self.remote_log
        text = "".join(lines) or "Start the server to see its log here.\n"
        if text != getattr(self, "_term_text", None):
            self._term_text = text
            self.term.configure(state="normal")
            self.term.delete("1.0", "end")
            self.term.insert("end", text)
            self.term.see("end")
            self.term.configure(state="disabled")
        # live link
        page = self.app.pages["analyze"]
        an = page.analyzer
        if page.busy and an is not None and getattr(an, "remote", None) is not None:
            n = an.remote.stats()
            self.live.configure(text=(
                f"Round trip  {n['last_roundtrip_ms']:>6.0f} ms   (avg {n['avg_roundtrip_ms']:.0f})\n"
                f"Network     {n['avg_network_ms']:>6.0f} ms   AI on server {n['avg_server_ms']:.0f} ms\n"
                f"Uploaded    {n['upload_mb']:>6.1f} MB   ({n['avg_frame_kb']:.0f} KB per frame)\n"
                f"Lost frames {n['frames_lost']:>6d}      ({n['lost_pct']:.1f} %)"
                + ("\nINTERNET CUT" if n["outage"] else "")),
                text_color=T.RED if n["outage"] else T.TEXT)
        elif page.busy and an is not None and an.mode == "Hybrid":
            c = an.cloud
            self.live.configure(text=f"Hybrid: {c.sent} JSON messages, {c.bytes:,} bytes\n"
                                     f"delivered to the cloud: {c.delivered}", text_color=T.TEXT)
        else:
            self.live.configure(text="No cloud run in progress.", text_color=T.SUB)


# ======================================================= COST CALCULATOR ====
FIELDS = [
    # attr, label, hint, fmt
    ("Network", None, None, None),
    ("cameras", "Cameras", "How many junction cameras", "int"),
    ("hours_per_day", "Hours per day", "24 = always on", "float"),
    ("fps_to_cloud", "Frames per second uploaded", "Cloud mode: per camera", "float"),
    ("frame_kb", "Size of one frame (KB)", "Measured by a comparison run", "float"),
    ("json_bytes_per_s", "JSON per camera (bytes/s)", "Edge / hybrid summaries", "float"),
    ("Cloud prices (USD)", None, None, None),
    ("gpu_hour", "GPU server per hour", "AWS g4dn.xlarge (NVIDIA T4) on-demand", "float"),
    ("frames_per_gpu_s", "Frames one GPU handles per second", "Estimate for YOLOv8n + video decode", "float"),
    ("upload_gb", "Upload into the cloud, per GB", "AWS charges nothing for data in", "float"),
    ("egress_gb", "Data out of the cloud, per GB", "Dashboards / downloads", "float"),
    ("storage_gb", "Storage per GB per month", "If you keep video", "float"),
    ("keep_video_days", "Keep uploaded video (days)", "0 = don't store", "int"),
    ("small_server_month", "Small server for JSON (per month)", "Hybrid: sync, alerts, dashboard", "float"),
    ("Camera site (USD)", None, None, None),
    ("link_cloud_month", "Internet line for video, per camera/month", "Needs ~5 Mbps upload", "float"),
    ("link_edge_month", "Internet for JSON only, per camera/month", "A small 4G data SIM", "float"),
    ("edge_device", "Edge AI device price", "Jetson Orin Nano Super kit", "float"),
    ("edge_watts", "Edge device power (W)", "Average while running", "float"),
    ("kwh_price", "Electricity per kWh", "≈ PKR 60", "float"),
    ("lifetime_years", "Device lifetime (years)", "Hardware cost spread over this", "float"),
    ("usd_to_pkr", "USD → PKR rate", "SBP interbank, Dec 2026", "float"),
]


class CostCalculator(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.inputs = cost_model.CostInputs(**{k: v for k, v in
                                               (load_json("cost_inputs.json", {}) or {}).items()
                                               if k in cost_model.CostInputs.__dataclass_fields__})
        self.grid_columnconfigure(0, weight=2, uniform="x")
        self.grid_columnconfigure(1, weight=3, uniform="x")
        self.grid_rowconfigure(0, weight=1)
        left = ctk.CTkScrollableFrame(self, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right = ctk.CTkScrollableFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")

        c = Card(left, "Your numbers")
        c.pack(fill="x")
        _small(c, "Change anything - results update instantly. Prices are public list prices "
                  "(Dec 2026) and rough local estimates, so treat totals as estimates.", wrap=420)
        r = Row(c, "Cloud provider")
        self.provider = ctk.CTkOptionMenu(r.right, values=list(cost_model.PROVIDERS),
                                          command=self._provider, width=230, font=T.font(12))
        self.provider.pack()
        self.entries = {}
        card = c
        for attr, label, hint, fmt in FIELDS:
            if label is None:
                ctk.CTkLabel(card, text=attr.upper(), font=T.font(10, "bold"), text_color=T.AMBER,
                             anchor="w").pack(fill="x", padx=18, pady=(12, 0))
                continue
            r = Row(card, label, hint)
            e = ctk.CTkEntry(r.right, width=90, height=28, font=T.font(12), justify="right")
            e.pack()
            e.bind("<FocusOut>", lambda ev: self.recalc())
            e.bind("<Return>", lambda ev: self.recalc())
            self.entries[attr] = (e, fmt)
        brow = ctk.CTkFrame(card, fg_color="transparent")
        brow.pack(fill="x", padx=18, pady=(10, 16))
        ghost_button(brow, "Use my measured frame size", self.use_measured, width=200).pack(
            side="left")
        ghost_button(brow, "Reset prices", self.reset, width=110).pack(side="left", padx=8)

        top = Card(right)
        top.pack(fill="x")
        row = ctk.CTkFrame(top, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(14, 4))
        ctk.CTkLabel(row, text="Monthly cost", font=T.font(16, "bold")).pack(side="left")
        self.cur = ctk.CTkSegmentedButton(row, values=["USD", "PKR"], command=lambda v: self.recalc(),
                                          font=T.font(12))
        self.cur.set("USD")
        self.cur.pack(side="right")
        self.headline = ctk.CTkLabel(top, text="", font=T.font(13), text_color=T.SUB, anchor="w",
                                     justify="left", wraplength=640)
        self.headline.pack(fill="x", padx=18, pady=(0, 8))
        self.bars = ctk.CTkFrame(top, fg_color="transparent")
        self.bars.pack(fill="x", padx=18, pady=(0, 16))
        self.bar_rows = {}
        for k, color in (("Edge", T.AMBER), ("Cloud", T.BLUE), ("Hybrid", T.GREEN)):
            r = ctk.CTkFrame(self.bars, fg_color="transparent")
            r.pack(fill="x", pady=4)
            ctk.CTkLabel(r, text=k, width=70, anchor="w", font=T.font(13, "bold")).pack(side="left")
            b = ctk.CTkProgressBar(r, height=16, progress_color=color, corner_radius=6)
            b.pack(side="left", fill="x", expand=True, padx=8)
            v = ctk.CTkLabel(r, text="", width=150, anchor="e", font=T.font(13, mono=True))
            v.pack(side="left")
            self.bar_rows[k] = (b, v)
        t = Card(right, "Breakdown")
        t.pack(fill="both", expand=True, pady=(10, 0))
        self.table = DataTable(t)
        self.table.auto_height = True
        self.table.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.note = _small(t, "Cloud = every camera uploads video and GPU servers run the AI.  "
                              "Edge = an AI device at every camera, only JSON leaves it.  "
                              "Hybrid = edge + a small cloud server for the city dashboard and "
                              "police alerts.", wrap=640)

    def on_show(self):
        self.provider.set(self.inputs.provider if self.inputs.provider in cost_model.PROVIDERS
                          else "Custom")
        for attr, (e, fmt) in self.entries.items():
            e.delete(0, "end")
            v = getattr(self.inputs, attr)
            e.insert(0, f"{v:g}" if isinstance(v, float) else str(v))
        self.recalc(read=False)

    def _provider(self, name):
        self.inputs.provider = name
        for k, v in cost_model.PROVIDERS.get(name, {}).items():
            setattr(self.inputs, k, v)
        self.on_show()

    def use_measured(self):
        last = load_json("last_compare.json")
        if not last:
            self.app.toast("Run an Edge vs Cloud comparison first (Cloud processing tab).", "info")
            return
        self.inputs.frame_kb = float(last["cloud"].get("frame_kb") or self.inputs.frame_kb)
        dur = max(last.get("seconds", 1), 1)
        self.inputs.json_bytes_per_s = round(last["edge"]["data_mb"] * 1e6 / dur, 1) or 30
        self.on_show()
        self.app.toast(f"Using your measured frame size: {self.inputs.frame_kb:.0f} KB.", "success")

    def reset(self):
        rate = self.inputs.usd_to_pkr
        self.inputs = cost_model.defaults()
        self.inputs.usd_to_pkr = rate
        self.on_show()

    def recalc(self, read=True):
        if read:
            for attr, (e, fmt) in self.entries.items():
                try:
                    v = float(e.get().replace(",", ""))
                    setattr(self.inputs, attr, int(v) if fmt == "int" else v)
                except ValueError:
                    pass
            save_json("cost_inputs.json", self.inputs.__dict__)
        res = cost_model.compute(self.inputs)
        pkr = self.cur.get() == "PKR"
        k = self.inputs.usd_to_pkr if pkr else 1.0

        def money(v):
            if abs(v) < 0.005:
                return "–"
            return f"Rs {v * k:,.0f}" if pkr else f"${v:,.0f}" if v >= 100 else f"${v:,.2f}"
        rows = res["rows"]
        top = max(r["total"] for r in rows.values()) or 1
        for name, (bar, lbl) in self.bar_rows.items():
            bar.set(rows[name]["total"] / top)
            lbl.configure(text=money(rows[name]["total"]) + " /mo")
        c, e = rows["Cloud"], rows["Edge"]
        pay = res["payback_months"]
        self.headline.configure(text=(
            f"For {self.inputs.cameras} cameras, cloud processing costs about "
            f"{c['total'] / max(e['total'], 1e-9):.1f}× more per month than edge. "
            + (f"The edge devices pay for themselves in about {pay:.0f} months. " if pay else "")
            + f"Cheapest over 3 years: {res['cheapest']}."))
        labels = [("One-time hardware", "upfront"), ("Hardware (spread monthly)", "hardware"),
                  ("Cloud GPU servers", "compute"), ("Internet at the cameras", "data"),
                  ("Electricity", "power"), ("Storage & data out", "storage"),
                  ("Small cloud server", "cloud_server"), ("Total per month", "total"),
                  ("Per camera per month", "per_camera"), ("Total over 3 years", "three_years")]
        data = [(lbl, money(rows["Edge"][key]), money(rows["Cloud"][key]),
                 money(rows["Hybrid"][key])) for lbl, key in labels]
        data.insert(2, ("Data sent per month", f"{e['data_gb']:,.1f} GB", f"{c['data_gb']:,.0f} GB",
                        f"{rows['Hybrid']['data_gb']:,.1f} GB"))
        data.insert(4, ("GPU servers needed", "0", str(int(c.get("gpu_servers", 0))), "0"))
        self.table.set(["", "Edge", "Cloud", "Hybrid"], data,
                       widths={"": 210, "Edge": 130, "Cloud": 130, "Hybrid": 130})


# ======================================================== EDGE VS CLOUD ====
COMPARE_ROWS = [
    ("Where the AI runs", "On or next to the camera", "In a data centre far away", "On the camera"),
    ("What travels over the internet", "Tiny JSON numbers (bytes)", "Every video frame (MB)",
     "JSON numbers + alerts"),
    ("Speed / delay", "Instant - no upload wait", "Upload + distance + queue", "Instant on site"),
    ("Internet needed", "Very little, can be offline", "Fast and always on", "Little"),
    ("Works if the internet drops", "Yes, keeps counting", "No - blind spots", "Yes, syncs later"),
    ("Monthly running cost", "Low", "High (GPUs + bandwidth)", "Low"),
    ("Up-front cost", "A device at every camera", "None at the camera", "A device at every camera"),
    ("Privacy", "Video never leaves the site", "Faces and plates are uploaded", "Video stays on site"),
    ("Security risk", "Small, spread out", "One big target", "Small"),
    ("AI model size", "Small/fast models", "Can run huge, accurate models", "Small on site"),
    ("Updating the AI", "Push to every device", "Update one server", "Mostly one server"),
    ("City-wide view", "Hard on its own", "Easy - all data in one place", "Easy - cloud combines JSON"),
    ("Best for", "Real-time counting, alerts", "Research, re-analysis, few cameras",
     "Smart cities: police alerts, dashboards"),
]

IN_APP = [
    ("Edge", "Analyze page, Process on: Edge. YOLOv8 runs on your PC. The app writes small JSON "
             "summaries to edge_payloads.jsonl. That's exactly what a camera would send."),
    ("Cloud", "Cloud page → Built-in or Online server. Every frame is compressed to JPEG and "
              "uploaded; the server runs YOLOv8 + tracking and returns the vehicles. You can "
              "change upload speed, delay and loss, or cut the internet mid-run."),
    ("Hybrid", "AI on your PC, and the JSON summaries + alerts are sent live to the cloud server. "
               "Open the server dashboard to watch them arrive."),
]


class LearnPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        _page_head(self, "Edge vs Cloud", "What's the real difference?")
        wrap = ctk.CTkScrollableFrame(self, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        cols = ctk.CTkFrame(wrap, fg_color="transparent")
        cols.pack(fill="x", padx=12, pady=8)
        cols.grid_columnconfigure((0, 1, 2), weight=1, uniform="m")
        for i, (name, color, line, body) in enumerate([
            ("EDGE", T.AMBER, "The camera thinks for itself",
             "A small AI computer next to the camera watches the road and sends only numbers: "
             "“12 cars, 3 bikes, avg 42 km/h”. Fast, cheap, private, works offline."),
            ("CLOUD", T.BLUE, "The camera only films",
             "Every frame is uploaded to a big server far away, which does the AI. Easy to "
             "manage and can use huge models, but needs fast internet and costs a lot."),
            ("HYBRID", T.GREEN, "Think locally, share globally",
             "AI at the camera, plus the cloud collects the JSON from every junction for a "
             "live city map, police alerts and long-term planning data. Our recommendation."),
        ]):
            c = ctk.CTkFrame(cols, fg_color=T.CARD, corner_radius=14)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == 2 else 6))
            ctk.CTkLabel(c, text=name, font=T.font(12, "bold"), text_color=color, anchor="w").pack(
                fill="x", padx=16, pady=(14, 0))
            ctk.CTkLabel(c, text=line, font=T.font(15, "bold"), anchor="w", justify="left",
                         wraplength=370).pack(fill="x", padx=16, pady=(2, 4))
            ctk.CTkLabel(c, text=body, font=T.font(12), text_color=T.SUB, anchor="w",
                         justify="left", wraplength=370).pack(fill="x", padx=16, pady=(0, 16))

        flow = Card(wrap, "How the data travels")
        flow.pack(fill="x", padx=12, pady=8)
        for label, steps, color in [
            ("Edge", "Camera  →  AI device on the pole  →  JSON (≈300 bytes)  →  Cloud dashboard", T.AMBER),
            ("Cloud", "Camera  →  JPEG frames (≈60-200 KB each, 10 per second)  →  Internet  →  "
                      "GPU server  →  results back", T.BLUE),
            ("Hybrid", "Camera  →  AI device  →  JSON + alerts  →  Cloud: city map · police · "
                       "Rescue 1122 · planners", T.GREEN)]:
            r = ctk.CTkFrame(flow, fg_color="transparent")
            r.pack(fill="x", padx=18, pady=3)
            ctk.CTkLabel(r, text=label, width=70, anchor="w", font=T.font(12, "bold"),
                         text_color=color).pack(side="left")
            ctk.CTkLabel(r, text=steps, anchor="w", font=T.font(12, mono=True),
                         text_color=T.SUB).pack(side="left")
        ctk.CTkFrame(flow, height=10, fg_color="transparent").pack()

        tc = Card(wrap, "Side by side")
        tc.pack(fill="x", padx=12, pady=8)
        tbl = DataTable(tc)
        tbl.auto_height = True
        tbl.pack(fill="x", padx=12, pady=(0, 12))
        tbl.set(["", "Edge", "Cloud", "Hybrid"], COMPARE_ROWS,
                widths={"": 200, "Edge": 230, "Cloud": 230, "Hybrid": 230})

        m = Card(wrap, "Your measurements", "Real numbers from your last Edge vs Cloud comparison "
                                            "on this computer.")
        m.pack(fill="x", padx=12, pady=8)
        self.measured = DataTable(m)
        self.measured.auto_height = True
        self.measured_empty = ctk.CTkFrame(m, fg_color="transparent")
        ctk.CTkLabel(self.measured_empty, text="No comparison yet.", font=T.font(12),
                     text_color=T.SUB).pack(side="left")
        ghost_button(self.measured_empty, "Run one on the Cloud page",
                     lambda: app.show_page("cloud_lab"), width=200).pack(side="left", padx=10)
        self.measured_empty.pack(anchor="w", padx=18, pady=(0, 16))

        ia = Card(wrap, "Try each one in this app")
        ia.pack(fill="x", padx=12, pady=8)
        for name, text in IN_APP:
            r = ctk.CTkFrame(ia, fg_color="transparent")
            r.pack(fill="x", padx=18, pady=4)
            Pill(r, name.upper()).pack(side="left", anchor="n")
            ctk.CTkLabel(r, text=text, font=T.font(12), text_color=T.SUB, anchor="w",
                         justify="left", wraplength=820).pack(side="left", padx=12, fill="x")
        ctk.CTkFrame(ia, height=10, fg_color="transparent").pack()

        w = Card(wrap, "Which one should a city choose?")
        w.pack(fill="x", padx=12, pady=(8, 20))
        for line in [
            "Many cameras and weak or costly internet (most of Pakistan): Edge or Hybrid.",
            "Few cameras, very good fibre, need the biggest AI models: Cloud can make sense.",
            "Police alerts, a live city map and planning data: Hybrid. Detect at the camera, "
            "combine in the cloud.",
            "Privacy laws or sensitive areas: Edge. Video never leaves the junction.",
        ]:
            ctk.CTkLabel(w, text="•  " + line, font=T.font(13), anchor="w", justify="left",
                         wraplength=880).pack(fill="x", padx=18, pady=3)
        ctk.CTkFrame(w, height=10, fg_color="transparent").pack()
        self.refresh_measured()

    def refresh_measured(self):
        from ..cloud_compare import table_rows
        last = load_json("last_compare.json")
        if not last:
            return
        try:
            rows = table_rows(last)
        except Exception:
            return
        self.measured_empty.pack_forget()
        self.measured.pack(fill="x", padx=12, pady=(0, 12))
        self.measured.set(["Measured", "Edge", "Cloud"], rows,
                          widths={"Measured": 260, "Edge": 260, "Cloud": 300})

    def on_show(self):
        pass
