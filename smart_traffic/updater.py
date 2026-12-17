"""Updates from GitHub Releases.

Two kinds of update:
  * Patch  - a small "SmartTrafficMonitor-Update-vX.Y.Z.zip" with only the app code.
             Installed into %LOCALAPPDATA%\\SmartTrafficMonitor\\app_pending; the launcher
             (SmartTrafficMonitor.exe) switches to it on the next start. No admin needed.
  * Full   - a new "SmartTrafficMonitor-Setup-*.exe" (needed when the bundled Python or
             AI libraries change). Downloaded and started; settings and results are kept.

A patch is only used if its "min_runtime" fits the installed runtime (RUNTIME_VERSION).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from . import __version__

REPO = "hamzathecarter/smart-traffic-monitor"
API = f"https://api.github.com/repos/{REPO}/releases"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
RUNTIME_VERSION = 1          # bump when the bundled Python/libraries change


def parse_version(text):
    nums = re.findall(r"\d+", text or "")[:3]
    return tuple(int(n) for n in nums) + (0,) * (3 - len(nums))


def install_dir():
    """Folder of the installed app (with SmartTrafficMonitor.exe), or None from source."""
    runtime = os.path.dirname(sys.executable)
    root = os.path.dirname(runtime)
    if os.name == "nt" and os.path.exists(os.path.join(root, "SmartTrafficMonitor.exe")):
        return root
    return None


def user_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "SmartTrafficMonitor")
    os.makedirs(path, exist_ok=True)
    return path


def installed_runtime():
    root = install_dir()
    if not root:
        return RUNTIME_VERSION
    try:
        with open(os.path.join(root, "runtime", "RUNTIME_VERSION"), encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return 1


def _get(url, timeout=10):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": f"SmartTrafficMonitor/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _release_info(rel):
    tag = rel.get("tag_name", "")
    assets = {a["name"]: a for a in rel.get("assets", [])}
    patch = next((a for n, a in assets.items()
                  if n.lower().startswith("smarttrafficmonitor-update") and n.endswith(".zip")), None)
    setup = next((a for n, a in assets.items()
                  if n.lower().startswith("smarttrafficmonitor-setup") and n.endswith(".exe")), None)
    return {
        "version": tag.lstrip("vV"),
        "name": rel.get("name") or tag,
        "notes": (rel.get("body") or "").strip()[:3000],
        "page": rel.get("html_url", RELEASES_PAGE),
        "published": (rel.get("published_at") or "")[:10],
        "prerelease": bool(rel.get("prerelease")),
        "patch_url": patch["browser_download_url"] if patch else None,
        "patch_size": patch["size"] if patch else 0,
        "setup_url": setup["browser_download_url"] if setup else None,
        "setup_size": setup["size"] if setup else 0,
        "newer": parse_version(tag) > parse_version(__version__),
    }


def latest():
    """Info about the newest published release (newer or not). Raises on network errors."""
    releases = _get(API + "?per_page=10")
    rels = [r for r in releases if not r.get("draft")]
    if not rels:
        return None
    rels.sort(key=lambda r: parse_version(r.get("tag_name", "")), reverse=True)
    return _release_info(rels[0])


def check():
    """Return info about a newer release, or None if up to date. Raises on network errors."""
    info = latest()
    return info if info and info["newer"] else None


def _download(url, dest, progress=None):
    req = urllib.request.Request(url, headers={"User-Agent": f"SmartTrafficMonitor/{__version__}"})
    with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    return dest


def install_patch(info, progress=None):
    """Download and stage a patch. Returns True if staged (restart to apply)."""
    tmp = tempfile.mkdtemp(prefix="stm_update_")
    try:
        zpath = _download(info["patch_url"], os.path.join(tmp, "update.zip"), progress)
        with zipfile.ZipFile(zpath) as z:
            names = z.namelist()
            meta = json.loads(z.read("update.json")) if "update.json" in names else {}
            if int(meta.get("min_runtime", 1)) > installed_runtime():
                return False                 # needs the full installer instead
            if "app.py" not in names:
                raise ValueError("The update file is incomplete (app.py missing).")
            pending = os.path.join(user_dir(), "app_pending")
            shutil.rmtree(pending, ignore_errors=True)
            z.extractall(pending)
        # keep the AI model and extra libraries (vendor/) if the patch doesn't include them
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        model = os.path.join(pending, "yolov8n.pt")
        if not os.path.exists(model):
            src = os.path.join(here, "yolov8n.pt")
            if os.path.exists(src):
                shutil.copy2(src, model)
        models_new, models_old = os.path.join(pending, "models"), os.path.join(here, "models")
        if not os.path.isdir(models_new) and os.path.isdir(models_old):
            shutil.copytree(models_old, models_new)
        vendor_new = os.path.join(pending, "vendor")
        vendor_old = os.path.join(here, "vendor")
        if not os.path.isdir(vendor_new) and os.path.isdir(vendor_old):
            shutil.copytree(vendor_old, vendor_new)
        return True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_full_installer(info, progress=None):
    """Download the new Setup.exe and start it. The app should close afterwards."""
    dest = os.path.join(tempfile.gettempdir(), os.path.basename(info["setup_url"]))
    _download(info["setup_url"], dest, progress)
    if os.name == "nt":
        os.startfile(dest)
    return dest


def restart_app():
    root = install_dir()
    if root:
        subprocess.Popen([os.path.join(root, "SmartTrafficMonitor.exe")], close_fds=True)
    else:
        subprocess.Popen([sys.executable] + sys.argv, close_fds=True)
