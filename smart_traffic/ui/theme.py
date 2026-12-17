"""Visual identity (v1.0): a macOS-style dark look.

Inter font (bundled, the closest free match to Apple's SF Pro), soft rounded corners,
a grey sidebar, layered panels and the system blue accent.
"""

import glob
import os
import sys

import customtkinter as ctk

# -- macOS dark palette --------------------------------------------------------
BG = "#1e1e1e"          # window / content
RAIL = "#2a2a2c"        # sidebar (macOS sidebar grey)
TOOLBAR = "#232325"     # header strip
PANEL = "#18181a"       # inputs, wells, video
CARD = "#2c2c2e"        # cards (secondary background)
CARD_HI = "#3a3a3c"     # raised / hover (tertiary)
BORDER = "#3d3d40"      # hairlines
SEPARATOR = "#38383a"
TEXT = "#f5f5f7"
SUB = "#a1a1a6"
MUTED = "#6e6e73"
ACCENT = "#0a84ff"      # system blue
ACCENT_HI = "#409cff"
ACCENT_DIM = "#173a5e"
GREEN = "#30d158"
RED = "#ff453a"
ORANGE = "#ff9f0a"
YELLOW = "#ffd60a"
PURPLE = "#bf5af2"
TEAL = "#64d2ff"
BLUE = ACCENT
SELECT = "#3a3a3d"      # sidebar selection pill
ON_ACCENT = "#ffffff"

# names used by older pages
AMBER, AMBER_HI, AMBER_DIM, ON_AMBER = ACCENT, ACCENT_HI, ACCENT_DIM, ON_ACCENT

LOS_COLORS = {"A": "#28a745", "B": "#5cb85c", "C": "#c9a400", "D": "#e58a00",
              "E": "#e0592a", "F": "#d93025"}
CONGESTION_COLORS = {"Free flow": GREEN, "Moderate": YELLOW, "Heavy": ORANGE, "Jammed": RED}

R_CARD, R_BUTTON, R_SMALL = 12, 8, 6

if sys.platform.startswith("win"):
    FALLBACK, MONO_FONT = "Segoe UI", "Cascadia Mono"
elif sys.platform == "darwin":
    FALLBACK, MONO_FONT = "Helvetica Neue", "Menlo"
else:
    FALLBACK, MONO_FONT = "DejaVu Sans", "DejaVu Sans Mono"
UI_FONT = "Inter"
_families = None


def load_fonts():
    """Make the bundled Inter font available to this app only (no install needed)."""
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    files = glob.glob(os.path.join(here, "assets", "fonts", "*.otf"))
    if os.name == "nt":
        try:
            import ctypes
            for f in files:
                ctypes.windll.gdi32.AddFontResourceExW(f, 0x10, 0)   # FR_PRIVATE
        except Exception:
            pass


def _have(family):
    global _families
    if _families is None:
        try:
            import tkinter.font as tkfont
            _families = {f.lower() for f in tkfont.families()}
        except Exception:
            return False
    return family.lower() in _families


def font(size=13, weight="normal", mono=False, display=False):
    """weight: normal / medium / bold (semibold, like macOS headings) / heavy."""
    if mono:
        return ctk.CTkFont(family=MONO_FONT, size=size)
    if weight in ("bold", "heavy"):
        fam = ("Inter Display SemiBold" if display else "Inter SemiBold") if weight == "bold" \
            else ("Inter Display" if display else "Inter")
        if _have(fam):
            return ctk.CTkFont(family=fam, size=size, weight="bold" if weight == "heavy" else "normal")
        fam = "Inter" if _have("Inter") else FALLBACK
        return ctk.CTkFont(family=fam, size=size, weight="bold")
    if weight == "medium" and _have("Inter Medium"):
        return ctk.CTkFont(family="Inter Medium", size=size)
    return ctk.CTkFont(family="Inter" if _have("Inter") else FALLBACK, size=size)


