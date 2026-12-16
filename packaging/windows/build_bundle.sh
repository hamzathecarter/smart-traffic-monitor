#!/usr/bin/env bash
# Builds the Windows installer (SmartTrafficMonitor-Setup-vX.Y.Z-beta.exe).
# Runs on Linux or WSL. Needs: python3.12, pip, curl, nsis (makensis).
set -euo pipefail
cd "$(dirname "$0")"
REPO="$(cd ../.. && pwd)"
STAGE="$(pwd)/../stage/SmartTrafficMonitor"
rm -rf "$STAGE" && mkdir -p "$STAGE"

# 1. Portable Windows Python 3.12 (python-build-standalone)
curl -sL -o /tmp/py.tar.gz "https://github.com/astral-sh/python-build-standalone/releases/download/20241016/cpython-3.12.7+20241016-x86_64-pc-windows-msvc-install_only.tar.gz"
tar -xzf /tmp/py.tar.gz -C "$STAGE" && mv "$STAGE/python" "$STAGE/runtime"
rm -rf "$STAGE"/runtime/{include,libs,Lib/test,Lib/idlelib,Lib/ensurepip} "$STAGE"/runtime/*.pdb

# 2. Windows packages (torch and ultralytics without deps: pip evaluates their
#    Linux-only markers on the build machine)
SP="$STAGE/runtime/Lib/site-packages"
OPTS="-q --target $SP --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312 --only-binary=:all: --upgrade"
pip install $OPTS --no-deps torch==2.15.0 torchvision==0.29.2 ultralytics==8.4.240 ultralytics-thop==2.2.5 ultralytics-platform==0.2.9
pip install $OPTS filelock fsspec jinja2 networkx setuptools sympy typing-extensions numpy pillow \
    matplotlib nvidia-ml-py opencv-python polars psutil requests httpx2 customtkinter lap msvc-runtime pyyaml
cp "$SP"/*.dll "$STAGE/runtime/"                  # Visual C++ runtime next to python.exe
echo 1 > "$STAGE/runtime/RUNTIME_VERSION"         # must match RUNTIME_VERSION in updater.py
rm -rf "$SP"/{bin,Scripts,pip,pip-*.dist-info}

# 3. The app + model
mkdir -p "$STAGE/app"
cp -r "$REPO"/{app.py,traffic.py,smart_traffic,assets} "$STAGE/app/"
[ -f "$REPO/yolov8n.pt" ] || python3 -c "from ultralytics import YOLO; YOLO('$REPO/yolov8n.pt')"
cp "$REPO/yolov8n.pt" "$STAGE/app/" && cp "$REPO/LICENSE" "$STAGE/LICENSE.txt"
python3.12 -m compileall -q -j 2 --invalidation-mode unchecked-hash "$STAGE/runtime/Lib" "$STAGE/app" || true

# 4. Launcher + installer
cp "$REPO/assets/icon.ico" .
makensis -V2 launcher.nsi
makensis -V2 setup.nsi
echo "Done: $(ls SmartTrafficMonitor-Setup-*.exe)"
