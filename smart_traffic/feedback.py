"""Send in-app feedback to the developer.

Messages go to a Google Form (free, no keys in the app). Every answer lands in the
form's Responses tab / Google Sheet, and Google can email the developer for each one.

Where to send is read from feedback_config.json in the GitHub repo (cached), so the
form can be changed later without releasing a new version:
    {"provider": "google_form", "url": ".../formResponse", "fields": {"Type": "entry.1", ...}}
If sending fails (offline), the feedback is kept in an outbox and retried later.
"""

import json
import platform
import time
import urllib.error
import urllib.parse
import urllib.request

from . import APP_NAME, FEEDBACK_EMAIL, __version__
from .config import load_json, save_json

OUTBOX = "feedback_outbox.json"
REMOTE_CONFIG = ("https://raw.githubusercontent.com/hamzathecarter/smart-traffic-monitor/"
                 "main/feedback_config.json")
DEFAULT_CONFIG = {
    "provider": "google_form",
    "url": "https://docs.google.com/forms/d/e/"
           "1FAIpQLSfRpLQ-BPXbaivftmZkptw31BS-ECwhq89fdmQzZ2rYzQyvWQ/formResponse",
    "fields": {
        "Type": "entry.1643022009",
        "Rating": "entry.775109275",
        "Name": "entry.926459141",
        "Email": "entry.1824050974",
        "Message": "entry.94996215",
        "System": "entry.158976351",
    },
}
UA = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) SmartTrafficMonitor/{__version__}"


def build_message(kind, rating, message, name="", email="", include_system=True):
    system = f"App {__version__}"
    if include_system:
        system += (f" | {platform.system()} {platform.release()} ({platform.machine()})"
                   f" | Python {platform.python_version()}")
    return {
        "Type": kind,
        "Rating": f"{rating}/5",
        "Name": name.strip() or "Anonymous",
        "Email": email.strip() or "-",
        "Message": message.strip(),
        "System": system + " | sent " + time.strftime("%Y-%m-%d %H:%M"),
    }


def _normalise(data):
    """Accept messages saved by older versions (FormSubmit format)."""
    if "Email" in data:
        return data
    return {"Type": data.get("Type", "-"), "Rating": data.get("Rating", "-"),
            "Name": data.get("Name", "Anonymous"), "Email": data.get("Reply-to email", "-"),
            "Message": data.get("Message", ""),
            "System": f"{data.get('System', '')} | App {data.get('App version', '?')}"}


def config():
    """Latest feedback settings: GitHub repo -> cached copy -> built-in default."""
    try:
        req = urllib.request.Request(REMOTE_CONFIG, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=6) as r:
            cfg = json.loads(r.read().decode())
        if cfg.get("url") and cfg.get("fields"):
            save_json("feedback_config_cache.json", cfg)
            return cfg
    except Exception:
        pass
    cached = load_json("feedback_config_cache.json")
    if cached and cached.get("url") and cached.get("fields"):
        return cached
    return DEFAULT_CONFIG


def _post(data, cfg=None, timeout=15):
    cfg = cfg or config()
    data = _normalise(data)
    form = {cfg["fields"][k]: str(v) for k, v in data.items() if k in cfg["fields"]}
    body = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(cfg["url"], data=body, method="POST", headers={
        "Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            final = r.geturl()
            r.read()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError("the form only accepts signed-in users - turn off "
                               "'Restrict to users' / sign-in in the form settings")
        raise RuntimeError(f"HTTP {e.code}")
    if "accounts.google.com" in final or "ServiceLogin" in final:
        raise RuntimeError("the form asks people to sign in - turn that off in its settings")
    return True


def send(data):
    """Send now; on failure keep it in the outbox. Returns (ok, message)."""
    try:
        _post(data)
        flush_outbox()
        return True, "Thanks! Your feedback was sent to the developer."
    except Exception as e:
        box = load_json(OUTBOX, []) or []
        box.append(data)
        save_json(OUTBOX, box[-50:])
        return False, (f"Couldn't send right now ({str(e)[:90]}). Saved - it will be sent "
                       "automatically next time the app starts.")


def flush_outbox():
    box = load_json(OUTBOX, []) or []
    if not box:
        return 0
    cfg = config()
    left = []
    for item in box:
        try:
            _post(item, cfg)
        except Exception:
            left.append(item)
    save_json(OUTBOX, left)
    return len(box) - len(left)


def mailto_link(data):
    data = _normalise(data)
    subject = f"{APP_NAME} feedback: {data['Type']} ({data['Rating']})"
    body = "\n".join(f"{k}: {v}" for k, v in data.items())
    return (f"mailto:{FEEDBACK_EMAIL}?subject={urllib.parse.quote(subject)}"
            f"&body={urllib.parse.quote(body)}")


def github_issue_link(data):
    data = _normalise(data)
    title = f"[{data['Type']}] {data['Message'][:60]}"
    body = "\n".join(f"**{k}:** {v}" for k, v in data.items())
    return ("https://github.com/hamzathecarter/smart-traffic-monitor/issues/new?"
            + urllib.parse.urlencode({"title": title, "body": body}))
