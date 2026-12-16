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


def main():
    import multiprocessing
    multiprocessing.freeze_support()          # needed for the Windows .exe
    if sys.stdout is None:                    # windowed .exe has no console
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")

    import customtkinter as ctk
    from PIL import Image, ImageTk

    from smart_traffic import APP_NAME, __version__
    from smart_traffic.config import Settings, load_json, resource_path, save_json
    from smart_traffic.ui import theme as T
    from smart_traffic.ui.pages import (AboutPage, AnalyzePage, BenchmarkWindow, FeedbackPage,
                                        ResultsPage, SettingsPage, open_path)
    from smart_traffic.ui.widgets import NavItem, Toaster

    T.apply()

    class App(ctk.CTk):
        def __init__(self, video=None):
            super().__init__()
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

            self.pages = {
                "analyze": AnalyzePage(self.content, self),
                "results": ResultsPage(self.content, self),
                "settings": SettingsPage(self.content, self),
                "feedback": FeedbackPage(self.content, self),
                "about": AboutPage(self.content, self),
            }
            for p in self.pages.values():
                p.grid(row=0, column=0, sticky="nsew")
            self.toaster = Toaster(self)
            self.show_page("analyze")
            self._bind_keys()
            self.protocol("WM_DELETE_WINDOW", self._on_close)
            self.after(33, self._tick)
            self.after(1500, self._flush_feedback)
            if video:
                self.after(300, lambda: self.pages["analyze"].load_path(video))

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
            rail = ctk.CTkFrame(self, width=92, corner_radius=0, fg_color=T.RAIL)
            rail.grid(row=0, column=0, rowspan=2, sticky="ns")
            rail.grid_propagate(False)
            try:
                img = Image.open(resource_path(os.path.join("assets", "icon.png")))
                self._rail_logo = ctk.CTkImage(img, img, size=(44, 44))
                ctk.CTkLabel(rail, image=self._rail_logo, text="").pack(pady=(18, 18))
            except Exception:
                ctk.CTkLabel(rail, text="STM", font=T.font(16, "bold")).pack(pady=18)
            self.nav = {}
            for key, glyph, label in [("analyze", "▶", "Analyze"), ("results", "▤", "Results"),
                                      ("settings", "⚙", "Settings"),
                                      ("feedback", "✉", "Feedback"), ("about", "ⓘ", "About")]:
                item = NavItem(rail, glyph, label, lambda k=key: self.show_page(k))
                item.pack(pady=3, padx=11)
                self.nav[key] = item
            ctk.CTkLabel(rail, text=f"v{__version__}", font=T.font(10),
                         text_color=T.MUTED).pack(side="bottom", pady=14)

        def _build_status(self):
            bar = ctk.CTkFrame(self, height=34, corner_radius=0, fg_color=T.RAIL)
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

        def show_page(self, key):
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
            for i, k in enumerate(["analyze", "results", "settings", "feedback", "about"], 1):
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
            if self.bench is not None and self.bench.winfo_exists():
                self.bench.focus()
                return
            self.bench = BenchmarkWindow(self)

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
                        self.status(f"Saved to {res.output_dir}")
                        n = res.summary["traffic_study"]["volume_counted"]
                        self.toast(f"Analysis complete - {n} vehicles counted, "
                                   f"LOS {res.summary['traffic_study']['los']}.", "success")
                        if res.summary.get("frames_skipped"):
                            self.toast(f"{res.summary['frames_skipped']} frames were skipped "
                                       "because of errors (results are still valid).", "info")
                        self.show_page("results")
                        if self.settings.open_when_done:
                            open_path(res.files.get("annotated_video"))
                    elif kind == "failed":
                        self.pages["analyze"].finished(error=msg[1])
                        self.status("Stopped")
                        self.toast(f"Could not analyse: {msg[1]}", "error", duration=8)
                    elif kind == "feedback":
                        self.pages["feedback"].sent(msg[1], msg[2])
                self.pages["analyze"].tick()
                self.toaster.tick()
            except Exception:
                traceback.print_exc()
            self.after(33, self._tick)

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
            self.destroy()

    video = sys.argv[1] if len(sys.argv) > 1 and os.path.exists(sys.argv[1]) else None
    App(video).mainloop()


if __name__ == "__main__":
    main()
