#!/usr/bin/env bash
# Layer 2 render driver (nano-code2video pattern) — single direct path.
# Look-dev contact sheet (one-off, no committed switches):
#   blender -b --python-exit-code 1 -P shot_script.py -f 15 -f 60 -f 120 -f 180 -f 240 -f 285
#   ffmpeg -y -pattern_type glob -i "build/f*.png" -vf "scale=480:-1,tile=3x2" -frames:v 1 -q:v 2 /tmp/lookdev_sheet.jpg
set -euo pipefail
cd "$(dirname "$0")" && mkdir -p out build
python3 audio.py
blender -b --python-exit-code 1 -P shot_script.py -a
ffmpeg -y -framerate 30 -i build/f%04d.png -i build/audio.wav \
  -c:v libx264 -profile:v high -preset fast -crf 17 -pix_fmt yuv420p -movflags +faststart \
  -c:a aac -b:a 192k out/final.mp4
rm -r build
