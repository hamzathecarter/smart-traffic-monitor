"""Smart Traffic Monitor - desktop app.

    python app.py                 open the app
    python app.py video.mp4       open with a video loaded (also: drag a video onto the .exe)
"""

import os
import sys
import threading
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# extra libraries delivered by updates (e.g. Intel OpenVINO)
for _extra in (os.path.join(HERE, "vendor"), os.path.join(HERE, "packaging", "vendor")):
    if os.path.isdir(_extra):
        sys.path.insert(1, _extra)
        break
os.environ.setdefault("OPENVINO_TELEMETRY_DISABLE", "1")
sys.modules.setdefault("openvino_telemetry", None)       # OpenVINO sends no usage statistics
os.environ.setdefault("YOLO_AUTOINSTALL", "False")      # never pip-install anything at runtime
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;8000000")


def main():
    import multiprocessing
    multiprocessing.freeze_support()          # needed for the Windows .exe
    if sys.stdout is None:                    # windowed .exe has no console
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")

    if os.name == "nt":                       # own taskbar icon instead of Python's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "hamzathecarter.SmartTrafficMonitor")
            ctypes.windll.shcore.SetProcessDpiAwareness(1)   # sharp text on HD screens
        except Exception:
            pass

    import customtkinter as ctk
    from PIL import Image, ImageTk

    from smart_traffic import APP_NAME, __version__
    from smart_traffic.config import Settings, load_json, resource_path, save_json
    from smart_traffic.ui import theme as T
    from smart_traffic.ui.pages import (AboutPage, AnalyzePage, FeedbackPage,
                                        SettingsPage, UpdateWindow, open_path)
    from smart_traffic.ui.v1_pages import (CloudConnectPage, ExtrasPage, HowToPage,
                                           SimpleResultsPage)
    from smart_traffic.ui.widgets import NavItem, SysMonitor, Toaster
    from smart_traffic.errors import show_error

    T.load_fonts()
    T.apply()

    class App(ctk.CTk):
        def __init__(self, video=None):
            super().__init__()
            T.apply()                              # again, now that the fonts can be found
            self.title(APP_NAME)
            self.geometry("1440x880")
            self.minsize(1180, 740)
            self._set_icon()
            self.settings = Settings.from_json(load_json("settings.json"))
            self.recent = [tuple(x) for x in (load_json("recent.json", []) or [])][:8]
            self._queue = []
            self._save_job = None
            self.bench = None

            self.grid_columnconfigure(1, weight=1)
            self.grid_rowconfigure(0, weight=1)
            self._build_rail()
            self.content = ctk.CTkFrame(self, fg_color="transparent")
            self.content.grid(row=0, column=1, sticky="nsew")
            self.content.grid_rowconfigure(0, weight=1)
            self.content.grid_columnconfigure(0, weight=1)
            self._build_status()

            self.pages = {}
            self.pages["cloud"] = CloudConnectPage(self.content, self)
            self.pages["analyze"] = AnalyzePage(self.content, self)
            self.pages["howto"] = HowToPage(self.content, self)
            self.pages["results"] = SimpleResultsPage(self.content, self)
            self.pages["settings"] = SettingsPage(self.content, self)
            self.pages["feedback"] = FeedbackPage(self.content, self)
            self.pages["about"] = AboutPage(self.content, self)
            self.pages["extras"] = ExtrasPage(self.content, self)
            for p in list(self.pages.values()):
                p.grid(row=0, column=0, sticky="nsew")
            self.pages.update(self.pages["extras"].build_pages())   # lab pages inside Extras
            self.toaster = Toaster(self)
            self.show_page("analyze")
            self._bind_keys()
            self.after(150, lambda: T.dark_title_bar(self))
            self.protocol("WM_DELETE_WINDOW", self._on_close)
            self.after(33, self._tick)
            self.after(1500, self._flush_feedback)
            self.update_win = None
            if self.settings.auto_update_check:
                self.after(4000, lambda: self.check_updates(manual=False))
            if video:
                self.after(300, lambda: self.pages["analyze"].load_path(video))

        def report_callback_exception(self, exc, val, tb):
            """Any unexpected error inside the window: explain it, keep the app open."""
            import traceback as _tb
            details = "".join(_tb.format_exception(exc, val, tb))
            print(details, file=sys.stderr)
            try:
                show_error(str(val) or exc.__name__, details, parent=self)
            except Exception:
                pass

        # -- layout --
        def _set_icon(self):
            try:
                if os.name == "nt":
                    ico = resource_path(os.path.join("assets", "icon.ico"))
                    if os.path.exists(ico):
                        self.iconbitmap(ico)
                png = resource_path(os.path.join("assets", "icon.png"))
                if os.path.exists(png):
                    self._icon_img = ImageTk.PhotoImage(Image.open(png).resize((64, 64)))
                    self.iconphoto(True, self._icon_img)
            except Exception:
                pass

        def _build_rail(self):
            rail = ctk.CTkFrame(self, width=228, corner_radius=0, fg_color=T.RAIL,
                                border_width=0)
            rail.grid(row=0, column=0, rowspan=2, sticky="ns")
            rail.grid_propagate(False)
            rail.pack_propagate(False)
            top = ctk.CTkFrame(rail, fg_color="transparent")
            top.pack(fill="x", padx=14, pady=(18, 12))
            try:
                img = Image.open(resource_path(os.path.join("assets", "icon.png")))
                self._rail_logo = ctk.CTkImage(img, img, size=(34, 34))
                ctk.CTkLabel(top, image=self._rail_logo, text="").pack(side="left")
            except Exception:
                pass
            names = ctk.CTkFrame(top, fg_color="transparent")
            names.pack(side="left", padx=10)
            ctk.CTkLabel(names, text="Smart Traffic", font=T.font(14, "bold"), anchor="w").pack(
                anchor="w")
            ctk.CTkLabel(names, text=f"Monitor · v{__version__}", font=T.font(11),
                         text_color=T.SUB, anchor="w").pack(anchor="w")
            self.nav = {}

            def add(key, ic, label, parent=rail, badge=None, side="top"):
                item = NavItem(parent, ic, label, lambda k=key: self.show_page(k), badge=badge)
                item.pack(fill="x", padx=10, pady=1, side=side)
                self.nav[key] = item

            add("extras", "sparkle", "Extras", badge="lock")
            ctk.CTkFrame(rail, height=1, fg_color=T.SEPARATOR).pack(fill="x", padx=18, pady=8)
            ctk.CTkLabel(rail, text="Traffic", font=T.font(11, "medium"), text_color=T.MUTED,
                         anchor="w").pack(fill="x", padx=22, pady=(2, 2))
            for key, ic, label in [("analyze", "home", "Home"), ("howto", "book", "How to"),
                                   ("results", "chart", "Results"), ("cloud", "cloud", "Cloud")]:
                add(key, ic, label)
            bottom = ctk.CTkFrame(rail, fg_color="transparent")
            bottom.pack(side="bottom", fill="x", pady=(0, 12))
            for key, ic, label in [("settings", "gear", "Settings"), ("feedback", "bubble", "Feedback"),
                                   ("about", "info", "About")]:
                item = NavItem(bottom, ic, label, lambda k=key: self.show_page(k))
                item.pack(fill="x", padx=10, pady=1)
                self.nav[key] = item
            ctk.CTkLabel(bottom, text="Your data stays on this PC", font=T.font(10),
                         text_color=T.MUTED).pack(pady=(10, 0))

        def _build_status(self):
            bar = ctk.CTkFrame(self, height=32, corner_radius=0, fg_color=T.TOOLBAR)
            bar.grid(row=1, column=1, sticky="ew")
            bar.grid_propagate(False)
            self.status_lbl = ctk.CTkLabel(bar, text="Ready", font=T.font(12),
                                           text_color=T.SUB, anchor="w")
            self.status_lbl.pack(side="left", padx=18)
            self.right_lbl = ctk.CTkLabel(bar, text="", font=T.font(12), text_color=T.MUTED)
            self.right_lbl.pack(side="right", padx=18)
            self.progress = ctk.CTkProgressBar(bar, width=260, height=6)
            self.progress.set(0)
            self.progress.pack(side="right", padx=8)
            self._indeterminate = False
            try:
                self.sysmon = SysMonitor(bar)
                self.sysmon.pack(side="right", padx=(0, 18))
            except Exception:
                self.sysmon = None

        def show_page(self, key):
            if key in ExtrasPage.TABS:                 # lab pages live inside Extras
                self.show_page("extras")
                self.pages["extras"].select(key)
                self.pages[key].on_show()
                return
            for k, item in self.nav.items():
                item.set_selected(k == key)
            page = self.pages[key]
            page.tkraise()
            page.on_show()
            if key == "analyze":
                page.refresh_controls()
            self.current = key

        def _bind_keys(self):
            def typing():
                w = self.focus_get()
                return w is not None and w.winfo_class() in ("Entry", "Text")
            self.bind("<Control-o>", lambda e: self.pages["analyze"].browse())
            self.bind("<F5>", lambda e: self.pages["analyze"].start())
            self.bind("<Escape>", lambda e: self.pages["analyze"].stop())
            self.bind("<space>", lambda e: None if typing() else
                      self.pages["analyze"].toggle_pause())
            for i, k in enumerate(["analyze", "howto", "results", "cloud", "settings",
                                   "feedback", "about"], 1):
                self.bind(f"<Control-Key-{i}>", lambda e, k=k: self.show_page(k))

        # -- services used by pages --
        def toast(self, msg, kind="info", duration=5.0):
            self.toaster.show(msg, kind, duration)

        def status(self, text, right=None):
            self.status_lbl.configure(text=text)
            if right is not None:
                self.right_lbl.configure(text=right)

        def set_progress(self, value, indeterminate=False):
            if indeterminate and not self._indeterminate:
                self.progress.configure(mode="indeterminate")
                self.progress.start()
                self._indeterminate = True
            elif not indeterminate:
                if self._indeterminate:
                    self.progress.stop()
                    self.progress.configure(mode="determinate")
                    self._indeterminate = False
                self.progress.set(max(0.0, min(1.0, value)))

        def post(self, msg):
            """Thread-safe: worker threads send UI messages here."""
            self._queue.append(msg)

        def set_setting(self, attr, value):
            setattr(self.settings, attr, value)
            if self._save_job:
                self.after_cancel(self._save_job)
            self._save_job = self.after(600, self.save_settings_now)

        def save_settings_now(self):
            self._save_job = None
            save_json("settings.json", self.settings.to_json())

        def add_recent(self, mode, value):
            item = (mode, value)
            self.recent = [item] + [r for r in self.recent if r != item]
            self.recent = self.recent[:8]
            save_json("recent.json", self.recent)

        def open_benchmark(self):
            self.show_page("cloud_lab")

        # -- loop --
        def _tick(self):
            try:
                while self._queue:
                    msg = self._queue.pop(0)
                    kind = msg[0]
                    if kind == "toast":
                        self.toast(msg[1], msg[2])
                    elif kind == "status":
                        self.status(msg[1])
                    elif kind == "done":
                        res = msg[1]
                        self.pages["analyze"].finished(res)
                        self.pages["results"].load(res.output_dir)
                        self.pages["results_detail"].show_banner(fresh=True)
                        self.status(f"Saved to {res.output_dir}")
                        n = res.summary["traffic_study"]["volume_counted"]
                        pa = res.summary.get("people_animals") or {}
                        self.toast(f"Analysis complete - {n} vehicles counted, "
                                   f"{pa.get('pedestrians', 0)} pedestrians, "
                                   f"LOS {res.summary['traffic_study']['los']}.", "success")
                        if res.summary.get("frames_skipped"):
                            self.toast(f"{res.summary['frames_skipped']} frames were skipped "
                                       "because of errors (results are still valid).", "info")
                        self.show_page("results")
                        if self.settings.open_when_done:
                            self.pages["results"].play_video()
                    elif kind == "failed":
                        self.pages["analyze"].finished(error=msg[1])
                        self.status("Stopped - see the message for help")
                        show_error(msg[1], msg[2] if len(msg) > 2 else "", parent=self)
                    elif kind == "error":
                        show_error(msg[1], msg[2] if len(msg) > 2 else "", parent=self)
                    elif kind == "update":
                        self._on_update(*msg[1:])
                    elif kind == "feedback":
                        self.pages["feedback"].sent(msg[1], msg[2])
                    elif kind == "call":
                        msg[1]()
                self.pages["analyze"].tick()
                self.toaster.tick()
            except Exception:
                traceback.print_exc()
            self.after(33, self._tick)

        def check_updates(self, manual=False, done=None):
            """Ask GitHub for a newer version in the background."""
            def work():
                from smart_traffic import updater
                try:
                    info = updater.check()
                    self.post(("update", info, manual, done, None))
                except Exception as e:
                    self.post(("update", None, manual, done, e))
            threading.Thread(target=work, daemon=True).start()

        def _on_update(self, info, manual, done, error):
            if done:
                done(info, error)
            if not info:
                return
            skipped = (load_json("update.json", {}) or {}).get("skip")
            if skipped == info["version"] and not manual:
                return
            if self.update_win is None or not self.update_win.winfo_exists():
                self.update_win = UpdateWindow(self, info)
            self.update_win.lift()

        def _flush_feedback(self):
            def work():
                try:
                    from smart_traffic.feedback import flush_outbox
                    n = flush_outbox()
                    if n:
                        self.post(("toast", f"{n} saved feedback message(s) sent.", "success"))
                except Exception:
                    pass
            threading.Thread(target=work, daemon=True).start()

        def _on_close(self):
            page = self.pages["analyze"]
            if page.busy:
                page.stop()
                page.worker.join(timeout=4)
            self.save_settings_now()
            try:
                from smart_traffic import server_manager
                server_manager.stop()
            except Exception:
                pass
            self.destroy()

    video = sys.argv[1] if len(sys.argv) > 1 and os.path.exists(sys.argv[1]) else None
    App(video).mainloop()


def run_safely():
    """Start the app; if it fails to start, show a friendly error window with fixes."""
    try:
        main()
    except Exception as e:
        import traceback
        details = traceback.format_exc()
        try:
            from smart_traffic.errors import show_error
            show_error(f"The app could not start: {e}", details, fatal=True)
        except Exception:
            try:                                   # last resort: plain message
                import tkinter as tk
                from tkinter import messagebox
                r = tk.Tk()
                r.withdraw()
                messagebox.showerror("Smart Traffic Monitor",
                                     f"The app could not start.\n\n{e}\n\n"
                                     "Please reinstall the latest version from GitHub.")
            except Exception:
                pass


if __name__ == "__main__":
    run_safely()
