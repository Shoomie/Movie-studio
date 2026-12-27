#!/usr/bin/env python3
"""Build watermark-free 16:9 (1920x1080) reference sheets for Kling 4.5 Preview."""
import argparse
import os
from PIL import Image, ImageOps


def paste_fit(canvas: Image.Image, img: Image.Image, box: tuple[int, int, int, int]) -> None:
    x0, y0, cw, ch = box
    iw, ih = img.size
    scale = min(cw / iw, ch / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.paste(resized, (x0 + (cw - nw) // 2, y0 + (ch - nh) // 2))


def load_rgb(path: str) -> Image.Image:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    bg = Image.new("RGB", im.size, (0, 0, 0))
    bg.paste(im, mask=im.getchannel("A"))
    return bg


def main() -> None:
    ap = argparse.ArgumentParser(description="Stitch 2, 3, or 4 images into a watermark-free 1920x1080 Kling 4.5 Reference Sheet.")
    ap.add_argument("-o", "--out", required=True, help="Output PNG path")
    ap.add_argument("images", nargs="+", help="2, 3, or 4 input image paths")
    args = ap.parse_args()

    imgs = [load_rgb(p) for p in args.images]
    n = len(imgs)
    if n not in (2, 3, 4):
        raise SystemExit("Provide 2, 3, or 4 images.")

    canvas = Image.new("RGB", (1920, 1080), (0, 0, 0))
    if n == 2:
        boxes = [(0, 0, 960, 1080), (960, 0, 960, 1080)]
        mapping = ["Left column", "Right column"]
    elif n == 3:
        boxes = [(0, 0, 960, 540), (960, 0, 960, 540), (480, 540, 960, 540)]
        mapping = ["Top row, 1st from left", "Top row, 2nd from left", "Bottom row"]
    else:
        boxes = [(0, 0, 960, 540), (960, 0, 960, 540), (0, 540, 960, 540), (960, 540, 960, 540)]
        mapping = ["Row 1, 1st from left", "Row 1, 2nd from left", "Row 2, 1st from left", "Row 2, 2nd from left"]

    for im, box in zip(imgs, boxes):
        paste_fit(canvas, im, box)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    canvas.save(args.out, format="PNG")
    print(f"Saved {args.out} ({canvas.size[0]}x{canvas.size[1]}, {os.path.getsize(args.out)} bytes)")
    print("Spatial Panel Map:")
    for label, p in zip(mapping, args.images):
        print(f"  - {label}: {os.path.basename(p)}")


if __name__ == "__main__":
    main()
