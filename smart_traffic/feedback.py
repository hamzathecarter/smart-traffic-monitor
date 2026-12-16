"""Send in-app feedback to the developer's email.

Uses FormSubmit (https://formsubmit.co), a free form-to-email service, so no
password or server is stored in the app. The first message ever sent triggers a
one-time "Activate form" email to the developer, who clicks it once.
If sending fails (offline), the feedback is kept in an outbox and retried later.
"""

import json
import platform
import time
import urllib.parse
import urllib.request

from . import APP_NAME, FEEDBACK_EMAIL, __version__
from .config import load_json, save_json

ENDPOINT = "https://formsubmit.co/ajax/" + FEEDBACK_EMAIL
OUTBOX = "feedback_outbox.json"


def build_message(kind, rating, message, name="", email="", include_system=True):
    data = {
        "_subject": f"{APP_NAME} feedback: {kind} ({rating}/5)",
        "_template": "table",
        "_captcha": "false",
        "Type": kind,
        "Rating": f"{rating}/5",
        "Message": message.strip(),
        "Name": name.strip() or "Anonymous",
        "Reply-to email": email.strip() or "-",
        "App version": __version__,
        "Sent": time.strftime("%Y-%m-%d %H:%M"),
    }
    if email.strip():
        data["_replyto"] = email.strip()
    if include_system:
        data["System"] = f"{platform.system()} {platform.release()} | Python {platform.python_version()}"
    return data


def _post(data, timeout=15):
    body = json.dumps(data).encode()
    req = urllib.request.Request(ENDPOINT, data=body, method="POST", headers={
        "Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": f"SmartTrafficMonitor/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        reply = json.loads(r.read().decode() or "{}")
    if str(reply.get("success", "true")).lower() == "false":
        raise RuntimeError(reply.get("message", "Rejected by the email service"))
    return reply


def send(data):
    """Send now; on failure keep it in the outbox. Returns (ok, message)."""
    try:
        _post(data)
        flush_outbox()
        return True, "Thanks! Your feedback was sent."
    except Exception as e:
        box = load_json(OUTBOX, []) or []
        box.append(data)
        save_json(OUTBOX, box[-50:])
        return False, f"Couldn't send right now ({type(e).__name__}). Saved - it will be " \
                      "sent automatically next time you're online."


def flush_outbox():
    box = load_json(OUTBOX, []) or []
    if not box:
        return 0
    left = []
    for item in box:
        try:
            _post(item)
        except Exception:
            left.append(item)
    save_json(OUTBOX, left)
    return len(box) - len(left)


def mailto_link(data):
    body = "\n".join(f"{k}: {v}" for k, v in data.items() if not k.startswith("_"))
    return (f"mailto:{FEEDBACK_EMAIL}?subject={urllib.parse.quote(data['_subject'])}"
            f"&body={urllib.parse.quote(body)}")
