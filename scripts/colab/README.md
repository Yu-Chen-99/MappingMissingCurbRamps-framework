# Colab Scripts

The Street View part of the pipeline: download the panoramas, check them, and run RampNet. These ran in Google Colab on 2026-11-15. Run them from the top folder of the repository, in this order.

| Script | What it does | Needs |
|---|---|---|
| `download_panoramas.py` | Downloads the 159 panoramas in `data/detections/gsv_metadata/panoramas.csv` from Google's Street View tile server, at 8192 × 4096 px | `requests`, `Pillow`; optional `streetview` (github.com/robolyst/streetview) for capture dates |
| `check_panoramas.py` | Checks every image opens, has the expected size, and has no blank tiles | `numpy`, `Pillow` |
| `detect_ramps.py` | Runs RampNet (`projectsidewalk/rampnet-model`) on every panorama and saves each detection with its score | GPU recommended; `torch`, `transformers`, `timm`, `scikit-image` |

## In Colab

```
!git clone <repository URL>
%cd MissionCurbRamp-portland-glenfair
!pip install -q streetview timm scikit-image
!python scripts/colab/download_panoramas.py test
!python scripts/colab/download_panoramas.py
!python scripts/colab/check_panoramas.py
!python scripts/colab/detect_ramps.py
```

Use a GPU runtime for the last step (Runtime > Change runtime type > T4 GPU). Cloning a private repository in Colab needs a GitHub personal access token.

## Where the output goes

Everything is written to `panoramas/`, which `.gitignore` keeps out of the repository: Google's terms do not allow the images to be shared. The detections from the study run are saved in `data/detections/rampnet/`.

## Changes from the versions run in the study

The logic is unchanged. Only these were adapted for the repository:
- **Input:** `download_panoramas.py` reads the repository's panorama list. The study used an interim list split into two download batches.
- **Folder:** output goes to `panoramas/` instead of `glenfair_panoramas/`, so `.gitignore` keeps the images out.
- **Check:** `check_panoramas.py` keeps the file check only. The study version also made contact sheets of views toward each ramp position, which used an interim position list that has since been renumbered.
