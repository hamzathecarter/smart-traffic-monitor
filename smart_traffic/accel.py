"""Hardware acceleration.

Engines, best first:
  * DirectML (ONNX Runtime) - any DirectX 12 graphics card: NVIDIA GeForce/RTX, AMD Radeon.
  * OpenVINO                - Intel GPU / NPU / CPU.
  * plain CPU (PyTorch)     - always works.

Both GPU libraries arrive with the app update (the "vendor" folder) together with ready-made
ONNX models (the "models" folder). If anything fails the app quietly falls back to the CPU.
"""

import os
import shutil
import subprocess
import threading

from .config import app_data_dir, load_json, model_file, model_path, resource_path, save_json

DEVICES = ["Auto", "CPU", "Intel GPU", "Intel NPU", "NVIDIA GPU", "AMD GPU"]
_OV_NAMES = {"CPU": "cpu", "GPU": "xpu", "NPU": "npu"}     # OpenVINO -> ultralytics device
_LOCK = threading.Lock()
_probe = None
_gpus = None
_dml = None
_patched = False
os.environ.setdefault("OPENVINO_TELEMETRY_DISABLE", "1")


# ----------------------------------------------------------------- probing --
def graphics_cards():
    """Names of the graphics cards in this PC (Windows), e.g. ['NVIDIA GeForce RTX 3060', ...]."""
    global _gpus
    if _gpus is not None:
        return _gpus
    names = []
    if os.name == "nt":
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"],
                capture_output=True, text=True, timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            names = [n.strip() for n in out.stdout.splitlines() if n.strip()]
        except Exception:
            names = []
    _gpus = names
    return names


def gpu_named(*words):
    for n in graphics_cards():
        low = n.lower()
        if any(w in low for w in words):
            return n
    return None


def nvidia_card():
    return gpu_named("nvidia", "geforce", "rtx", "quadro")


def amd_card():
    return gpu_named("amd", "radeon")


def cuda_available():
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def directml_available():
    """True if ONNX Runtime with DirectML is installed (Windows, from the update)."""
    global _dml
    if _dml is not None:
        return _dml
    try:
        import onnxruntime as ort
        _dml = "DmlExecutionProvider" in ort.get_available_providers()
    except Exception:
        _dml = False
    return _dml


def openvino_devices():
    """{'CPU': 'Intel Core i5...', 'GPU': 'Intel Iris Xe...', 'NPU': ...} or {} if unavailable."""
    global _probe
    if _probe is not None:
        return _probe
    try:
        import openvino as ov
        core = ov.Core()
        found = {}
        for d in core.available_devices:
            kind = d.split(".")[0]
            if kind in _OV_NAMES and kind not in found:
                try:
                    found[kind] = str(core.get_property(d, "FULL_DEVICE_NAME"))
                except Exception:
                    found[kind] = d
        _probe = found
    except Exception:
        _probe = {}
    return _probe


def available():
    """Choices that can actually run on this PC (besides Auto)."""
    ov = openvino_devices()
    out = ["CPU"]
    if "GPU" in ov:
        out.append("Intel GPU")
    if "NPU" in ov:
        out.append("Intel NPU")
    if (directml_available() and nvidia_card()) or cuda_available():
        out.append("NVIDIA GPU")
    if directml_available() and amd_card():
        out.append("AMD GPU")
    return out


def hardware_summary():
    ov = openvino_devices()
    parts = []
    nv, amd = nvidia_card(), amd_card()
    if nv:
        parts.append(f"{nv}" + ("" if directml_available() or cuda_available() else " (needs update)"))
    if amd:
        parts.append(f"{amd}" + ("" if directml_available() else " (needs update)"))
    if "GPU" in ov:
        parts.append(f"Intel GPU: {ov['GPU']}")
    if "NPU" in ov:
        parts.append(f"Intel NPU: {ov['NPU']}")
    if "CPU" in ov:
        parts.append(f"CPU: {ov['CPU']}")
    elif not parts:
        parts.append("CPU only")
    return "  ·  ".join(parts)


def best_saved():
    return (load_json("speed_test.json", {}) or {}).get("best")


