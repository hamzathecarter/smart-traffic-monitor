<div align="center">

<img src="assets/icon.png" width="104" alt="Smart Traffic Monitor icon">

# Smart Traffic Monitor

**AI traffic analysis that runs on the camera, not in the cloud.**
Vehicle tracking, speed and direction, violation alerts and a full **traffic volume study** (PCU, V/C, Level of Service) from any video or live CCTV feed.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![YOLOv8](https://img.shields.io/badge/YOLOv8-Ultralytics-111F68)
![OpenCV](https://img.shields.io/badge/OpenCV-4.x-5C3EE8?logo=opencv&logoColor=white)
![Status](https://img.shields.io/badge/status-in%20development-f5b301)
![License](https://img.shields.io/badge/License-AGPL--3.0-blue)

</div>

<p align="center">
  <img src="docs/demo.gif" height="440" alt="Tracking demo">
  &nbsp;
  <img src="docs/screenshot_live.png" height="440" alt="Live analysis">
</p>

## Why I built this

I'm a civil engineering student. Traffic volume and speed studies are still mostly done by people with clipboards and tally counters at the roadside. **Smart Traffic Monitor** does the same study automatically from any camera, and adds road-safety monitoring on top.

It also explores a key design question for smart cities: **process video on the camera (edge) or send it to the cloud?** The app is built edge-first. Each camera does the AI itself and sends only tiny JSON messages, never video.

## Features

**Traffic analysis**
- Detects and tracks cars, motorcycles, buses, trucks and bicycles (YOLOv8 + ByteTrack)
- Estimates the **speed** and **direction** of every vehicle
- **Counting line** you place by clicking on the video, horizontal or vertical
- **Overspeed** and **wrong-way** alerts, highlighted in red

**Traffic engineering (civil)**
- Volume **q** (veh/h), **PCU/h** with editable PCU factors
- **V/C ratio** and **Level of Service (A–F)** from your lanes and lane capacity
- **Time-mean** and **space-mean** speed, and **density k = q / vₛ**
- **Classified traffic volume count sheet** per time interval, like a manual count form
- Peak flow rate, heavy-vehicle and two-wheeler share
- A printable **HTML study report** (save as PDF from your browser)

**Works with**
- Video files (mp4, avi, mov, mkv, …)
- Webcams (camera 0, 1, …)
- **Live CCTV / IP cameras** over RTSP or HTTP, with automatic reconnect

**Built for real use**
- Errors never stop the analysis. A bad frame is skipped and a small pop-up tells you.
- Pause, resume and stop at any time. Results so far are always saved.
- GPU used automatically when available. Model size, detail level and frame skipping are all adjustable.
- Settings are saved automatically, with recent sources and keyboard shortcuts.
- **Edge → cloud messages:** summaries every few seconds and instant alerts as JSON. They're saved locally and can be POSTed to your own server.
- Built-in Edge vs Cloud benchmark (in Settings → Advanced tools)
- In-app feedback that goes straight to the developer

## Screenshots

| Results dashboard | Traffic study (civil engineering) |
|---|---|
| ![Results](docs/screenshot_results.png) | ![Traffic study](docs/screenshot_study.png) |

| Printable study report | What to expect (roadmap) |
|---|---|
| ![Report](docs/report_html.png) | ![About](docs/screenshot_about.png) |

## What the edge camera sends

Instead of streaming video (~530 KB per frame), the camera sends messages like this:

```json
{"type": "summary", "camera": "Junction-7", "video_time_s": 10.3,
 "new_crossings": {"car": {"Forward": 5, "Backward": 2}, "truck": {"Forward": 1, "Backward": 0}},
 "total_crossings": 13, "avg_speed_kmh": 12.1, "alerts_total": 0}
```

For a 24-second clip, everything the camera sent (summaries plus every alert) came to about **2 KB** of JSON, against roughly **750 MB** of raw frames. In the benchmark with 100 cameras, that is about **$16/month vs $117,788/month** in data.

## Roadmap: where the cloud comes in

The camera sends small messages, and the cloud combines them from every junction in the city:

| Status | Feature |
|---|---|
| ✅ Available | Tracking, speed, direction, counting, alerts, traffic study, reports, edge JSON messages |
| 🔜 Planned | City-wide live traffic map and congestion dashboard (all cameras synchronised) |
| 🔜 Planned | Instant alerts to traffic police for violations, with time, place and an evidence clip |
| 🔜 Planned | Stolen / wanted vehicle detection: plates read on camera, matched to a police watchlist in the cloud |
| 🔜 Planned | Smart signal timing from live queues; green wave for ambulances |
| 🔜 Planned | Accident and breakdown detection that notifies Rescue 1122 |
| 🔜 Planned | Long-term planning data: peak hours, growth trends, PCU volumes for road design |

## Getting started

### Windows app

Download `SmartTrafficMonitor.zip` from [Releases](../../releases), unzip it, and run **SmartTrafficMonitor.exe**.

### From source

```bash
git clone https://github.com/hamzathecarter/smart-traffic-monitor.git
cd smart-traffic-monitor
pip install -r requirements.txt
python app.py
```

On Windows you can also double-click **`run_app.bat`**.

### Command line

```bash
python traffic.py video.mp4                     # analysis + edge vs cloud in the terminal
python traffic.py 0 --analysis                  # webcam
python traffic.py "rtsp://user:pass@192.168.1.64:554/stream1" --analysis   # CCTV
python traffic.py video.mp4 --speed-limit 40 --wrong-way Backward
```

### Build the .exe

Double-click **`build_exe.bat`**. The app is created in `dist\SmartTrafficMonitor\`.

## Output files

| File | Contents |
|---|---|
| `report.html` | Full traffic study report (print to PDF) |
| `annotated_video.mp4` | Video with boxes, IDs, speeds, directions and alerts |
| `traffic_count.csv` | Classified volume count per interval (by type and direction) |
| `vehicles.csv` / `crossings.csv` / `alerts.csv` | Per-vehicle, per-crossing and per-violation data |
| `summary.json` | All totals and traffic-study results |
| `edge_payloads.jsonl` | Every message the edge camera produced |
| `report.png` / `heatmap.png` | Charts and traffic heatmap |

## How it works

1. **Detect:** YOLOv8 finds vehicles in each frame.
2. **Track:** ByteTrack keeps one ID per vehicle across frames.
3. **Measure:** a vehicle's known size (a car is ~1.8 m wide) converts pixels to metres. Movement over time gives speed, and the direction of movement gives Forward or Backward.
4. **Count:** line crossings are counted by type and direction, converted to PCU, and compared with capacity for V/C and LOS.
5. **Report and send:** files are saved locally, and small JSON messages are produced for the cloud.

## Limitations

- Speeds are **estimates** based on typical vehicle sizes. Use *Speed calibration* for survey-grade numbers.
- LOS uses a simplified V/C table. Hourly values from short clips are extrapolated, so record at least 15 minutes (ideally the peak hour) for a proper study.
- YOLOv8 uses standard COCO classes, so rickshaws and other local vehicles are labelled as the nearest class.
- The app is **still in development**. Roadmap items marked *Planned* are not available yet.

## Author

**Muhammad Hamza**, Civil Engineering, NUST Balochistan Campus

[GitHub](https://github.com/hamzathecarter) · [LinkedIn](https://www.linkedin.com/in/muhammad-hamza-5b5794400) · [Instagram](https://www.instagram.com/hamzaathecarter)

The Edge vs Cloud study started as a course project (Applications of ICT) with Muhammed Khizar Hayat.

## License

[AGPL-3.0](LICENSE). Uses [Ultralytics YOLOv8](https://github.com/ultralytics/ultralytics) (AGPL-3.0).
