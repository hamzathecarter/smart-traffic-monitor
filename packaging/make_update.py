"""Build the small update file for a new release.

    1. Change __version__ in smart_traffic/__init__.py (e.g. "0.3.1")
    2. python packaging/make_update.py
    3. Create a GitHub Release with tag v0.3.1 and attach the zip from packaging/
       (attach a new Setup .exe too if you changed requirements.txt)
"""
import json
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from smart_traffic import __version__            # noqa: E402
from smart_traffic.updater import RUNTIME_VERSION  # noqa: E402

# keep the Hugging Face copy of the cloud server identical to the app's one
import shutil  # noqa: E402
shutil.copy2(os.path.join(ROOT, "smart_traffic", "cloud_server.py"),
             os.path.join(ROOT, "hf_space", "cloud_server.py"))

out = os.path.join(ROOT, "packaging", f"SmartTrafficMonitor-Update-v{__version__}.zip")
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for name in ("app.py", "traffic.py"):
        z.write(os.path.join(ROOT, name), name)
    for folder in ("smart_traffic", "assets", "models"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, folder)):
            dn[:] = [d for d in dn if d != "__pycache__"]
            for f in fn:
                full = os.path.join(dp, f)
                z.write(full, os.path.relpath(full, ROOT))
    # Intel OpenVINO + DirectML for NVIDIA/AMD (run packaging/fetch_openvino.py and
    # packaging/fetch_directml.py first) -> "vendor/" in the app folder
    vendor = os.path.join(ROOT, "packaging", "vendor")
    if os.path.isdir(vendor):
        for dp, dn, fn in os.walk(vendor):
            dn[:] = [d for d in dn if d != "__pycache__"]
            for f in fn:
                full = os.path.join(dp, f)
                z.write(full, os.path.join("vendor", os.path.relpath(full, vendor)))
    else:
        print("Note: packaging/vendor not found - this update has no Intel OpenVINO. "
              "Run packaging/fetch_openvino.py to include it.")
    z.writestr("update.json", json.dumps({"version": __version__,
                                          "min_runtime": RUNTIME_VERSION}, indent=2))
print(f"Created {out}  ({os.path.getsize(out) / 1e6:.1f} MB)")
print(f"Upload it to a GitHub Release tagged v{__version__}.")