# -------------------------------------------------------------- choosing --
def resolve(choice):
    """Turn the Settings choice into (engine, device, label).
    engine: 'torch', 'openvino' or 'dml'; device: what ultralytics expects."""
    ov = openvino_devices()
    if choice in ("GPU", "NVIDIA"):            # names used before v1.0
        choice = "NVIDIA GPU"
    if choice == "Auto":
        best = best_saved()
        if best in ("NVIDIA", "GPU"):
            best = "NVIDIA GPU"
        tested = {r[0] for r in (load_json("speed_test.json", {}) or {}).get("results", [])}
        if best in ("CPU", "Intel GPU", "Intel NPU") and (
                ("NVIDIA GPU" in available() and "NVIDIA GPU" not in tested) or
                ("AMD GPU" in available() and "AMD GPU" not in tested)):
            best = None          # old speed test from before graphics-card support: ignore it
        if best and best != "Auto" and best in available():
            choice = best
        elif "NVIDIA GPU" in available():
            choice = "NVIDIA GPU"
        elif "AMD GPU" in available():
            choice = "AMD GPU"
        elif "GPU" in ov:
            choice = "Intel GPU"
        else:
            choice = "CPU"
    if choice == "NVIDIA GPU":
        if cuda_available():
            return "torch", 0, "NVIDIA GPU (CUDA)"
        if directml_available() and nvidia_card():
            return "dml", "cpu", f"{nvidia_card()} (DirectML)"
        choice = "CPU"
    if choice == "AMD GPU":
        if directml_available() and amd_card():
            return "dml", "cpu", f"{amd_card()} (DirectML)"
        choice = "CPU"
    if choice == "Intel GPU":
        if "GPU" in ov:
            return "openvino", "xpu", "Intel GPU (OpenVINO)"
        choice = "CPU"
    if choice == "Intel NPU":
        if "NPU" in ov:
            return "openvino", "npu", "Intel NPU (OpenVINO)"
        choice = "CPU"
    if "CPU" in ov:
        return "openvino", "cpu", "CPU (OpenVINO)"
    return "torch", "cpu", "CPU"


# ------------------------------------------------------------- DirectML --
def _patch_onnxruntime():
    """Make the YOLO library run ONNX models on DirectML and stop it from trying to
    pip-install packages (the app already ships everything it needs)."""
    global _patched
    if _patched:
        return
    import onnxruntime as ort
    from ultralytics.nn.backends import onnx as ul_onnx

    ul_onnx.check_requirements = lambda *a, **k: True
    base = ort.InferenceSession

    class DmlSession(base):
        def __init__(self, path_or_bytes, sess_options=None, providers=None, **kw):
            if providers in (None, ["CPUExecutionProvider"]) and \
                    "DmlExecutionProvider" in ort.get_available_providers():
                sess_options = sess_options or ort.SessionOptions()
                sess_options.enable_mem_pattern = False          # required by DirectML
                sess_options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                tries = [[("DmlExecutionProvider", {"performance_preference": "high_performance",
                                                    "device_filter": "gpu"}), "CPUExecutionProvider"],
                         ["DmlExecutionProvider", "CPUExecutionProvider"]]
                for i, prov in enumerate(tries):      # options differ between versions
                    try:
                        super().__init__(path_or_bytes, sess_options, providers=prov, **kw)
                        return
                    except Exception:
                        if i == len(tries) - 1:
                            providers = ["CPUExecutionProvider"]
            super().__init__(path_or_bytes, sess_options, providers=providers, **kw)

    ort.InferenceSession = DmlSession
    _patched = True


def onnx_model(size="Fast", family="YOLOv8"):
    """Path of the ready-made ONNX model shipped with the update."""
    name = os.path.splitext(model_file(size, family))[0] + ".onnx"
    for cand in (resource_path(os.path.join("models", name)), resource_path(name),
                 os.path.join(app_data_dir(), "models", name)):
        if os.path.exists(cand):
            return cand
    raise FileNotFoundError(f"{name} is not installed (only the Fast models are included "
                            "for graphics cards)")


def dml_yolo(size="Fast", family="YOLOv8"):
    from . import disable_tracking
    disable_tracking()
    _patch_onnxruntime()
    from ultralytics import YOLO
    return YOLO(onnx_model(size, family), task="detect")


