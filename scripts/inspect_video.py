#!/usr/bin/env python3
"""Inspect a generated video: opening 36 frames, 1fps summary sheet, and FFmpeg scene-cut timestamps."""
import argparse
import math
import os
import subprocess


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate opening-frame grid, 1fps contact sheet, and scene-cut timestamps.")
    ap.add_argument("video", help="Input video path")
    ap.add_argument("-o", "--out-dir", required=True, help="Output directory for PNG inspection sheets")
    ap.add_argument("--threshold", type=float, default=0.28, help="FFmpeg scene change detection threshold (default 0.28)")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.video))[0]

    info = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,duration",
         "-of", "default=nw=1:nk=1", args.video],
        text=True
    ).strip().splitlines()
    dur = float(info[-1])
    print(f"Video: {args.video} | meta={info}")

    open_png = os.path.join(args.out_dir, f"{stem}_opening36.png")
    subprocess.run([
        "ffmpeg", "-y", "-i", args.video,
        "-vf", "select='lt(n,36)',scale=220:-1,tile=6x6", "-frames:v", "1", open_png
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    cols = 6
    rows = max(1, math.ceil(dur / cols))
    sum_png = os.path.join(args.out_dir, f"{stem}_summary1fps.png")
    subprocess.run([
        "ffmpeg", "-y", "-i", args.video,
        "-vf", f"fps=1,scale=280:-1,tile={cols}x{rows}", "-frames:v", "1", sum_png
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    res = subprocess.run([
        "ffmpeg", "-i", args.video, "-vf", f"select='gt(scene,{args.threshold})',showinfo", "-f", "null", "-"
    ], capture_output=True, text=True)
    cuts = []
    for line in res.stderr.splitlines():
        if "pts_time:" in line:
            cuts.append(round(float(line.split("pts_time:")[1].split()[0]), 2))

    print(f"Opening frames: {open_png}")
    print(f"1fps summary : {sum_png}")
    print(f"Internal cuts : {cuts}")


if __name__ == "__main__":
    main()
