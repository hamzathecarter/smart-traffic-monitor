"""Visual identity: a dark 'night road' palette with signal-amber accents."""

import sys

import customtkinter as ctk

BG = "#0d0f13"          # window
RAIL = "#0a0c10"        # navigation rail
PANEL = "#13161c"       # inputs, wells
CARD = "#181c23"        # cards
CARD_HI = "#20252e"     # raised / hover
BORDER = "#2a303b"
TEXT = "#eceef2"
SUB = "#a6aebb"
MUTED = "#6d7686"
AMBER = "#f5b301"       # signal amber
AMBER_HI = "#ffc62e"
AMBER_DIM = "#3b2f0a"
GREEN = "#38c487"
RED = "#ef5a52"
BLUE = "#5aa2ff"
ORANGE = "#f39a3d"
ON_AMBER = "#17130a"

LOS_COLORS = {"A": "#1e9e5a", "B": "#5bb450", "C": "#c9b200", "D": "#e58a00",
              "E": "#e0592a", "F": "#c62828"}

if sys.platform.startswith("win"):
    UI_FONT, MONO_FONT = "Segoe UI", "Cascadia Mono"
elif sys.platform == "darwin":
    UI_FONT, MONO_FONT = "Helvetica Neue", "Menlo"
else:
    UI_FONT, MONO_FONT = "DejaVu Sans", "DejaVu Sans Mono"


def font(size=13, weight="normal", mono=False):
    return ctk.CTkFont(family=MONO_FONT if mono else UI_FONT, size=size, weight=weight)


def apply():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    t = ctk.ThemeManager.theme

    def c(x):
        return [x, x]

    t["CTk"]["fg_color"] = c(BG)
    t["CTkToplevel"]["fg_color"] = c(BG)
    t["CTkFrame"].update(fg_color=c(CARD), top_fg_color=c(CARD_HI), border_color=c(BORDER))
    t["CTkButton"].update(fg_color=c(CARD_HI), hover_color=c("#2b313c"), text_color=c(TEXT),
                          border_color=c(BORDER), text_color_disabled=c(MUTED), corner_radius=8)
    t["CTkLabel"]["text_color"] = c(TEXT)
    t["CTkEntry"].update(fg_color=c(PANEL), border_color=c(BORDER), text_color=c(TEXT),
                         placeholder_text_color=c(MUTED), corner_radius=8)
    t["CTkCheckBox"].update(fg_color=c(AMBER), hover_color=c(AMBER_HI), border_color=c(MUTED),
                            checkmark_color=c(ON_AMBER), text_color=c(TEXT), corner_radius=5)
    t["CTkSwitch"].update(fg_color=c(BORDER), progress_color=c(AMBER), button_color=c(TEXT),
                          button_hover_color=c("#ffffff"), text_color=c(TEXT))
    t["CTkSlider"].update(fg_color=c(BORDER), progress_color=c(AMBER), button_color=c(AMBER),
                          button_hover_color=c(AMBER_HI))
    t["CTkProgressBar"].update(fg_color=c(BORDER), progress_color=c(AMBER))
    t["CTkOptionMenu"].update(fg_color=c(CARD_HI), button_color=c("#2b313c"),
                              button_hover_color=c("#353c49"), text_color=c(TEXT), corner_radius=8)
    t["CTkComboBox"].update(fg_color=c(PANEL), border_color=c(BORDER), button_color=c(BORDER),
                            button_hover_color=c(MUTED), text_color=c(TEXT))
    t["CTkSegmentedButton"].update(fg_color=c(PANEL), selected_color=c(AMBER_DIM),
                                   selected_hover_color=c("#4a3b0d"), unselected_color=c(PANEL),
                                   unselected_hover_color=c(CARD_HI), text_color=c(TEXT),
                                   corner_radius=8)
    t["CTkScrollbar"].update(button_color=c(BORDER), button_hover_color=c(MUTED))
    t["CTkTextbox"].update(fg_color=c(PANEL), border_color=c(BORDER), text_color=c(TEXT),
                           scrollbar_button_color=c(BORDER),
                           scrollbar_button_hover_color=c(MUTED))
    t["CTkScrollableFrame"]["label_fg_color"] = c(CARD)
    t["DropdownMenu"].update(fg_color=c(CARD_HI), hover_color=c("#2f3542"), text_color=c(TEXT))
    for os_name in ("macOS", "Windows", "Linux"):
        if os_name in t["CTkFont"]:
            t["CTkFont"][os_name]["family"] = UI_FONT
