"""Reusable widgets: toasts, cards, KPI tiles, navigation, image view, tables."""

import os
import re
import time
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk
import cv2
from PIL import Image, ImageTk

from . import theme as T


# ---------------------------------------------------------------- toasts ----
class Toaster:
    """Small non-blocking notifications in the bottom-right corner.
    Repeated messages are merged ("x3") instead of stacking up."""

    COLORS = {"info": T.BLUE, "success": T.GREEN, "warning": T.ORANGE, "error": T.RED}

    def __init__(self, root):
        self.root = root
        self.items = []           # dicts: frame, key, count, label, expires

    @staticmethod
    def _key(msg):
        return re.sub(r"\d+(\.\d+)?", "#", msg)[:80]

    def show(self, msg, kind="info", duration=5.0):
        key = self._key(msg)
        for it in self.items:
            if it["key"] == key:
                it["count"] += 1
                it["label"].configure(text=f"{msg}   ×{it['count']}")
                it["expires"] = time.time() + duration
                return
        frame = ctk.CTkFrame(self.root, fg_color="#323234", corner_radius=14,
                             border_width=1, border_color="#48484a")
        dot = ctk.CTkLabel(frame, text="●", text_color=self.COLORS.get(kind, T.BLUE),
                           font=T.font(14), width=14)
        dot.pack(side="left", padx=(12, 6), pady=10)
        label = ctk.CTkLabel(frame, text=msg, wraplength=330, justify="left", anchor="w",
                             font=T.font(12))
        label.pack(side="left", fill="x", expand=True, pady=10)
        close = ctk.CTkLabel(frame, text="✕", text_color=T.MUTED, cursor="hand2", width=24,
                             font=T.font(12))
        close.pack(side="right", padx=(6, 10))
        item = {"frame": frame, "key": key, "count": 1, "label": label,
                "expires": time.time() + duration}
        close.bind("<Button-1>", lambda e, it=item: self._remove(it))
        self.items.append(item)
        if len(self.items) > 4:
            self._remove(self.items[0])
        self._layout()

    def _remove(self, item):
        if item in self.items:
            self.items.remove(item)
            item["frame"].destroy()
            self._layout()

    def _layout(self):
        y = -44
        for it in reversed(self.items):
            it["frame"].place(relx=1.0, rely=1.0, x=-18, y=y, anchor="se")
            it["frame"].lift()
            self.root.update_idletasks()
            y -= it["frame"].winfo_height() + 8

    def tick(self):
        now = time.time()
        for it in [i for i in self.items if i["expires"] < now]:
            self._remove(it)


# ---------------------------------------------------------- basic blocks ----
class Card(ctk.CTkFrame):
    def __init__(self, master, title=None, subtitle=None, **kw):
        kw.setdefault("corner_radius", T.R_CARD)
        kw.setdefault("fg_color", T.CARD)
        kw.setdefault("border_width", 1)
        kw.setdefault("border_color", T.SEPARATOR)
        super().__init__(master, **kw)
        self.body = self
        if title:
            ctk.CTkLabel(self, text=title, font=T.font(14, "bold"), anchor="w").pack(
                fill="x", padx=18, pady=(16, 0 if subtitle else 10))
            if subtitle:
                ctk.CTkLabel(self, text=subtitle, font=T.font(12), text_color=T.SUB,
                             anchor="w", justify="left", wraplength=640).pack(
                    fill="x", padx=18, pady=(2, 10))


class Kpi(ctk.CTkFrame):
    def __init__(self, master, title, value="–", color=None, sub=None):
        super().__init__(master, fg_color=T.CARD, corner_radius=T.R_CARD, border_width=1,
                         border_color=T.SEPARATOR)
        ctk.CTkLabel(self, text=title, font=T.font(11, "medium"), text_color=T.SUB,
                     anchor="w").pack(fill="x", padx=14, pady=(10, 0))
        self.value = ctk.CTkLabel(self, text=value, font=T.font(24, "bold", display=True),
                                  anchor="w", text_color=color or T.TEXT)
        self.value.pack(fill="x", padx=14)
        self.sub = ctk.CTkLabel(self, text=sub or "", font=T.font(11), text_color=T.SUB,
                                anchor="w")
        self.sub.pack(fill="x", padx=14, pady=(0, 10))

    def set(self, value, sub=None, color=None):
        self.value.configure(text=value)
        if sub is not None:
            self.sub.configure(text=sub)
        if color:
            self.value.configure(text_color=color)


class Pill(ctk.CTkLabel):
    def __init__(self, master, text, color=T.AMBER, bg=T.AMBER_DIM):
        super().__init__(master, text=f"  {text}  ", font=T.font(10, "bold"),
                         text_color=color, fg_color=bg, corner_radius=10, height=22)


