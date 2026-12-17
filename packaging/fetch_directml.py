"""Download ONNX Runtime with DirectML for Windows (Python 3.12) into packaging/vendor/.

DirectML runs the AI on any DirectX 12 graphics card: NVIDIA (GeForce / RTX), AMD (Radeon)
and Intel. make_update.py puts the vendor folder into the update zip, so GPU support
arrives with a normal update - no new installer and no 2 GB CUDA download.

    python packaging/fetch_directml.py

Left out on purpose: the model-conversion, quantization and transformer tools (not used).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

VERSION = "1.24.4"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "packaging", "vendor")
DROP_DIRS = {"tools", "transformers", "quantization", "datasets"}

tmp = tempfile.mkdtemp()
subprocess.check_call([sys.executable, "-m", "pip", "download", f"onnxruntime-directml=={VERSION}",
                       "--only-binary=:all:", "--platform", "win_amd64", "--python-version",
                       "3.12", "--no-deps", "-q", "-d", tmp])
wheel = [f for f in os.listdir(tmp) if f.endswith(".whl")][0]
os.makedirs(OUT, exist_ok=True)
for old in os.listdir(OUT):
    if old.startswith("onnxruntime"):
        shutil.rmtree(os.path.join(OUT, old), ignore_errors=True)
with zipfile.ZipFile(os.path.join(tmp, wheel)) as z:
    for name in z.namelist():
        parts = name.split("/")
        if parts[0] == "onnxruntime" and len(parts) > 2 and parts[1] in DROP_DIRS:
            continue
        z.extract(name, OUT)
shutil.rmtree(tmp, ignore_errors=True)
size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(os.path.join(OUT, "onnxruntime"))
           for f in fs)
print(f"ONNX Runtime DirectML {VERSION} -> {OUT} ({size / 1e6:.0f} MB unpacked)")
