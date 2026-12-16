"""Smart Traffic Monitor - command line.

    python traffic.py                         # no video given -> opens the desktop app
    python traffic.py traffic.mp4             # analyse + edge vs cloud, in the terminal
    python traffic.py traffic.mp4 --analysis  # only vehicle tracking
    python traffic.py traffic.mp4 --compare   # only edge vs cloud
    python traffic.py traffic.mp4 --frames 300 --speed-limit 40 --wrong-way Backward
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def print_report(summary):
    print("\n" + "=" * 78)
    print("TRAFFIC ANALYSIS REPORT")
    print("=" * 78)
    lc = summary["line_crossings"]
    passed = sum(sum(c.values()) for c in lc.values())
    bd = summary["by_direction"]
    print(f"Source analysed    : {summary['source']} ({summary['video_duration_s']} s)")
    print(f"Vehicles tracked   : {summary['total_vehicles']}  "
          f"({summary['vehicles_per_minute']} per minute)")
    print(f"Passed count line  : {passed}")
    print(f"Direction          : Forward {bd.get('Forward', 0)} | "
          f"Backward {bd.get('Backward', 0)} | Stopped {bd.get('Stopped', 0)}")
    print(f"Average speed      : {summary['avg_speed_all_kmh']} km/h (estimated)")
    al = summary["alerts"]
    print(f"Alerts             : {al['overspeed']} overspeed, {al['wrong_way']} wrong way")
    ts = summary["traffic_study"]
    print(f"Traffic study      : {ts['flow_vph']:,.0f} veh/h | {ts['pcu_per_hour']:,.0f} PCU/h | "
          f"V/C {ts['vc_ratio']} | LOS {ts['los']} ({ts['los_meaning']})")
    print(f"Speeds             : time-mean {ts['time_mean_speed_kmh']} km/h | space-mean "
          f"{ts['space_mean_speed_kmh']} km/h | density {ts['density_veh_per_km']} veh/km")
    print("-" * 78)
    print(f"{'Type':<12}|{'Total':>7} |{'Forward':>8} |{'Backward':>9} |"
          f"{'Stopped':>8} |{'Avg km/h':>9} |{'Max km/h':>9}")
    print("-" * 78)
    for vt, d in summary["by_type"].items():
        print(f"{vt:<12}|{d['total']:>7} |{d['Forward']:>8} |{d['Backward']:>9} |"
              f"{d['Stopped']:>8} |{d['avg_speed_kmh']:>9} |{d['max_speed_kmh']:>9}")
    print("=" * 78)


def open_file(path):
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            import subprocess
            subprocess.Popen(["open", path])
        else:
            import subprocess
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"Could not open {path}: {e}")


def main():
    if len(sys.argv) == 1:                 # no arguments -> desktop app
        from app import main as gui_main
        return gui_main()

    from smart_traffic.analyzer import TrafficAnalyzer, VideoError, default_output_dir
    from smart_traffic.config import Settings
    from smart_traffic import edge_cloud

    ap = argparse.ArgumentParser(description="Smart Traffic Monitor")
    ap.add_argument("video", help="video file, camera number (0) or stream URL (rtsp://...)")
    ap.add_argument("--analysis", action="store_true", help="only vehicle tracking")
    ap.add_argument("--compare", action="store_true", help="only edge vs cloud")
    ap.add_argument("--frames", type=int, default=None, help="process only first N frames")
    ap.add_argument("--stride", type=int, default=1, help="process every Nth frame (faster)")
    ap.add_argument("--speed-limit", type=float, default=60.0)
    ap.add_argument("--wrong-way", choices=["Off", "Forward", "Backward"], default="Off")
    ap.add_argument("--out", default=None, help="output folder")
    ap.add_argument("--no-open", action="store_true", help="don't open the video at the end")
    args = ap.parse_args()

    from smart_traffic.sources import is_live
    if not is_live(args.video) and not os.path.exists(args.video):
        print(f"Error: video not found: {args.video}")
        sys.exit(1)
    out = args.out or default_output_dir(args.video)
    do_analysis = args.analysis or not args.compare
    do_compare = args.compare or not args.analysis

    if do_analysis:
        s = Settings(max_frames=args.frames, frame_stride=args.stride,
                     speed_limit_kmh=args.speed_limit, wrong_way=args.wrong_way)
        try:
            an = TrafficAnalyzer(args.video, s, output_dir=out,
                                 warn=lambda m: print(f"\n  [warning] {m}"))
        except VideoError as e:
            print(f"Error: {e}")
            sys.exit(1)
        print(f"Analysing {an.name} (press Ctrl+C to stop a live camera)...")
        try:
            for up in an.run():
                if up.index % 30 == 0:
                    print(f"  frame {up.index}/{up.total or '-'}  vehicles {up.stats['tracked']}",
                          end="\r")
        except KeyboardInterrupt:
            an.stop()
        res = an.finish()
        print_report(res.summary)
        print(f"Results saved in: {res.output_dir}")

    if do_compare and not is_live(args.video):
        print("\nRunning EDGE vs CLOUD comparison (150 frames)...")
        r = edge_cloud.compare(args.video, out)
        print(edge_cloud.format_table(r))
        print(f"Chart saved: {r['chart']}")

    if not args.no_open:
        video = os.path.join(out, "annotated_video.mp4")
        open_file(video if os.path.exists(video) else os.path.abspath(args.video))


if __name__ == "__main__":
    main()
