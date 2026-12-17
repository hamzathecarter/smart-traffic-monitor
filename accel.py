"""Hardware acceleration: NVIDIA (CUDA), Intel GPU / NPU / CPU (OpenVINO), or plain CPU.

OpenVINO arrives with the app update (in the "vendor" folder). The first time it is used,
the YOLO model is converted to OpenVINO format once (about 20-40 s) and cached in the app
data folder. If anything fails, the app quietly falls back to normal CPU processing.
"""

import os
import shutil
import threading

from .config import MODEL_SIZES, app_data_dir, load_json, model_path, save_json

DEVICES = ["Auto", "CPU", "Intel GPU", "Intel NPU", "NVIDIA"]
_OV_NAMES = {"CPU": "cpu", "GPU": "xpu", "NPU": "npu"}     # OpenVINO -> ultralytics device
_LOCK = threading.Lock()
_probe = None
os.environ.setdefault("OPENVINO_TELEMETRY_DISABLE", "1")


def cuda_available():
    try:
        import torch
        return bool(torch.cuda.is_available())
    except Exception:
        return False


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


def hardware_summary():
    ov = openvino_devices()
    parts = []
    if cuda_available():
        try:
            import torch
            parts.append(f"NVIDIA: {torch.cuda.get_device_name(0)}")
        except Exception:
            parts.append("NVIDIA GPU")
    if "GPU" in ov:
        parts.append(f"Intel GPU: {ov['GPU']}")
    if "NPU" in ov:
        parts.append(f"Intel NPU: {ov['NPU']}")
    if "CPU" in ov:
        parts.append(f"CPU: {ov['CPU']} (OpenVINO)")
    elif not parts:
        parts.append("CPU only (OpenVINO not installed)")
    return "  ·  ".join(parts)


def best_saved():
    return (load_json("speed_test.json", {}) or {}).get("best")


def resolve(choice):
    """Turn the Settings choice into (engine, device, label).
    engine: 'torch' or 'openvino'; device: what ultralytics expects."""
    ov = openvino_devices()
    if choice == "GPU":                       # setting from v0.3/v0.4
        choice = "NVIDIA"
    if choice == "Auto":
        best = best_saved()
        if best and best != "Auto":
            choice = best
        elif cuda_available():
            choice = "NVIDIA"
        elif "GPU" in ov:
            choice = "Intel GPU"
        else:
            choice = "CPU"
    if choice == "NVIDIA":
        if cuda_available():
            return "torch", 0, "NVIDIA GPU"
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


def openvino_model(size="Fast", progress=None):
    """Path of the OpenVINO version of a model, converting it once if needed."""
    stem = os.path.splitext(MODEL_SIZES.get(size, "yolov8n.pt"))[0]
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
        src = model_path(size)
        local = os.path.join(cache, os.path.basename(src))
        if os.path.exists(src) and not os.path.exists(local):
            shutil.copy2(src, local)            # export writes next to the .pt file
        from ultralytics import YOLO
        exported = YOLO(local if os.path.exists(local) else src).export(
            format="openvino", imgsz=960, dynamic=True, verbose=False)
        if os.path.abspath(str(exported)) != os.path.abspath(out) and os.path.isdir(str(exported)):
            shutil.rmtree(out, ignore_errors=True)
            shutil.move(str(exported), out)
        return out


def speed_test(frame, imgsz=640, size="Fast", progress=None, rounds=12):
    """Time every available engine on one frame. Returns [(choice, ms or None, label)]."""
    import time
    from ultralytics import YOLO
    ov = openvino_devices()
    options = ["CPU"]
    if "GPU" in ov:
        options.append("Intel GPU")
    if "NPU" in ov:
        options.append("Intel NPU")
    if cuda_available():
        options.append("NVIDIA")
    results = []
    plain = YOLO(model_path(size))
    for opt in ["CPU (plain)"] + options:
        try:
            if progress:
                progress(f"Testing {opt}...")
            if opt == "CPU (plain)":
                m, dev, label = plain, "cpu", "CPU without OpenVINO"
            else:
                engine, dev, label = resolve(opt)
                m = YOLO(openvino_model(size, progress), task="detect") if engine == "openvino" else plain
            m.predict(frame, imgsz=imgsz, device=dev, verbose=False)       # warm-up / compile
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
