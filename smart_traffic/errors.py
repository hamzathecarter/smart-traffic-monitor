"""Friendly error messages: explain what went wrong in simple words and suggest fixes.

Uses plain tkinter only, so it still works even if other parts of the app are broken.
"""

import os
import platform
import sys
import time
import urllib.parse
import webbrowser

ISSUES_URL = "https://github.com/hamzathecarter/smart-traffic-monitor/issues/new"
VC_REDIST_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
RELEASES_URL = "https://github.com/hamzathecarter/smart-traffic-monitor/releases"

# (words to look for, title, explanation, fixes)
KNOWN = [
    (["dll load failed", "c10.dll", "winerror 126", "winerror 1114", "vcruntime", "msvcp140",
      "the specified module could not be found"],
     "A Windows component is missing",
     "The app needs the Microsoft Visual C++ Runtime, a free part of Windows that some "
     "computers don't have yet.",
     ["Install the Microsoft Visual C++ Runtime (link below), then restart your computer.",
      "Reinstall Smart Traffic Monitor using the latest installer from GitHub Releases.",
      "Make sure your Windows is 64-bit (Settings → System → About)."]),

    (["no module named", "importerror", "modulenotfounderror", "cannot import name"],
     "Part of the app is missing",
     "Some files the app needs could not be found. This usually happens when the app was not "
     "installed completely or a file was deleted by antivirus software.",
     ["Uninstall the app, then install it again with the latest installer.",
      "If your antivirus removed a file, add the app folder to its allowed list.",
      "Running from source? Open a terminal in the project folder and run:  "
      "pip install -r requirements.txt"]),

    (["out of memory", "memoryerror", "cuda error", "not enough memory", "bad_alloc",
      "defaultcpuallocator"],
     "Your computer ran out of memory",
     "The video or settings need more memory (RAM) than is free right now.",
     ["Close other programs (especially browsers and games) and try again.",
      "In Settings choose: AI model = Fast, Detail level = 480, Process every = 2.",
      "Set Processor to CPU if you have an older graphics card.",
      "Try a shorter or lower-resolution video."]),

    (["nms time limit", "nms failed"],
     "The computer is too busy",
     "Some frames took too long to process, so they were skipped. Results are still saved.",
     ["Close other heavy programs while analysing.",
      "In Settings choose Detail level = 480 and Process every = 2.",
      "Plug in your laptop charger - laptops slow down on battery."]),

    (["could not open camera", "no picture from camera", "camera signal lost"],
     "The camera could not be opened",
     "The camera is busy, blocked by Windows privacy settings, or the camera number is wrong.",
     ["Close apps that may be using the camera (Zoom, Teams, WhatsApp, the Camera app).",
      "Windows Settings → Privacy & security → Camera → turn ON 'Let desktop apps access "
      "your camera'.",
      "Try camera number 1 instead of 0 (for USB cameras).",
      "Unplug and reconnect a USB camera."]),

    (["could not connect to stream", "no picture from stream", "rtsp", "connection refused",
      "network is unreachable", "no route to host"],
     "Could not connect to the CCTV stream",
     "The stream link did not send any video. The link, password or network may be wrong.",
     ["Make sure the computer is on the same network (Wi-Fi/LAN) as the camera or recorder.",
      "Check the link, username and password - test the same link in VLC (Media → Open "
      "Network Stream).",
      "Try the camera's sub-stream (often ends in /102 or stream2) - it is lighter.",
      "Restart the camera / DVR and try again."]),

    (["could not open video", "could not read", "moov atom", "invalid data found",
      "video has no readable frames"],
     "This video could not be opened",
     "The file may be damaged, in an unusual format, still downloading, or stored only "
     "in the cloud.",
     ["Make sure the video plays normally in your video player.",
      "If it is in OneDrive or Google Drive, right-click it → 'Always keep on this device'.",
      "Convert it to MP4 (H.264) with a free tool like HandBrake or VLC, then try again.",
      "Move the video to a simple folder like Documents and rename it to e.g. traffic.mp4."]),

    (["permission denied", "permissionerror", "access is denied", "read-only",
      "winerror 5", "errno 13"],
     "Results could not be saved",
     "The app is not allowed to write in that folder, or a result file is open in another "
     "program.",
     ["Close result files that are open in Excel or another program.",
      "In Settings → Results folder → Choose, pick a folder in Documents.",
      "Don't keep videos inside 'Program Files' - move them to Documents or Desktop."]),

    (["no space left", "errno 28", "disk full", "not enough space"],
     "Your disk is full",
     "There is not enough free space to save the results and annotated video.",
     ["Free some space (empty the Recycle Bin, delete old results_... folders).",
      "Turn OFF 'Save annotated video' in Settings - it uses the most space.",
      "Choose a results folder on another drive in Settings."]),

    (["urlerror", "getaddrinfo", "download failure", "attempt_download", "yolov8s.pt",
      "yolov8m.pt", "certificate verify failed"],
     "A file could not be downloaded",
     "The Balanced and Accurate AI models are downloaded the first time you use them, and "
     "that needs internet.",
     ["Connect to the internet and try again.",
      "Or go to Settings and choose AI model = Fast (it is built in and works offline)."]),

    (["_tkinter", "tclerror", "couldn't connect to display", "no display name"],
     "The app window could not be created",
     "A part of the window system did not load.",
     ["Restart your computer and open the app again.",
      "Reinstall the app with the latest installer."]),
]