def dark_title_bar(window):
    """Windows 10/11: dark title bar that matches the app (macOS-like seamless window)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        on = ctypes.c_int(1)
        for attr in (20, 19):                       # DWMWA_USE_IMMERSIVE_DARK_MODE
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(on), 4) == 0:
                break
        color = ctypes.c_int(0x00252423)            # caption colour (BGR) - Windows 11
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(color), 4)
        corner = ctypes.c_int(2)                    # rounded window corners - Windows 11
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), 4)
    except Exception:
        pass


def apply():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    t = ctk.ThemeManager.theme

    def c(x):
        return [x, x]

    t["CTk"]["fg_color"] = c(BG)
    t["CTkToplevel"]["fg_color"] = c(BG)
    t["CTkFrame"].update(fg_color=c(CARD), top_fg_color=c(CARD_HI), border_color=c(BORDER),
                         corner_radius=R_CARD)
    t["CTkButton"].update(fg_color=c(CARD_HI), hover_color=c("#48484a"), text_color=c(TEXT),
                          border_color=c(BORDER), text_color_disabled=c(MUTED),
                          corner_radius=R_BUTTON)
    t["CTkLabel"]["text_color"] = c(TEXT)
    t["CTkEntry"].update(fg_color=c(PANEL), border_color=c(BORDER), text_color=c(TEXT),
                         placeholder_text_color=c(MUTED), corner_radius=R_BUTTON, border_width=1)
    t["CTkCheckBox"].update(fg_color=c(ACCENT), hover_color=c(ACCENT_HI), border_color=c(MUTED),
                            checkmark_color=c(ON_ACCENT), text_color=c(TEXT), corner_radius=5)
    t["CTkSwitch"].update(fg_color=c("#48484a"), progress_color=c(GREEN), button_color=c("#ffffff"),
                          button_hover_color=c("#ffffff"), text_color=c(TEXT))
    t["CTkSlider"].update(fg_color=c("#48484a"), progress_color=c(ACCENT), button_color=c("#ffffff"),
                          button_hover_color=c("#e5e5ea"))
    t["CTkProgressBar"].update(fg_color=c("#48484a"), progress_color=c(ACCENT), corner_radius=4)
    t["CTkOptionMenu"].update(fg_color=c(CARD_HI), button_color=c(CARD_HI),
                              button_hover_color=c("#48484a"), text_color=c(TEXT),
                              corner_radius=R_BUTTON)
    t["CTkComboBox"].update(fg_color=c(PANEL), border_color=c(BORDER), button_color=c(CARD_HI),
                            button_hover_color=c("#48484a"), text_color=c(TEXT),
                            corner_radius=R_BUTTON)
    t["CTkSegmentedButton"].update(fg_color=c("#1c1c1e"), selected_color=c("#5a5a5e"),
                                   selected_hover_color=c("#636366"), unselected_color=c("#1c1c1e"),
                                   unselected_hover_color=c(CARD_HI), text_color=c(TEXT),
                                   corner_radius=R_BUTTON)
    t["CTkScrollbar"].update(button_color=c("#4a4a4d"), button_hover_color=c("#636366"),
                             corner_radius=6)
    t["CTkTextbox"].update(fg_color=c(PANEL), border_color=c(BORDER), text_color=c(TEXT),
                           scrollbar_button_color=c("#4a4a4d"),
                           scrollbar_button_hover_color=c("#636366"), corner_radius=R_BUTTON)
    t["CTkScrollableFrame"]["label_fg_color"] = c(CARD)
    t["DropdownMenu"].update(fg_color=c("#2c2c2e"), hover_color=c(ACCENT), text_color=c(TEXT))
    fam = UI_FONT if _have(UI_FONT) else FALLBACK
    for os_name in ("macOS", "Windows", "Linux"):
        if os_name in t["CTkFont"]:
            t["CTkFont"][os_name]["family"] = fam
