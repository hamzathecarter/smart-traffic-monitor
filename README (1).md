<div align="center">

<img src="assets/icon.png" width="96" alt="Smart Traffic Monitor">

# Smart Traffic Monitor

Count vehicles, measure their speed and run a traffic study from any traffic video or CCTV camera.

![Status](https://img.shields.io/badge/status-in%20development-f5b301)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Windows-desktop%20app-0078D6)

</div>

<p align="center">
  <img src="docs/demo.gif" height="420" alt="Demo">
  &nbsp;
  <img src="docs/screenshot_live.png" height="420" alt="App">
</p>

> ⚠️ **This project is still in development.** Some features are planned but not finished yet. See [Roadmap](#roadmap).

## About

I'm a civil engineering student. Traffic counts and speed studies are usually done by hand at the roadside, so I made a desktop app that does them automatically from video.

The app can run the AI on the computer or camera itself (**edge processing**), on a server (**cloud processing**), or both (**hybrid**), and it measures the real difference between them on your own video.

## Features

- Tracks **cars, motorcycles, buses, trucks and bicycles**
- Estimates each vehicle's **speed** and **direction**
- **Counting line**: click on the video to place it
- **Overspeed** and **wrong-way** alerts
- **Traffic study**: flow (veh/h), PCU/h, V/C ratio, Level of Service, speeds, density, and a classified count sheet
- Printable **report**, CSV files, charts and a heatmap
- Works with **video files, webcams and live CCTV (RTSP)**
- **Edge, Cloud or Hybrid processing**: the AI runs on this PC, or frames are uploaded to a real cloud server (built in, or free online on Hugging Face) with adjustable internet speed, delay and frame loss
- **Edge vs Cloud comparison** measured on your own video, plus a **city cost calculator** (USD / PKR)
- Built-in **result video player**, CPU / RAM / GPU / network meters, snapshots and one-click updates

## Screenshots

| Results | Traffic study |
|---|---|
| ![Results](docs/screenshot_results.png) | ![Study](docs/screenshot_study.png) |

## Requirements

- **Windows 10/11** (it also runs on macOS and Linux from source)
- **Python 3.10 or newer**: [python.org/downloads](https://www.python.org/downloads/) (tick **"Add Python to PATH"** when installing)

Python packages (installed automatically from `requirements.txt`):

| Package | Used for |
|---|---|
| `ultralytics` | YOLOv8 vehicle detection and tracking |
| `opencv-python` | Reading and writing video |
| `customtkinter` | The app window |
| `pillow` | Showing images in the app |
| `matplotlib` | Charts |
| `numpy` | Calculations |
| `lap` | Vehicle tracking |

The detection model (`yolov8n.pt`, 6 MB) downloads automatically the first time you run the app.

## Download (easiest)

1. Go to **[Releases](https://github.com/hamzathecarter/smart-traffic-monitor/releases)** and download **`SmartTrafficMonitor-Setup-v0.3.0-beta.exe`**.
2. Double-click it: **Next → I agree → choose a folder → Install → Finish**.
3. Open **Smart Traffic Monitor** from your Desktop or Start menu. To remove it, use *Settings → Apps* like any other program.

Everything is included (AI model, Python, Visual C++ runtime). Nothing else needs to be installed, and no internet is needed. If Windows shows *"Windows protected your PC"*, click **More info → Run anyway**: the app isn't code-signed yet.

## How to run from source

```bash
git clone https://github.com/hamzathecarter/smart-traffic-monitor.git
cd smart-traffic-monitor
pip install -r requirements.txt
python app.py
```

**Easier on Windows:** download the ZIP (green **Code** button → **Download ZIP**), unzip it, and double-click **`run_app.bat`**. It installs everything on the first run.

## How to test it

1. Open the app and click **Browse**. Choose any traffic video (`.mp4`).
2. Drag the yellow line (or click on the video) to set where vehicles are counted.
3. Press **Start**. You should see boxes, speeds and counters on the video.
4. When it finishes, the **Results** page opens. Click **Open full report**.

Quick test from the terminal (first 300 frames only):

```bash
python traffic.py your_video.mp4 --frames 300
```

Results are saved in a `results_<video name>_<date>` folder next to your video.

## Cloud server

The **Cloud** page can start a built-in server on your PC with one click. To run it really online for free, follow [`hf_space/README.md`](hf_space/README.md) (a Hugging Face Space, about 5 minutes), then paste its address in the app.

## Updates

The app checks GitHub for a new version when it starts (this can be turned off in Settings), and **Settings → Updates** shows the latest release and installs it on demand. Small updates install in seconds and only need a restart, with no reinstall.

## For developers

- **Releasing an update:** change `__version__` in `smart_traffic/__init__.py`, run `python packaging/make_update.py`, then create a GitHub Release with that tag (for example `v0.4.0`) and attach the zip it creates.
- **Feedback** goes to a Google Form set in `feedback_config.json` (the app reads it from this repo, so it can change without a new release).
- **Changed `requirements.txt`?** Also attach a new installer, and raise `RUNTIME_VERSION` in `smart_traffic/updater.py`.
- **The Windows installer** is built from `packaging/windows/` (NSIS). It bundles a portable Python, all packages, the Visual C++ runtime and the AI model.

## Project files

```
app.py              the desktop app (start here)
traffic.py          command-line version
smart_traffic/      the main code (tracking, traffic study, reports, cloud, app pages)
hf_space/           free online cloud server (Hugging Face Space)
assets/             app icon
docs/               screenshots
requirements.txt    list of packages
run_app.bat         start the app on Windows (from source)
packaging/windows/  Windows installer files
```

## Roadmap

| Status | Feature |
|---|---|
| ✅ Done | Vehicle tracking, speed, direction, counting, alerts |
| ✅ Done | Traffic study (PCU, V/C, Level of Service) and reports |
| ✅ Done | Video files, webcams and CCTV streams |
| ✅ Done | Cloud & hybrid processing, measured Edge vs Cloud comparison, cost calculator |
| 🔜 Planned | City dashboard combining data from many cameras |
| 🔜 Planned | Instant violation alerts to traffic police |
| 🔜 Planned | Stolen vehicle detection with number plate reading |
| 🔜 Planned | Smart traffic signal timing |

## Notes

- Speeds are **estimates** based on typical vehicle sizes.
- For a proper traffic study, record **at least 15 minutes** of video.
- Local vehicles like rickshaws may be labelled as the closest vehicle type.

## Author

**Muhammad Hamza**, Civil Engineering student, NUST Balochistan Campus
[LinkedIn](https://www.linkedin.com/in/muhammad-hamza-5b5794400) · [Instagram](https://www.instagram.com/hamzaathecarter) · [GitHub](https://github.com/hamzathecarter)

Feedback is welcome: use the **Feedback** page in the app, or open an issue here.

## License

© 2026 Muhammad Hamza (hamzathecarter). The source code is licensed under [AGPL-3.0](LICENSE), as required by the Ultralytics YOLOv8 library it uses. The name and logo "Smart Traffic Monitor" are reserved. For commercial use, support or custom versions, contact **hamzathecarter@gmail.com**. See the [Terms of Use](packaging/windows/terms.txt).
