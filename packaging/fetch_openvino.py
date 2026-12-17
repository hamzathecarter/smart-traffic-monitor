"""Download Intel OpenVINO for Windows (Python 3.12) into packaging/vendor/, trimmed to what
the app needs. make_update.py puts that folder into the update zip, so Intel GPU / NPU
support arrives with a normal update - no new installer.

    python packaging/fetch_openvino.py

Left out on purpose (to keep the update small):
  * the NPU "compiler-in-plugin" (100 MB) - Intel NPUs use the compiler in their driver
  * importers for ONNX / Paddle / GGUF / TF-Lite models (the app only loads its own models)
  * openvino_telemetry - so OpenVINO sends no usage statistics
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

VERSION = "2026.5.1"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "packaging", "vendor")
DROP = {"openvino_intel_npu_compiler.dll", "openvino_onnx_frontend.dll",
        "openvino_paddle_frontend.dll", "openvino_gguf_frontend.dll",
        "openvino_tensorflow_lite_frontend.dll"}

tmp = tempfile.mkdtemp()
subprocess.check_call([sys.executable, "-m", "pip", "download", f"openvino=={VERSION}",
                       "--only-binary=:all:", "--platform", "win_amd64", "--python-version",
                       "3.12", "--no-deps", "-q", "-d", tmp])
wheel = glob.glob(os.path.join(tmp, "openvino-*.whl"))[0]
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT)
kept = 0
with zipfile.ZipFile(wheel) as z:
    for info in z.infolist():
        name = info.filename
        base = name.rsplit("/", 1)[-1].lower()
        if base in DROP or base.endswith(".lib") or "/include/" in name or "/cmake/" in name:
            continue
        z.extract(info, OUT)
        kept += info.file_size
shutil.rmtree(tmp, ignore_errors=True)
print(f"OpenVINO {VERSION} ready in {OUT}  ({kept / 1e6:.0f} MB unpacked)")
