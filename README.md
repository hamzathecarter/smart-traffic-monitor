<div align="center">

<img src="assets/icon.png" width="96" alt="Smart Traffic Monitor">

# Smart Traffic Monitor

**Point it at a road. It counts every vehicle, clocks its speed, and writes the traffic study for you.**
No clipboards. No tally counters. No standing in the sun for three hours.

![Status](https://img.shields.io/badge/status-beta%20·%20in%20development-f5b301)
![Version](https://img.shields.io/badge/version-0.4.1-f5b301)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Windows-desktop%20app-0078D6)
![AI](https://img.shields.io/badge/AI-YOLOv8%20%2B%20ByteTrack-38c487)

<img src="docs/demo.gif" height="420" alt="Demo"> &nbsp; <img src="docs/screenshot_live.png" height="420" alt="App">

</div>

> ⚠️ **Beta.** It works, but it's still being built. If something breaks, don't cry. Report it (see [Feedback](#-feedback)).

---

## 🤔 What is this?

I'm a civil engineering student. Traffic counts are usually done by a guy on a plastic chair with a clicker. This app does that job from **any traffic video, webcam or CCTV camera**, then hands you the numbers engineers actually need: **flow, PCU, V/C ratio and Level of Service.**

It can run the AI on your own PC (**Edge**), send the video to a server (**Cloud**), or do both (**Hybrid**). Then it **measures** which one is better instead of just guessing.

---

## ⚡ What it does

| | |
|---|---|
| 🚗 **Tracks vehicles** | Cars, motorcycles, buses, trucks, bicycles. Each one gets an ID and gets followed. |
| 🏎️ **Speed & direction** | Estimated km/h for every vehicle, plus which way it went. |
| 📏 **Counting line** | Click on the video to drop the line. That's it. That's the setup. |
| 🚨 **Alerts** | Overspeeding and wrong-way drivers get flagged. Instantly. Shamefully. |
| 📊 **Traffic study** | veh/h, PCU/h, V/C ratio, **Level of Service (A–F)**, speeds, density, classified count sheet. |
| 📄 **Reports** | Printable HTML report, CSV files, charts, heatmap. Your lab report basically writes itself. |
| ☁️ **Edge / Cloud / Hybrid** | Run the AI on your PC, on a real cloud server, or both. *(new in 0.4)* |
| ⇄ **Edge vs Cloud test** | Same video, both ways, real numbers: delay, data used, frames lost. *(new)* |
| 💸 **City cost calculator** | Monthly and 3-year cost for 100 cameras, in **USD or PKR**. *(new)* |
| 🎬 **Result video player** | Watch the processed video inside the app. No folder digging. *(new)* |
| 🚀 **Intel acceleration** | Runs on Intel GPU / NPU / CPU through OpenVINO. Way faster, zero setup. *(new in 0.4.1)* |
| 📹 **Any source** | Video files, webcams, live CCTV / RTSP streams. |

### New in v0.4: the cloud stuff
<img src="docs/v04_tour.gif" width="100%" alt="v0.4 tour">

| Cloud processing | City cost calculator |
|---|---|
| ![Cloud](docs/screenshot_cloud.png) | ![Cost](docs/screenshot_cost.png) |
| **Edge vs Cloud, explained** | **Result video player** |
| ![Edge vs Cloud](docs/screenshot_edge_vs_cloud.png) | ![Player](docs/screenshot_player.png) |

### The classics
| Results | Traffic study |
|---|---|
| ![Results](docs/screenshot_results.png) | ![Study](docs/screenshot_study.png) |

---

## ⬇️ Install it (2 minutes, zero brain cells required)

1. Go to **[Releases](https://github.com/hamzathecarter/smart-traffic-monitor/releases)**.
2. Download **`SmartTrafficMonitor-Setup-v0.3.0-beta.exe`** (under *v0.3.0-beta → Assets*).
3. Double-click it → **Next → I agree → Install → Finish.** Yes, you have to actually read "I agree". No, nobody reads it.
4. Open **Smart Traffic Monitor** from the Start menu.
5. Go to **Settings → Updates → Check for updates → Update now → Restart.** Now you're on the latest version.

✅ Python, the AI model and the Visual C++ runtime are all included. You don't install anything else. Don't go downloading random Python versions "just in case".

> 🛡️ **"Windows protected your PC"?** Click **More info → Run anyway.** The app isn't code-signed yet (that costs money, and I'm a student). It's not a virus. Relax.

**Need:** Windows 10/11 (64-bit) · 4 GB RAM (8 GB is nicer) · ~2 GB disk · internet only for updates and the cloud features.

---

## 🚀 Use it (seriously, it's 4 steps)

1. **Analyze** page → **Browse** → pick a traffic video (`.mp4`).
   *No video? Record one from a rooftop or footbridge with your phone. Landscape. Steady. Not your thumb.*
2. **Click on the video** where you want vehicles counted. A yellow line appears.
3. Press **▶ Start** (or **F5**). Watch the boxes go brrr.
4. Done? The **Results** page opens. Hit **▶ Check your result video** or **Full report**.

**Shortcuts for the impatient:** `Ctrl+O` open · `F5` start · `Space` pause · `Esc` stop & save · `Ctrl+1…7` switch pages.

Results land in a `results_<video>_<date>` folder next to your video.

---

## ☁️ The cloud part (Edge vs Cloud, for real)

| Mode | What happens | Use it when |
|---|---|---|
| **Edge** | AI runs on your PC. Only tiny JSON numbers would ever leave. | Always. It's fast, free and private. |
| **Cloud** | Every frame gets uploaded to a server, which runs the AI. | You want to see why cities don't do this. |
| **Hybrid** | AI on your PC + live JSON summaries sent to the cloud. | Real smart-city setup. Our recommendation. |

**Try it:**
1. **Cloud** page → **Start server** (it runs a real server on your PC, no account needed).
2. Load a video on Analyze, come back, press **⇄ Compare Edge vs Cloud**.
3. Mess with **upload speed, delay and packet loss**, or smash **✂ Cut the internet for 10 s** mid-run and watch the cloud go blind while edge keeps counting. Very satisfying.

**Want a real online server (free)?** Follow [`hf_space/README.md`](hf_space/README.md). It's a Hugging Face Space, takes 5 minutes, then you paste its link in the app under **Online**.

---

## 🔄 Updates

The app checks GitHub when it starts. You can also go to **Settings → Updates → Check for updates**. Small updates install in seconds with **no reinstall**. Click, restart, done. Stop downloading the installer again.

---

## 🧯 Something broke? Fix it here first

| Problem | Fix |
|---|---|
| **"Windows protected your PC"** | **More info → Run anyway.** Covered above. Keep up. |
| **App is slow / laggy** | Settings → **Detail level 640**, and **Process every 2**. Your laptop is not a NASA computer. |
| **Far-away cars not detected** | Settings → **Detail level 960 or 1280.** Slower, but it sees further. |
| **"Could not open video file"** | Check the file actually plays in a normal player. Weird formats → convert to `.mp4`. |
| **GPU not used** | Settings → **Processor** → **Test speed**. Intel GPUs/NPUs and CPUs run through **Intel OpenVINO** (since v0.4.1). NVIDIA support is coming. Old Intel drivers? Update them from Intel's site. |
| **Cloud server won't start** | Port busy. Settings → **Built-in server port** → try `8790`. |
| **"NMS time limit" message** | Harmless. Your PC was busy for a moment. Results are fine. Breathe. |
| **Missing DLL / VC++ error** | The error window has a download link for the Microsoft Visual C++ runtime. Install it, restart. |
| **Speeds look wrong** | They're estimates. Settings → **Speed calibration**: if a 30 km/h car shows 20, set ×1.5. |
| **Still broken** | Use the in-app **Feedback** page, or [open an issue](https://github.com/hamzathecarter/smart-traffic-monitor/issues). Include a screenshot. "It doesn't work" is not a bug report. |

---

## 🧑‍💻 Run from source (for nerds)

```bash
git clone https://github.com/hamzathecarter/smart-traffic-monitor.git
cd smart-traffic-monitor
pip install -r requirements.txt
python app.py
```

**Lazy Windows way:** green **Code** button → **Download ZIP** → unzip → double-click **`run_app.bat`**. It installs everything the first time.

Command-line version (first 300 frames):
```bash
python traffic.py your_video.mp4 --frames 300
```

Needs **Python 3.10+**. Tick **"Add Python to PATH"** when installing it, or enjoy the errors.

| Package | Job |
|---|---|
| `ultralytics` | YOLOv8 detection + ByteTrack tracking |
| `opencv-python` | Reading and writing video |
| `customtkinter` | The app window |
| `pillow`, `matplotlib`, `numpy` | Images, charts, maths |
| `lap` | Tracking maths |

The AI model (`yolov8n.pt`, 6 MB) downloads itself on first run.

---

## 🛠️ For developers

- **Release an update:** bump `__version__` in `smart_traffic/__init__.py` → run `python packaging/make_update.py` → create a GitHub Release (tag like `v0.4.0-beta`) → attach the zip it makes. Users update in one click.
- **Changed `requirements.txt`?** Then you also need a new installer, and raise `RUNTIME_VERSION` in `smart_traffic/updater.py`.
- **Feedback** goes to a Google Form set in `feedback_config.json`. The app reads it from this repo, so you can change it without a release.
- **Installer** is built from `packaging/windows/` (NSIS): portable Python + all packages + VC++ runtime + AI model.

```
app.py              the desktop app (start here)
traffic.py          command-line version
smart_traffic/      the brains: tracking, traffic study, cloud, reports, app pages
hf_space/           free online cloud server (Hugging Face Space)
assets/             icon
docs/               screenshots and GIFs
packaging/          update builder + Windows installer
feedback_config.json  where in-app feedback goes
```

---

## 🗺️ Roadmap

| Status | Feature |
|---|---|
| ✅ Done | Vehicle tracking, speed, direction, counting, alerts |
| ✅ Done | Traffic study (PCU, V/C, Level of Service) and reports |
| ✅ Done | Video files, webcams and CCTV streams |
| ✅ Done | Cloud & hybrid processing, measured Edge vs Cloud test, cost calculator |
| ✅ Done | Intel GPU / NPU acceleration (OpenVINO), ~2–4× faster |
| 🔜 Next | NVIDIA GPU support |
| 🔜 Next | People & animal detection (stray cattle on highways are real) |
| 🔜 Next | Turning movement counts at junctions |
| 🔜 Planned | City dashboard combining every camera |
| 🔜 Planned | Instant violation alerts to traffic police |
| 🔜 Planned | Stolen vehicle detection with number plates |
| 🔜 Planned | Smart traffic signal timing |

---

## 📝 Honest notes

- Speeds are **estimates** based on typical vehicle sizes, not a police radar. Don't fine anyone with it.
- For a proper traffic study, record **at least 15 minutes**. Ten seconds of video is a vibe, not data.
- Rickshaws and qingqis get labelled as the closest vehicle type. The AI was trained on Western roads. It's learning.
- Cost calculator prices are public list prices plus local estimates. Treat them as estimates.

---

## 💬 Feedback

Use the **Feedback** page inside the app. It goes straight to me. Bugs, ideas, roasts, all welcome.
Or [open an issue](https://github.com/hamzathecarter/smart-traffic-monitor/issues).

## 👤 Author

**Muhammad Hamza**, Civil Engineering student, NUST Balochistan Campus, Quetta 🇵🇰

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Muhammad%20Hamza-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/muhammad-hamza-5b5794400)
[![Instagram](https://img.shields.io/badge/Instagram-hamzaathecarter-E4405F?logo=instagram&logoColor=white)](https://www.instagram.com/hamzaathecarter)
[![GitHub](https://img.shields.io/badge/GitHub-hamzathecarter-181717?logo=github&logoColor=white)](https://github.com/hamzathecarter)

If this saved you from a day of manual counting, drop a ⭐. It costs nothing and makes me unreasonably happy.

## 📜 License

© 2026 Muhammad Hamza (hamzathecarter). Source code under [AGPL-3.0](LICENSE), as required by the Ultralytics YOLOv8 library it uses. The name and logo "Smart Traffic Monitor" are reserved. For commercial use, support or custom versions, email **hamzathecarter@gmail.com**. See the [Terms of Use](packaging/windows/terms.txt).
