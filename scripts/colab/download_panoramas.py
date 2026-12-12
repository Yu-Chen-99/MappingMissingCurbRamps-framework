"""
Download the Glenfair Street View panoramas listed in data/detections/gsv_metadata/panoramas.csv.

Version 2: fetches the image tiles directly and tries several Google tile addresses,
because the address used by the `streetview` package (v0.1.0) returned non-image
responses. The capture-date lookup still uses the `streetview` package.

Run from the top folder of the repository:
    python3 scripts/colab/download_panoramas.py         # all 159 panoramas
    python3 scripts/colab/download_panoramas.py test    # only test the connection, download nothing

Output (the panoramas/ folder is listed in .gitignore, so images are never uploaded):
    panoramas/<panorama id>.jpg
    panoramas/download_log.csv   (one row per panorama: status, size, capture date)

Safe to stop and rerun: panoramas already saved are skipped.
"""
import csv
import os
import sys
import time
from io import BytesIO

import requests
from PIL import Image

# ---- settings -------------------------------------------------------------
ZOOM = 4            # 4 = 8192 x 4096 px. 3 = 4096 x 2048 (smaller, faster).
PAUSE_SECONDS = 1   # wait between panoramas
LIST_FILE = "data/detections/gsv_metadata/panoramas.csv"
OUT_DIR = "panoramas"
SKIP_ALREADY_DOWNLOADED = True
# ---------------------------------------------------------------------------

TILE_URLS = [
    "https://streetviewpixels-pa.googleapis.com/v1/tile?cb_client=maps_sv.tactile&panoid={pid}&x={x}&y={y}&zoom={z}&nbt=1&fover=2",
    "https://cbk0.google.com/cbk?output=tile&panoid={pid}&zoom={z}&x={x}&y={y}",
    "https://geo0.ggpht.com/cbk?cb_client=maps_sv.tactile&authuser=0&hl=en&output=tile&panoid={pid}&x={x}&y={y}&zoom={z}&nbt=1&fover=2",
    "https://streetviewpixels-pa.googleapis.com/v1/tile?panoid={pid}&x={x}&y={y}&zoom={z}",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": "https://www.google.com/maps/",
}
TILE = 512
session = requests.Session()
session.headers.update(HEADERS)


def get_tile(template, pid, x, y, z, retries=3):
    """Return a PIL image for one tile, or None if Google has no tile there."""
    url = template.format(pid=pid, x=x, y=y, z=z)
    for attempt in range(retries):
        try:
            r = session.get(url, timeout=20)
        except requests.RequestException:
            time.sleep(2)
            continue
        if r.status_code == 200 and r.content[:3] in (b"\xff\xd8\xff", b"\x89PN"):
            return Image.open(BytesIO(r.content)).convert("RGB")
        if r.status_code in (400, 404):
            return None
        time.sleep(2)
    return None


def find_working_template(pid):
    """Try each tile address on the first tile of one panorama; report what Google returns."""
    for t in TILE_URLS:
        url = t.format(pid=pid, x=0, y=0, z=0)
        try:
            r = session.get(url, timeout=20)
            ok = r.status_code == 200 and r.content[:3] in (b"\xff\xd8\xff", b"\x89PN")
            print(f"  {'WORKS ' if ok else 'no    '} status {r.status_code}, {r.headers.get('content-type','?')}: {url.split('?')[0]}")
            if not ok:
                print("        response starts:", r.content[:150])
            if ok:
                return t
        except requests.RequestException as e:
            print(f"  no     {type(e).__name__}: {url.split('?')[0]}")
    return None


def get_panorama(template, pid, zoom):
    cols, rows = 2 ** zoom, 2 ** (zoom - 1) if zoom > 0 else 1
    pano = Image.new("RGB", (cols * TILE, rows * TILE))
    got = 0
    for y in range(rows):
        for x in range(cols):
            t = get_tile(template, pid, x, y, zoom)
            if t is not None:
                pano.paste(t, (x * TILE, y * TILE))
                got += 1
    if got == 0:
        raise RuntimeError("no tiles returned")
    return pano, got, cols * rows


def capture_date(pid, lat, lon):
    try:
        from streetview import search_panoramas
        for p in search_panoramas(lat=lat, lon=lon):
            if p.pano_id == pid:
                return p.date or ""
    except Exception:
        pass
    return ""


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    with open(LIST_FILE, newline="") as f:
        rows = list(csv.DictReader(f))

    print("Testing the connection to Google's tile server ...")
    template = find_working_template(rows[0]["pid"])
    if template is None:
        print("\nNo tile address worked. Google may have changed its tile service.")
        return
    print("Using:", template.split("?")[0], "\n")
    if which == "test":
        return

    os.makedirs(OUT_DIR, exist_ok=True)
    log_path = os.path.join(OUT_DIR, "download_log.csv")
    new_log = not os.path.exists(log_path)
    log = open(log_path, "a", newline="")
    w = csv.writer(log)
    if new_log:
        w.writerow(["pid", "status", "width", "height", "tiles_received", "capture_date", "listed_date", "lat", "lon", "error"])

    done = failed = skipped = 0
    for i, r in enumerate(rows, 1):
        pid = r["pid"]
        path = os.path.join(OUT_DIR, pid + ".jpg")
        if os.path.exists(path):
            skipped += 1
            continue
        print(f"[{i}/{len(rows)}] {pid} ...", end=" ", flush=True)
        try:
            img, got, total = get_panorama(template, pid, ZOOM)
            img.save(path, "jpeg", quality=90)
            date = capture_date(pid, float(r["lat"]), float(r["lon"]))
            w.writerow([pid, "ok", img.width, img.height, f"{got}/{total}", date, r["capture_date"], r["lat"], r["lon"], ""])
            print(f"ok ({got}/{total} tiles) {date}")
            done += 1
        except Exception as e:
            w.writerow([pid, "failed", "", "", "", "", r["capture_date"], r["lat"], r["lon"], str(e)[:200]])
            print("FAILED:", e)
            failed += 1
        log.flush()
        time.sleep(PAUSE_SECONDS)

    log.close()
    print(f"\nDone. Downloaded {done}, failed {failed}, already there {skipped}.")
    if failed:
        print("Run the same command again to retry the failed ones.")


if __name__ == "__main__":
    main()