def primary_button(master, text, command=None, **kw):
    kw.setdefault("height", 34)
    return ctk.CTkButton(master, text=text, command=command, fg_color=T.ACCENT,
                         hover_color=T.ACCENT_HI, text_color=T.ON_ACCENT,
                         text_color_disabled="#7f9fbf", font=T.font(13, "medium"), **kw)


def danger_button(master, text, command=None, **kw):
    kw.setdefault("height", 34)
    return ctk.CTkButton(master, text=text, command=command, fg_color="#3a2224",
                         hover_color="#4a2a2c", text_color=T.RED, font=T.font(13, "medium"),
                         text_color_disabled="#7a5050", **kw)


def ghost_button(master, text, command=None, **kw):
    kw.setdefault("height", 34)
    return ctk.CTkButton(master, text=text, command=command, fg_color="#3a3a3c",
                         hover_color="#48484a", border_width=0,
                         text_color=T.TEXT, font=T.font(12, "medium"), **kw)


# ------------------------------------------------------------ navigation ----
class NavItem(ctk.CTkFrame):
    """macOS sidebar row: icon + label, rounded selection pill."""

    def __init__(self, master, icon_name, label, command, badge=None):
        super().__init__(master, fg_color="transparent", corner_radius=8, height=34,
                         cursor="hand2")
        self.pack_propagate(False)
        self.command = command
        self.selected = False
        self.icon_name = icon_name
        from .icons import icon
        self._icon = icon
        self.icon = ctk.CTkLabel(self, text="", image=icon(icon_name, 17, T.ACCENT), width=22)
        self.icon.pack(side="left", padx=(10, 8))
        self.text = ctk.CTkLabel(self, text=label, font=T.font(13), text_color=T.TEXT,
                                 anchor="w")
        self.text.pack(side="left", fill="x", expand=True)
        widgets = [self, self.icon, self.text]
        if badge:
            self.badge = ctk.CTkLabel(self, text="", image=icon(badge, 13, T.MUTED), width=16)
            self.badge.pack(side="right", padx=(0, 10))
            widgets.append(self.badge)
        for w in widgets:
            w.bind("<Button-1>", lambda e: self.command())
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))

    def _hover(self, on):
        if not self.selected:
            self.configure(fg_color="#323235" if on else "transparent")

    def set_selected(self, sel):
        self.selected = sel
        self.configure(fg_color=T.SELECT if sel else "transparent")
        self.text.configure(font=T.font(13, "medium") if sel else T.font(13))


