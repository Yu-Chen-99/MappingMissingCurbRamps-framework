"""
Run RampNet (Project Sidewalk, github.com/ProjectSidewalk/RampNet) on the Glenfair panoramas.

Follows the repository's own inference recipe (README + stage_two/evaluate.py):
  - published model  projectsidewalk/rampnet-model  from Hugging Face
  - input resized to 4096 x 2048, ImageNet normalisation
  - horizontal-flip test-time augmentation, heatmaps combined by element-wise max
  - peaks with peak_local_max(min_distance=10), heatmap clipped to [0, 1]
Additions for this study:
  - older Google panoramas only fill part of the file (6656 x 3328 inside 8192 x 4096);
    the black margin is cut off before the image goes to the model
  - every peak with score >= 0.30 is kept, so the threshold can be chosen afterwards
    (RampNet's recommended operating point is 0.55)
  - a ramp on the 360-degree seam can show up at both edges; the weaker copy is dropped

Run in Colab with a GPU (Runtime > Change runtime type > T4 GPU), from the top folder
of the repository, after download_panoramas.py:
    !pip install -q timm scikit-image
    !python scripts/colab/detect_ramps.py

Output:
    panoramas/detections/rampnet_detections.csv
        (the study's copy is data/detections/rampnet/rampnet_raw_detections.csv)
        pid, x_norm, y_norm, score, image_width, image_height
        x_norm, y_norm are 0-1 positions in the picture area (x = 0.5 is the panorama heading)
    panoramas/detections/overlays/<pid>.jpg   (dots: score >= 0.55)
"""
import csv, os, sys, time
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageOps
from skimage.feature import peak_local_max
from torchvision import transforms
from transformers import AutoModel

Image.MAX_IMAGE_PIXELS = None
DIR = "panoramas"
OUT = os.path.join(DIR, "detections")
KEEP_THRESHOLD = 0.30
SHOW_THRESHOLD = 0.55
os.makedirs(os.path.join(OUT, "overlays"), exist_ok=True)

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
if DEVICE.type == "cpu":
    print("WARNING: no GPU found. It will work, but slowly. In Colab: Runtime > Change runtime type > T4 GPU.")

preprocess = transforms.Compose([
    transforms.Resize((2048, 4096), interpolation=transforms.InterpolationMode.BILINEAR),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
])


def picture_area(img):
    small = np.asarray(img.resize((img.width // 32, img.height // 32)).convert("L"))
    cols = np.where(small.max(axis=0) > 8)[0]
    w = (cols.max() + 1) * 32 if len(cols) else img.width
    for W, H in ((8192, 4096), (6656, 3328)):
        if abs(w - W) <= 64:
            return W, H
    return img.width, img.height


def heatmap(model, img):
    with torch.no_grad():
        h1 = model(preprocess(img).unsqueeze(0).to(DEVICE)).squeeze().float().cpu().numpy()
        h2 = model(preprocess(ImageOps.mirror(img)).unsqueeze(0).to(DEVICE)).squeeze().float().cpu().numpy()
    return np.maximum(np.clip(h1, 0, 1), np.fliplr(np.clip(h2, 0, 1)))


def drop_seam_duplicates(peaks, scores, width, band=10):
    """A ramp on the seam can give a peak at both edges; keep the stronger one."""
    keep = np.ones(len(peaks), bool)
    for i, (ri, ci) in enumerate(peaks):
        for j, (rj, cj) in enumerate(peaks):
            if i < j and keep[i] and keep[j]:
                dx = min(abs(ci - cj), width - abs(ci - cj))
                if dx <= band and abs(ri - rj) <= band and abs(ci - cj) > width / 2:
                    keep[j if scores[i] >= scores[j] else i] = False
    return peaks[keep], scores[keep]


def main():
    print("Loading RampNet from Hugging Face ...")
    model = AutoModel.from_pretrained("projectsidewalk/rampnet-model", trust_remote_code=True).to(DEVICE).eval()
    files = sorted(f for f in os.listdir(DIR) if f.endswith(".jpg"))
    rows = []
    t0 = time.time()
    for i, f in enumerate(files, 1):
        pid = f[:-4]
        im = Image.open(os.path.join(DIR, f)).convert("RGB")
        W, H = picture_area(im)
        im = im.crop((0, 0, W, H))
        hm = heatmap(model, im)
        peaks = peak_local_max(hm, min_distance=10, threshold_abs=KEEP_THRESHOLD, exclude_border=False)
        scores = hm[peaks[:, 0], peaks[:, 1]] if len(peaks) else np.array([])
        if len(peaks):
            peaks, scores = drop_seam_duplicates(peaks, scores, hm.shape[1])
        hh, ww = hm.shape
        for (r, c), s in zip(peaks, scores):
            rows.append([pid, round((c + 0.5) / ww, 5), round((r + 0.5) / hh, 5), round(float(s), 4), W, H])
        # overlay for checking by eye
        ov = im.resize((2048, 1024))
        d = ImageDraw.Draw(ov)
        for (r, c), s in zip(peaks, scores):
            if s >= SHOW_THRESHOLD:
                x, y = (c + 0.5) / ww * 2048, (r + 0.5) / hh * 1024
                d.ellipse([x - 14, y - 14, x + 14, y + 14], outline=(255, 0, 0), width=4)
                d.text((x + 16, y - 8), f"{s:.2f}", fill=(255, 255, 0))
        ov.save(os.path.join(OUT, "overlays", f), quality=85)
        n = int((scores >= SHOW_THRESHOLD).sum()) if len(scores) else 0
        print(f"[{i}/{len(files)}] {pid}: {n} ramps at >= {SHOW_THRESHOLD}  ({len(scores)} peaks >= {KEEP_THRESHOLD})")
    with open(os.path.join(OUT, "rampnet_detections.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["pid", "x_norm", "y_norm", "score", "image_width", "image_height"])
        w.writerows(rows)
    print(f"\nDone in {time.time() - t0:.0f} s. {len(rows)} peaks saved to {OUT}/rampnet_detections.csv")


if __name__ == "__main__":
    main()