GENERIC = ("Something unexpected happened",
           "The app hit a problem it did not expect. Your previous results are safe.",
           ["Close the app and open it again.",
            "Try a different video to see if the problem is with one file.",
            "Install the latest version from GitHub Releases.",
            "Send the report (button below) so it can be fixed."])


def explain(text):
    low = (text or "").lower()
    for words, title, why, fixes in KNOWN:
        if any(w in low for w in words):
            return title, why, fixes
    return GENERIC


def save_report(details):
    folder = os.path.join(os.path.expanduser("~"), "Documents", "SmartTrafficMonitor")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        folder = os.path.expanduser("~")
    path = os.path.join(folder, f"error_report_{time.strftime('%Y%m%d_%H%M%S')}.txt")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(details)
        return path
    except OSError:
        return None


def system_info():
    try:
        from . import __version__
    except Exception:
        __version__ = "?"
    return (f"App version: {__version__}\nWindows/OS: {platform.platform()}\n"
            f"Python: {platform.python_version()} ({'exe' if getattr(sys, 'frozen', False) else 'source'})\n"
            f"Time: {time.strftime('%Y-%m-%d %H:%M:%S')}")


def show_error(error_text, details="", parent=None, fatal=False):
    """Show a friendly error window. If parent is None, creates its own window and waits."""
    import tkinter as tk

    title, why, fixes = explain(f"{error_text}\n{details}")
    report = (f"{title}\n\nError: {error_text}\n\n{system_info()}\n\n"
              f"Technical details:\n{details or error_text}")
    report_path = save_report(report) if fatal else None

    bg, card, text, sub, amber, red, border = ("#1e1e1e", "#2c2c2e", "#f5f5f7", "#a1a1a6",
                                               "#0a84ff", "#ff453a", "#3d3d40")
    font = "Segoe UI" if os.name == "nt" else "DejaVu Sans"
    try:
        import tkinter.font as tkfont
        if "Inter" in tkfont.families():
            font = "Inter"
    except Exception:
        pass
    mono = "Consolas" if os.name == "nt" else "DejaVu Sans Mono"

    own_root = parent is None
    if own_root:
        root = tk.Tk()
        root.withdraw()
        win = tk.Toplevel(root)
    else:
        win = tk.Toplevel(parent)
        try:
            win.transient(parent)
        except Exception:
            pass
    win.title("Smart Traffic Monitor - problem")
    win.configure(bg=bg)
    win.geometry("620x560")
    win.minsize(520, 420)

    head = tk.Frame(win, bg=bg)
    head.pack(fill="x", padx=22, pady=(20, 6))
    tk.Label(head, text="!", bg=red, fg="white", font=(font, 18, "bold"), width=2).pack(
        side="left", padx=(0, 14))
    tk.Label(head, text=title, bg=bg, fg=text, font=(font, 16, "bold"), anchor="w",
             justify="left", wraplength=500).pack(side="left", fill="x")

    tk.Label(win, text=why, bg=bg, fg=sub, font=(font, 11), anchor="w", justify="left",
             wraplength=570).pack(fill="x", padx=22, pady=(4, 12))

    box = tk.Frame(win, bg=card, highlightbackground=border, highlightthickness=1)
    box.pack(fill="x", padx=22)
    tk.Label(box, text="What you can try", bg=card, fg=amber, font=(font, 11, "bold"),
             anchor="w").pack(fill="x", padx=14, pady=(10, 4))
    for i, fix in enumerate(fixes, 1):
        row = tk.Frame(box, bg=card)
        row.pack(fill="x", padx=14, pady=2)
        tk.Label(row, text=f"{i}.", bg=card, fg=amber, font=(font, 11, "bold"), width=2,
                 anchor="nw").pack(side="left", anchor="n")
        tk.Label(row, text=fix, bg=card, fg=text, font=(font, 11), anchor="w", justify="left",
                 wraplength=520).pack(side="left", fill="x")
    links = tk.Frame(box, bg=card)
    links.pack(fill="x", padx=14, pady=(6, 10))

    def link(label, url):
        l = tk.Label(links, text=label, bg=card, fg="#5aa2ff", font=(font, 10, "underline"),
                     cursor="hand2")
        l.pack(side="left", padx=(0, 16))
        l.bind("<Button-1>", lambda e: webbrowser.open(url))
    if "Visual C++" in " ".join(fixes):
        link("Download Visual C++ Runtime", VC_REDIST_URL)
    link("Latest version", RELEASES_URL)

    details_frame = tk.Frame(win, bg=bg)
    txt = tk.Text(details_frame, height=8, bg="#18181a", fg=sub, font=(mono, 9), wrap="word",
                  relief="flat", highlightthickness=1, highlightbackground=border)
    txt.insert("1.0", report)
    txt.configure(state="disabled")
    txt.pack(fill="both", expand=True)
    shown = {"v": False}

    def toggle():
        shown["v"] = not shown["v"]
        if shown["v"]:
            details_frame.pack(fill="both", expand=True, padx=22, pady=(10, 0), before=btns)
            tbtn.configure(text="Hide technical details")
        else:
            details_frame.pack_forget()
            tbtn.configure(text="Show technical details")

    def copy():
        win.clipboard_clear()
        win.clipboard_append(report)
        cbtn.configure(text="Copied ✓")

    def send():
        q = urllib.parse.urlencode({"title": f"[Bug] {title}",
                                    "body": f"**What I was doing:**\n\n\n**Report:**\n```\n{report[:5000]}\n```"})
        webbrowser.open(f"{ISSUES_URL}?{q}")

    def close():
        win.destroy()
        if own_root:
            root.destroy()

    btns = tk.Frame(win, bg=bg)
    btns.pack(fill="x", side="bottom", padx=22, pady=16)

    def button(label, cmd, primary=False):
        b = tk.Button(btns, text=label, command=cmd, relief="flat", cursor="hand2",
                      font=(font, 10, "bold" if primary else "normal"), padx=12, pady=6,
                      bg=amber if primary else "#3a3a3c", fg="#ffffff" if primary else text,
                      activebackground="#409cff" if primary else "#48484a",
                      activeforeground="#ffffff" if primary else text, bd=0)
        return b
    tbtn = button("Show technical details", toggle)
    tbtn.pack(side="left")
    cbtn = button("Copy details", copy)
    cbtn.pack(side="left", padx=8)
    button("Report problem", send).pack(side="left")
    button("Close" if not fatal else "Close app", close, primary=True).pack(side="right")
    if report_path:
        tk.Label(win, text=f"A report was saved to: {report_path}", bg=bg, fg="#6d7686",
                 font=(font, 9), anchor="w", wraplength=570, justify="left").pack(
            fill="x", side="bottom", padx=22)

    win.protocol("WM_DELETE_WINDOW", close)
    try:                                   # centre over the app (or the screen)
        win.update_idletasks()
        w, h = 620, 560
        if parent is not None:
            x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
        else:
            x = (win.winfo_screenwidth() - w) // 2
            y = (win.winfo_screenheight() - h) // 3
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
    except Exception:
        pass
    win.lift()
    win.focus_force()
    if own_root:
        root.wait_window(win)
    return win
