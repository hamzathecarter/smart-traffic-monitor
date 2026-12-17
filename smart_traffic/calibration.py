"""Camera calibration: turn the slanted camera view into a top-down map of the road in metres.

The user clicks 4 points on the road that form a real rectangle (for example the corners of a
lane between two road markings) and types its real width (across the road) and length (along
the road). A perspective transform (homography) then converts any road point to metres.
"""

import cv2
import numpy as np

ORDER = ["near-left", "near-right", "far-right", "far-left"]


def valid(cal):
    pts = (cal or {}).get("points") or []
    return (len(pts) == 4 and float(cal.get("width_m", 0)) > 0
            and float(cal.get("length_m", 0)) > 0)


def homography(cal, w, h):
    """(H, cal) for a frame of w x h pixels, or (None, None) if not calibrated."""
    if not cal or not cal.get("enabled") or not valid(cal):
        return None, None
    src = np.float32([[x * w, y * h] for x, y in cal["points"]])
    if not cv2.isContourConvex(src.reshape(-1, 1, 2)):
        raise ValueError("the 4 points cross over - click them in order: near-left, "
                         "near-right, far-right, far-left")
    W, L = float(cal["width_m"]), float(cal["length_m"])
    dst = np.float32([[0, 0], [W, 0], [W, L], [0, L]])
    return cv2.getPerspectiveTransform(src, dst), {"width_m": W, "length_m": L}


def birds_eye(frame, cal, px_per_m=20, margin_m=None):
    """Top-down picture of the calibrated area (to check the calibration looks right)."""
    h, w = frame.shape[:2]
    H, c = homography(dict(cal, enabled=True), w, h)
    if H is None:
        return None
    W, L = c["width_m"], c["length_m"]
    m = margin_m if margin_m is not None else max(W, L) * 0.6
    S = np.array([[px_per_m, 0, m * px_per_m], [0, -px_per_m, (L + m) * px_per_m], [0, 0, 1]])
    size = (int((W + 2 * m) * px_per_m), int((L + 2 * m) * px_per_m))
    if size[0] * size[1] > 4e6:
        k = (4e6 / (size[0] * size[1])) ** 0.5
        S = np.diag([k, k, 1]) @ S
        size = (int(size[0] * k), int(size[1] * k))
    out = cv2.warpPerspective(frame, S @ H, size)
    p = (S @ np.array([[0, W, W, 0], [0, 0, L, L], [1, 1, 1, 1]])).T
    cv2.polylines(out, [p[:, :2].astype(np.int32).reshape(-1, 1, 2)], True, (10, 132, 255), 2)
    return out


def draw(frame, cal, color=(255, 132, 10)):
    """Draw the 4 points and the rectangle on a frame (preview)."""
    pts = (cal or {}).get("points") or []
    h, w = frame.shape[:2]
    k = max(w, h) / 1280
    p = [(int(x * w), int(y * h)) for x, y in pts]
    if len(p) >= 2:
        cv2.polylines(frame, [np.int32(p).reshape(-1, 1, 2)], len(p) == 4, color,
                      max(2, int(2 * k)), cv2.LINE_AA)
    for i, q in enumerate(p):
        cv2.circle(frame, q, max(6, int(7 * k)), color, -1, cv2.LINE_AA)
        cv2.putText(frame, str(i + 1), (q[0] + int(10 * k), q[1] - int(10 * k)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7 * k + 0.2, (255, 255, 255), max(1, int(2 * k)),
                    cv2.LINE_AA)
    return frame
