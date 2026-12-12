# Pipeline

Seven scripts that build the framework in order, from source data to the gap analysis.
`common.py` holds shared settings; steps pass working data to each other through `outputs/intermediate/`.

## Steps

| Script | Step | Reads | Writes |
|---|---|---|---|
| `01_street_skeleton.py` | Public street skeleton from PBOT and OSM | PBOT streets, OSM download | `01_street_skeleton.gpkg` |
| `01b_street_era.py` | Build era of each street segment | step 01, building year built | `06_street_era.gpkg` (used in step 06, hence the number) |
| `02_sidewalk_network.py` | Sidewalks from four sources, then the street-level review | step 01, PBOT, OSM, PedPDX, Tile2Net, `02_sidewalk_one_source.csv` | `02_sidewalk_network_before_review.gpkg`, `02_sidewalk_network.gpkg` |
| `03_crossings.py` | Legal crossings, marked or not, and their category | steps 01–02, OSM crossings, `03_crossings_aerial_review.csv` | `03_crossings.gpkg` |
| `04_required_ramps.py` | Where ramps should be | step 03, street era, PBOT curbs, `04_curb_type.csv` | `04_required_ramps.gpkg` |
| `05_existing_ramps.py` | Where ramps are: RampNet and PBOT, with street-level checks | RampNet detections, panoramas, PBOT curb ramps, `05_single_source_ramps.csv` | `05_rampnet_ramps.gpkg`, `05_existing_ramps_pbot_vs_rampnet.gpkg`, `05_existing_ramps.gpkg` |
| `06_gap_analysis.py` | Required against existing, outcomes, accuracy | steps 03–05, `06_*.csv`, `02_no_sidewalk_sample.csv` | `06_gap_analysis.gpkg` |

## Running the pipeline

```
pip install geopandas pyogrio shapely pandas numpy
python scripts/pipeline/run_all.py
```

Outputs go to `outputs/`, which `.gitignore` keeps out of the repository.

**This repository does not yet contain everything the pipeline needs.** Two sets of inputs are held
until the paper is published:

- `data/hand_checks/` — the street-level review records. Steps 02 to 06 read these directly, so every
  manual decision has a recorded source rather than being written into the code.
- `data/detections/rampnet/` — the RampNet detections used by step 05.

Steps 01 and 01b run from what is here. The later steps will stop at the first missing file. Both sets
will be released with the paper, at which point the pipeline reproduces the published figures end to end.

## Inputs

- `data/raw/analysis_inputs/` — the exact source files the analysis read (see `data/raw/SOURCES.md`).
- `data/raw/OSM_Street.gpkg`, `data/raw/osm_sidewalk_raw_2026-11-14.gpkg` — OSM paths and crossing tags.
- `data/detections/gsv_metadata/` — the panorama list, with identifiers and capture dates.

## Review decisions written into the code

Two decisions made on the aerial imagery were not recorded in a hand-check file. They are written into
the scripts as named rules, with the reason given:

- **Step 01:** two PBOT lines where NE 150th Pl jogs across Glisan are a drafting connector, not a
  street, so they are excluded.
- **Step 02:** a short sidewalk piece at NE Holladay St and NE 160th Ave was treated as part of the
  intersection.

## Reproducing an earlier state

`GLENFAIR_STATE=before_final_check` rebuilds the state of steps 03 and 04 from before the final
street-level review of crossings, for comparison with the figures reported from that stage.

## Not included

- **Step 00, site selection.** It needs citywide census, parks, zoning and building data that is not
  stored here.
- **QGIS styles** and the README layers inside the published GeoPackages.

Tested with Python 3.13, geopandas 1.2.0, shapely 2.2.0, pandas 3.0.5, numpy 2.5.3, pyogrio 0.13.0.
