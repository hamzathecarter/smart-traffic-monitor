<div align="center">

<img src="assets/icon.png" width="96" alt="Smart Traffic Monitor">

# Smart Traffic Monitor

A desktop app that counts vehicles in a traffic video, estimates their speed, and makes a basic traffic study.

![Version](https://img.shields.io/badge/version-0.4.1%20beta-f5b301)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Windows-desktop%20app-0078D6)
![AI](https://img.shields.io/badge/AI-YOLOv8%20%2B%20ByteTrack-38c487)

<img src="docs/demo.gif" height="420" alt="Demo"> &nbsp; <img src="docs/screenshot_live.png" height="420" alt="App">

</div>

## Features

| | |
|---|---|
| **Vehicle tracking** | Cars, bikes, buses, trucks, each with an ID, speed and direction |
| **Traffic study** | veh/h, PCU/h, V/C ratio, Level of Service (A–F) |
| **Reports** | HTML report, CSV files, charts, heatmap |
| **Edge vs Cloud** | Run both on the same video and compare delay, data used and frames lost |
| **Cost calculator** | Cost of 100 cameras on edge vs cloud, in USD or PKR |
| **Intel acceleration** | Faster on Intel CPU / GPU / NPU through OpenVINO |

<img src="docs/v04_tour.gif" width="100%" alt="v0.4 tour">

| Cloud processing | City cost calculator |
|---|---|
| ![Cloud](docs/screenshot_cloud.png) | ![Cost](docs/screenshot_cost.png) |
| **Results** | **Traffic study** |
| ![Results](docs/screenshot_results.png) | ![Study](docs/screenshot_study.png) |

## Install

1. Download **`SmartTrafficMonitor-Setup-v0.3.0-beta.exe`** from **[Releases](https://github.com/hamzathecarter/smart-traffic-monitor/releases)** and install it.
2. Open the app, go to **Settings → Updates → Update now** to get the latest version.
3. If Windows shows "Windows protected your PC", click **More info → Run anyway**.

Needs Windows 10/11 (64-bit) and 4 GB RAM.

## How to use

1. **Analyze** page → **Browse** → pick a traffic video.
2. Click on the video to place the counting line.
3. Press **Start**. When it ends, the **Results** page opens with the video, report and numbers.

## Run from source

```bash
git clone https://github.com/hamzathecarter/smart-traffic-monitor.git
cd smart-traffic-monitor
pip install -r requirements.txt
python app.py
```

## Limitations

1. Speeds are estimates, not radar readings.
2. Rickshaws and qingqis are labelled as the closest vehicle type.
3. It's in beta, so expect some bugs.

## About

I'm Muhammad Hamza, a 1st semester Civil Engineering student at NUST Balochistan Campus, Quetta. This started as my ICT course project on Edge vs Cloud processing for traffic monitoring and grew into this app. I'm still learning to code: Python from Harvard's CS50x, libraries from the Codebasics YouTube channel and Tkinter from Bro Code. I also used AI tools (Claude) to help write and debug the code, so there may be mistakes. If you spot one, let me know.

## Feedback and contact

1. Use the **Feedback** page in the app, or [open an issue](https://github.com/hamzathecarter/smart-traffic-monitor/issues).
2. For commercial use or custom versions: **hamzathecarter@gmail.com**

[![LinkedIn](https://img.shields.io/badge/LinkedIn-Muhammad%20Hamza-0A66C2?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/muhammad-hamza-5b5794400)
[![Instagram](https://img.shields.io/badge/Instagram-hamzaathecarter-E4405F?logo=instagram&logoColor=white)](https://www.instagram.com/hamzaathecarter)
[![GitHub](https://img.shields.io/badge/GitHub-hamzathecarter-181717?logo=github&logoColor=white)](https://github.com/hamzathecarter)

## License

© 2026 Muhammad Hamza. Source code under [AGPL-3.0](LICENSE), as required by Ultralytics YOLOv8. See the [Terms of Use](packaging/windows/terms.txt).
