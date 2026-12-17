"""Name the colour of a vehicle from the pixels inside its box.

Fast and simple: no extra AI model. It looks at the middle of the box (the body, not the
road or the windows) and decides between grey shades and real colours. Shade, night and
distance make silver / grey / white hard to tell apart, so treat it as a good guess.
"""

import cv2
import numpy as np

COLOR_SWATCH = {           # BGR, for drawing and charts
    "white": (235, 235, 235), "silver": (192, 192, 192), "grey": (128, 128, 128),
    "black": (30, 30, 30), "red": (40, 40, 210), "orange": (30, 140, 245),
    "yellow": (40, 210, 235), "green": (60, 160, 60), "blue": (200, 110, 40),
    "brown": (40, 80, 130), "purple": (150, 60, 130),
}


def vehicle_color(frame, box):
    """Colour name for the vehicle in box (x1, y1, x2, y2), or None if too small."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    if w < 24 or h < 24:
        return None
    # body area: middle of the box, below the windscreen, above the road
    cx1, cx2 = x1 + int(0.22 * w), x2 - int(0.22 * w)
    cy1, cy2 = y1 + int(0.40 * h), y2 - int(0.18 * h)
    crop = frame[max(cy1, 0):max(cy2, 0), max(cx1, 0):max(cx2, 0)]
    if crop.size < 300:
        return None
    if crop.shape[0] * crop.shape[1] > 6000:          # speed: a small copy is enough
        crop = cv2.resize(crop, (60, 60), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    hch, s, v = hsv[:, 0].astype(int), hsv[:, 1].astype(int), hsv[:, 2].astype(int)
    vivid = (s > 80) & (v > 60)
    if vivid.mean() > 0.30:
        hue = int(np.median(hch[vivid]))
        val = int(np.median(v[vivid]))
        if hue < 9 or hue >= 165:
            return "red"
        if hue < 22:
            return "brown" if val < 130 else "orange"
        if hue < 35:
            return "yellow"
        if hue < 85:
            return "green"
        if hue < 130:
            return "blue"
        return "purple"
    val, sat = float(np.median(v)), float(np.median(s))
    if val > 185 and sat < 45:
        return "white"
    if val > 135:
        return "silver"
    if val > 70:
        return "grey"
    return "black"
