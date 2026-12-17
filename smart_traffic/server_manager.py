"""Starts and stops the built-in cloud server (cloud_server.py) as a separate process,
so frames really travel over the network to another program, like a real cloud."""

import os
import subprocess
import sys
import time

from .cloud_client import CloudError, health
from .config import app_data_dir, model_path

_proc = None


def log_path():
    return os.path.join(app_data_dir(), "cloud_server.log")


def _python(console):
    exe = sys.executable
    if os.name == "nt":
        folder = os.path.dirname(exe)
        console_exe = os.path.join(folder, "python.exe")
        windowless = os.path.join(folder, "pythonw.exe")
        if console and os.path.exists(console_exe):
            return console_exe
        if not console and os.path.exists(windowless):
            return windowless
    return exe


def is_running(port, timeout=1.5):
    try:
        health(f"http://127.0.0.1:{int(port)}", timeout=timeout)
        return True
    except CloudError:
        return False


def start(port=8765, console=False, key="", wait=25.0):
    """Start the server (or reuse one already running). Returns the health dict."""
    global _proc
    base = f"http://127.0.0.1:{int(port)}"
    try:
        return health(base, timeout=1.5)
    except CloudError:
        pass
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cloud_server.py")
    args = [_python(console), script, "--host", "127.0.0.1", "--port", str(int(port)),
            "--weights", model_path("Fast"), "--log", log_path()]
    if key:
        args += ["--key", key]
    kw = {"cwd": app_data_dir(), "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = (subprocess.CREATE_NEW_CONSOLE if console
                               else subprocess.CREATE_NO_WINDOW)
    else:
        kw["stdout"] = subprocess.DEVNULL
        kw["stderr"] = subprocess.DEVNULL
    _proc = subprocess.Popen(args, **kw)
    end = time.time() + wait
    while time.time() < end:
        if _proc.poll() is not None:
            raise CloudError("The cloud server closed straight away - port "
                             f"{port} may be used by another program. Try another port.")
        try:
            return health(base, timeout=1.0)
        except CloudError:
            time.sleep(0.4)
    raise CloudError("The cloud server is taking too long to start.")


def stop():
    global _proc
    if _proc is not None and _proc.poll() is None:
        _proc.terminate()
        try:
            _proc.wait(timeout=4)
        except Exception:
            _proc.kill()
    _proc = None


def owned():
    """True if this app started the server that is running now."""
    return _proc is not None and _proc.poll() is None


def read_log(max_lines=200):
    try:
        with open(log_path(), encoding="utf-8", errors="replace") as f:
            return f.readlines()[-max_lines:]
    except OSError:
        return []
