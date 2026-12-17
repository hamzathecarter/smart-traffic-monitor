"""Smart Traffic Monitor - edge AI traffic analysis for video files and live CCTV."""

__version__ = "1.0.0-beta"
__author__ = "Muhammad Hamza"
APP_NAME = "Smart Traffic Monitor"

LINKS = {
    "GitHub": "https://github.com/hamzathecarter",
    "LinkedIn": "https://www.linkedin.com/in/muhammad-hamza-5b5794400",
    "Instagram": "https://www.instagram.com/hamzaathecarter",
}
FEEDBACK_EMAIL = "hamzathecarter@gmail.com"


def disable_tracking():
    """Turn off the anonymous usage statistics that the YOLO library sends to Google
    Analytics by default, so the app sends nothing anywhere unless the user asks."""
    import os
    import sys
    os.environ.setdefault("OPENVINO_TELEMETRY_DISABLE", "1")
    sys.modules.setdefault("openvino_telemetry", None)      # blocks OpenVINO's analytics
    try:
        from ultralytics.utils import SETTINGS
        if SETTINGS.get("sync", True):
            SETTINGS.update({"sync": False})
        from ultralytics.utils import events as _ev
        _ev.events.enabled = False
    except Exception:
        pass
