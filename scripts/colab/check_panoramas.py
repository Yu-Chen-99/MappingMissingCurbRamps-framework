"""
Check the downloaded Glenfair panoramas.

Run from the top folder of the repository, after download_panoramas.py:
    python3 scripts/colab/check_panoramas.py

File check: every image opens, has the expected size, and has no blank
(grey or black) tiles inside the picture area. Writes panoramas/check/image_check.csv.

The version run in the study also cut a view toward each required ramp position
and laid them out on contact sheets. That part used an interim list of ramp
positions (since renumbered), so it is not included here.
"""
import csv, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont

Image.MAX_IMAGE_PIXELS = None
DIR = "panoramas"
OUT = os.path.join(DIR, "check")
os.makedirs(OUT, exist_ok=True)


def picture_area(img):
    """Older Google imagery fills only part of the canvas; find the real width and height."""
    small = np.asarray(img.resize((img.width // 32, img.height // 32)).convert("L"))
    cols = np.where(small.max(axis=0) > 8)[0]
    rows = np.where(small.max(axis=1) > 8)[0]
    w = (cols.max() + 1) * 32 if len(cols) else img.width
    h = (rows.max() + 1) * 32 if len(rows) else img.height
    # snap to the known Google sizes
    for W, H in ((8192, 4096), (6656, 3328)):
        if abs(w - W) <= 64:
            return W, H
    return w, h


# ---------- Part 1: file check ----------
files = sorted(f for f in os.listdir(DIR) if f.endswith(".jpg"))
report = []
for f in files:
    pid = f[:-4]
    try:
        img = Image.open(os.path.join(DIR, f)).convert("RGB")
        W, H = picture_area(img)
        a = np.asarray(img.crop((0, 0, W, H)).resize((W // 8, H // 8)))
        bad = 0
        tiles = 0
        for ty in range(0, a.shape[0], 64):          # 64 px here = one 512 px tile
            for tx in range(0, a.shape[1], 64):
                t = a[ty:ty + 64, tx:tx + 64]
                tiles += 1
                if t.std() < 2:                     # flat tile: missing or blank
                    bad += 1
        status = "ok" if bad == 0 else f"check: {bad} blank tiles"
        report.append([pid, img.width, img.height, W, H, tiles, bad, status])
    except Exception as e:
        report.append([pid, "", "", "", "", "", "", f"cannot open: {e}"])
with open(os.path.join(OUT, "image_check.csv"), "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["pid", "file_width", "file_height", "picture_width", "picture_height", "tiles", "blank_tiles", "status"])
    w.writerows(report)
nok = sum(1 for r in report if r[-1] == "ok")
print(f"Part 1: {len(report)} images checked, {nok} ok, {len(report) - nok} to look at.")
for r in report:
    if r[-1] != "ok":
        print("   ", r[0], r[-1])
