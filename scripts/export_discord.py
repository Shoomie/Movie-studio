#!/usr/bin/env python3
"""Two-pass H.264 encoder targeting <20 MB (+faststart) for Discord sharing."""
import argparse
import os
import subprocess
import tempfile


def main() -> None:
    ap = argparse.ArgumentParser(description="Compress a video to fit cleanly under Discord's file size limit.")
    ap.add_argument("input", help="Source MP4 path")
    ap.add_argument("-o", "--out", required=True, help="Output Discord MP4 path")
    ap.add_argument("--target-mb", type=float, default=18.5, help="Target size in MiB (default: 18.5)")
    ap.add_argument("--audio-kbps", type=int, default=160, help="AAC audio bitrate in kbps (default: 160)")
    args = ap.parse_args()

    dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", args.input],
        text=True
    ).strip())
    total_kbps = (args.target_mb * 8192.0) / dur
    video_kbps = max(250, int(total_kbps - args.audio_kbps - 30))
    print(f"Duration={dur:.2f}s | Target={args.target_mb} MiB -> video={video_kbps}k, audio={args.audio_kbps}k")

    with tempfile.TemporaryDirectory() as td:
        passlog = os.path.join(td, "ffmpeg2pass")
        subprocess.run([
            "ffmpeg", "-y", "-i", args.input,
            "-c:v", "libx264", "-b:v", f"{video_kbps}k", "-maxrate", f"{int(video_kbps*1.4)}k",
            "-bufsize", f"{int(video_kbps*2.0)}k", "-pix_fmt", "yuv420p", "-preset", "slow",
            "-pass", "1", "-passlogfile", passlog, "-an", "-f", "mp4", os.devnull
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run([
            "ffmpeg", "-y", "-i", args.input,
            "-c:v", "libx264", "-b:v", f"{video_kbps}k", "-maxrate", f"{int(video_kbps*1.4)}k",
            "-bufsize", f"{int(video_kbps*2.0)}k", "-pix_fmt", "yuv420p", "-preset", "slow",
            "-pass", "2", "-passlogfile", passlog,
            "-c:a", "aac", "-b:a", f"{args.audio_kbps}k", "-movflags", "+faststart", args.out
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    size_mb = os.path.getsize(args.out) / (1024 * 1024)
    print(f"Saved {args.out} ({size_mb:.2f} MiB)")


if __name__ == "__main__":
    main()