def dml_in_use(model):
    """True if the loaded model really runs on DirectML."""
    try:
        sess = model.predictor.model.backend.session
        return sess.get_providers()[0] == "DmlExecutionProvider"
    except Exception:
        try:
            return model.predictor.model.session.get_providers()[0] == "DmlExecutionProvider"
        except Exception:
            return None


# ------------------------------------------------------------- OpenVINO --
def openvino_model(size="Fast", progress=None, family="YOLOv8"):
    """Path of the OpenVINO version of a model, converting it once if needed."""
    stem = os.path.splitext(model_file(size, family))[0]
    cache = os.path.join(app_data_dir(), "models", "openvino")
    out = os.path.join(cache, f"{stem}_openvino_model")
    if os.path.exists(os.path.join(out, f"{stem}.xml")) and \
            os.path.exists(os.path.join(out, "metadata.yaml")):
        return out
    with _LOCK:
        if os.path.exists(os.path.join(out, f"{stem}.xml")):
            return out
        if progress:
            progress("Optimising the AI model for your hardware (one time only, ~30 s)...")
        os.makedirs(cache, exist_ok=True)
        src = model_path(size, family)
        local = os.path.join(cache, os.path.basename(src))
        if os.path.exists(src) and not os.path.exists(local):
            shutil.copy2(src, local)            # export writes next to the .pt file
        from . import disable_tracking
        disable_tracking()
        from ultralytics import YOLO
        exported = YOLO(local if os.path.exists(local) else src).export(
            format="openvino", imgsz=960, dynamic=True, verbose=False)
        if os.path.abspath(str(exported)) != os.path.abspath(out) and os.path.isdir(str(exported)):
            shutil.rmtree(out, ignore_errors=True)
            shutil.move(str(exported), out)
        return out


def load(choice, size="Fast", family="YOLOv8", progress=None):
    """Load the model on the chosen hardware. Returns (model, device, label, half)."""
    from . import disable_tracking
    disable_tracking()
    from ultralytics import YOLO
    engine, device, label = resolve(choice)
    if engine == "dml":
        try:
            return dml_yolo(size, family), "cpu", label, False
        except Exception as e:
            if progress:
                progress(f"Graphics card could not start ({type(e).__name__}) - using the CPU.")
            engine, device, label = resolve("CPU")
    if engine == "openvino":
        try:
            return YOLO(openvino_model(size, progress, family), task="detect"), device, label, False
        except Exception as e:
            if progress:
                progress(f"Intel acceleration failed ({type(e).__name__}) - using the normal CPU.")
            engine, device, label = "torch", "cpu", "CPU"
    return YOLO(model_path(size, family)), device, label, device == 0


def speed_test(frame, imgsz=640, size="Fast", progress=None, rounds=12, family="YOLOv8"):
    """Time every available engine on one frame. Returns [(choice, ms or None, label)]."""
    import time
    from . import disable_tracking
    disable_tracking()
    from ultralytics import YOLO
    results = []
    plain = YOLO(model_path(size, family))
    for opt in ["CPU (plain)"] + available():
        try:
            if progress:
                progress(f"Testing {opt}...")
            if opt == "CPU (plain)":
                m, dev, label = plain, "cpu", "CPU without OpenVINO"
            else:
                m, dev, label, _ = load(opt, size, family, progress)
            m.predict(frame, imgsz=imgsz, device=dev, verbose=False)       # warm-up / compile
            if opt in ("NVIDIA GPU", "AMD GPU") and dml_in_use(m) is False:
                raise RuntimeError("DirectML did not start")
            t = time.perf_counter()
            for _ in range(rounds):
                m.predict(frame, imgsz=imgsz, device=dev, verbose=False)
            results.append((opt, (time.perf_counter() - t) / rounds * 1000, label))
        except Exception as e:
            results.append((opt, None, f"{opt}: not working ({type(e).__name__})"))
    ok = [r for r in results if r[1] is not None and r[0] != "CPU (plain)"]
    if ok:
        best = min(ok, key=lambda r: r[1])[0]
        save_json("speed_test.json", {"best": best, "results": results, "imgsz": imgsz})
    return results