# ------------------------------------------------------------ image view ----
class ImageView(tk.Canvas):
    """Fast image display: resizes to fit and reuses one PhotoImage."""

    def __init__(self, master, empty_text="", bg=T.PANEL):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0)
        self.empty_text = empty_text
        self._bgr = None
        self._photo = None
        self._img_id = None
        self.img_rect = None          # (x, y, w, h, scale) of the drawn image
        self.overlay_cb = None
        self.bind("<Configure>", lambda e: self._render())
        self.after(50, self._render)

    def show(self, bgr):
        self._bgr = bgr
        self._render()

    def clear(self):
        self._bgr = None
        self._render()

    def _render(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10 or h < 10:
            return
        if self._bgr is None:
            self.delete("all")
            self._photo, self._img_id, self.img_rect = None, None, None
            if self.empty_text:
                self.create_text(w // 2, h // 2, text=self.empty_text, fill=T.MUTED,
                                 font=(T.UI_FONT, 13), justify="center")
            return
        ih, iw = self._bgr.shape[:2]
        scale = min(w / iw, h / ih)
        nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
        small = cv2.resize(self._bgr, (nw, nh),
                           interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        pil = Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
        x, y = (w - nw) // 2, (h - nh) // 2
        if self._photo is not None and (self._photo.width(), self._photo.height()) == (nw, nh) \
                and self._img_id is not None:
            self._photo.paste(pil)
            self.coords(self._img_id, x, y)
        else:
            self.delete("all")
            self._photo = ImageTk.PhotoImage(pil)
            self._img_id = self.create_image(x, y, image=self._photo, anchor="nw")
        self.img_rect = (x, y, nw, nh, scale)

    def to_image_fraction(self, ex, ey):
        """Canvas click -> (fx, fy) in 0..1 of the image, or None."""
        if not self.img_rect:
            return None
        x, y, w, h, _ = self.img_rect
        if not (x <= ex <= x + w and y <= ey <= y + h):
            return None
        return (ex - x) / w, (ey - y) / h


# ----------------------------------------------------------------- table ----
_STYLED = False


def _style_tables(root):
    global _STYLED
    if _STYLED:
        return
    st = ttk.Style(root)
    st.theme_use("default")
    st.configure("STM.Treeview", background=T.PANEL, fieldbackground=T.PANEL,
                 foreground=T.TEXT, rowheight=28, borderwidth=0, font=(T.UI_FONT, 11))
    st.configure("STM.Treeview.Heading", background=T.CARD_HI, foreground=T.SUB,
                 relief="flat", font=(T.UI_FONT, 10, "bold"), padding=(8, 6))
    st.map("STM.Treeview", background=[("selected", T.AMBER_DIM)],
           foreground=[("selected", T.TEXT)])
    st.map("STM.Treeview.Heading", background=[("active", T.BORDER)])
    st.layout("STM.Treeview", [("STM.Treeview.treearea", {"sticky": "nswe"})])
    _STYLED = True


class DataTable(ctk.CTkFrame):
    def __init__(self, master, empty="No data yet."):
        super().__init__(master, fg_color=T.PANEL, corner_radius=10)
        _style_tables(self)
        self.tree = ttk.Treeview(self, style="STM.Treeview", show="headings")
        sb = ctk.CTkScrollbar(self, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        sb.pack(side="right", fill="y", pady=6)
        self.tree.tag_configure("odd", background="#232325")
        self.tree.tag_configure("alert", foreground=T.RED)
        self.empty = empty
        self._rows = []
        self._sort = (None, False)

    def set(self, columns, rows, widths=None, alert_col=None):
        self.columns = columns
        self.tree.configure(columns=columns)
        for i, c in enumerate(columns):
            self.tree.heading(c, text=c, command=lambda c=c: self._sort_by(c))
            w = (widths or {}).get(c, max(80, 9 * len(str(c)) + 34))
            self.tree.column(c, width=w, minwidth=60, anchor="w" if i == 0 else "center",
                             stretch=True)
        self._rows = rows
        self._alert_col = alert_col
        if getattr(self, "auto_height", False):
            self.tree.configure(height=max(1, min(len(rows), 30)))
        self._fill()

    def _fill(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self._rows):
            tags = ["odd"] if i % 2 else []
            if self._alert_col is not None and r[self._alert_col]:
                tags.append("alert")
            self.tree.insert("", "end", values=r, tags=tags)

    def _sort_by(self, col):
        idx = self.columns.index(col)
        desc = not self._sort[1] if self._sort[0] == col else False

        def key(r):
            v = r[idx]
            try:
                return (0, float(v))
            except (TypeError, ValueError):
                return (1, str(v))
        self._rows.sort(key=key, reverse=desc)
        self._sort = (col, desc)
        self._fill()


class Row(ctk.CTkFrame):
    """Settings row: label + hint on the left, control on the right."""

    def __init__(self, master, label, hint=None):
        super().__init__(master, fg_color="transparent")
        self.grid_columnconfigure(0, weight=1)
        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(left, text=label, font=T.font(13), anchor="w").pack(anchor="w")
        if hint:
            ctk.CTkLabel(left, text=hint, font=T.font(11), text_color=T.MUTED, anchor="w",
                         justify="left", wraplength=430).pack(anchor="w")
        self.right = ctk.CTkFrame(self, fg_color="transparent")
        self.right.grid(row=0, column=1, sticky="e", padx=(16, 0))
        self.pack(fill="x", padx=18, pady=7)


# --------------------------------------------------------- system monitor ----
class SysMonitor(ctk.CTkFrame):
    """Tiny CPU / RAM / GPU / network meters for the status bar.
    Readings are taken in a background thread once a second."""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self.vals = {}
        self.meters = {}
        for key in ("CPU", "RAM", "GPU", "NET"):
            box = ctk.CTkFrame(self, fg_color="transparent")
            box.pack(side="left", padx=(0, 12))
            lbl = ctk.CTkLabel(box, text=f"{key} –", font=T.font(10, mono=True),
                               text_color=T.MUTED, anchor="w")
            lbl.pack(side="top", anchor="w")
            bar = ctk.CTkProgressBar(box, width=64, height=4, corner_radius=2)
            bar.set(0)
            bar.pack(side="top", anchor="w")
            self.meters[key] = (lbl, bar, box)
        self._net_prev = None
        self._gpu = None
        self._stop = False
        import threading
        threading.Thread(target=self._sample_loop, daemon=True).start()
        self.after(1000, self._refresh)

    def _init_gpu(self):
        if os.name == "nt":                      # any GPU brand: Windows "GPU Engine" counters
            try:
                self._gpu = ("pdh", _WinGpuCounter())
                self._gpu[1].read()
                return
            except Exception:
                pass
        try:
            import pynvml
            pynvml.nvmlInit()
            self._gpu = ("nvml", pynvml, pynvml.nvmlDeviceGetHandleByIndex(0))
        except Exception:
            self._gpu = False

    def _link_mbps(self, psutil):
        best = 0
        try:
            for name, st in psutil.net_if_stats().items():
                if st.isup and st.speed and "loopback" not in name.lower() and name != "lo":
                    best = max(best, st.speed)
        except Exception:
            pass
        return best or 100

    def _sample_loop(self):
        try:
            import psutil
        except Exception:
            return
        self._init_gpu()
        psutil.cpu_percent(None)
        link = self._link_mbps(psutil)
        n = 0
        while not self._stop:
            time.sleep(1.0)
            n += 1
            if n % 30 == 0:
                link = self._link_mbps(psutil)
            v = {"CPU": psutil.cpu_percent(None), "RAM": psutil.virtual_memory().percent}
            try:
                io = psutil.net_io_counters()
                now = (time.time(), io.bytes_sent, io.bytes_recv)
                if self._net_prev:
                    dt = max(now[0] - self._net_prev[0], 1e-3)
                    up = (now[1] - self._net_prev[1]) / dt
                    down = (now[2] - self._net_prev[2]) / dt
                    v["NET"] = min(100.0, (up + down) * 8 / (link * 1e6) * 100)
                    v["NET_up"], v["NET_down"] = up, down
                self._net_prev = now
            except Exception:
                pass
            if self._gpu:
                try:
                    if self._gpu[0] == "pdh":
                        v["GPU"] = self._gpu[1].read()
                    else:
                        v["GPU"] = float(self._gpu[1].nvmlDeviceGetUtilizationRates(self._gpu[2]).gpu)
                except Exception:
                    pass
            self.vals = v

    @staticmethod
    def _rate(b):
        return f"{b / 1e6:.1f}M" if b >= 1e6 else f"{b / 1e3:.0f}K"

    def _refresh(self):
        if not self.winfo_exists():
            return
        v = self.vals
        for key, (lbl, bar, box) in self.meters.items():
            if key == "GPU" and self._gpu is False:
                box.pack_forget()
                continue
            if key not in v:
                continue
            pct = v[key]
            text = f"{key} {pct:3.0f}%"
            if key == "NET":
                text = f"NET {pct:.0f}%  ↑{self._rate(v.get('NET_up', 0))} ↓{self._rate(v.get('NET_down', 0))}"
            color = T.RED if pct >= 90 else T.AMBER if pct >= 70 else T.SUB
            lbl.configure(text=text, text_color=color)
            bar.set(max(0.0, min(1.0, pct / 100)))
            bar.configure(progress_color=T.RED if pct >= 90 else T.AMBER)
        self.after(1000, self._refresh)

    def destroy(self):
        self._stop = True
        super().destroy()


class _WinGpuCounter:
    """GPU busy % on Windows for Intel, AMD and NVIDIA - the same numbers Task Manager shows."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct = ctypes
        self.pdh = ctypes.WinDLL("pdh")

        class Value(ctypes.Structure):
            _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

        class Item(ctypes.Structure):
            _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", Value)]
        self.Item = Item
        self.query = wintypes.HANDLE()
        self.counter = wintypes.HANDLE()
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)) != 0:
            raise OSError("PdhOpenQuery failed")
        if self.pdh.PdhAddEnglishCounterW(self.query, "\\GPU Engine(*)\\Utilization Percentage",
                                          None, ctypes.byref(self.counter)) != 0:
            raise OSError("no GPU counters")
        self.pdh.PdhCollectQueryData(self.query)

    def read(self):
        ct = self.ct
        from ctypes import wintypes
        self.pdh.PdhCollectQueryData(self.query)
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        PDH_FMT_DOUBLE, PDH_MORE_DATA = 0x00000200, 0x800007D2
        rc = self.pdh.PdhGetFormattedCounterArrayW(self.counter, PDH_FMT_DOUBLE, ct.byref(size),
                                                   ct.byref(count), None)
        if rc & 0xFFFFFFFF != PDH_MORE_DATA or not size.value:
            return 0.0
        buf = (ct.c_byte * size.value)()
        rc = self.pdh.PdhGetFormattedCounterArrayW(self.counter, PDH_FMT_DOUBLE, ct.byref(size),
                                                   ct.byref(count), buf)
        if rc != 0:
            return 0.0
        items = ct.cast(buf, ct.POINTER(self.Item))
        engines = {}
        for i in range(count.value):
            name = items[i].szName or ""
            key = name.split("_luid_", 1)[-1]          # one GPU engine, summed over all programs
            engines[key] = engines.get(key, 0.0) + max(0.0, items[i].FmtValue.doubleValue)
        return min(100.0, max(engines.values(), default=0.0))
