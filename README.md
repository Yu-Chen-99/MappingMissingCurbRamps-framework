# Missing Curb Ramps: A Multi-Source Framework (Glenfair Pilot, Portland, OR)

A **multi-source** framework for finding curb ramps that are **missing**, not just the ones that exist. It derives
where ramps **should** be from the street, sidewalk and crossing network together with accessibility rules, then
compares that with where ramps **are**, using municipal records, computer vision and street-level review. No single
dataset is treated as ground truth: every step reconciles several, and the disagreements between them are where the
work happens.

> **Status:** Method release, December 2026. Neighborhood-scale pilot complete; city-scale work in progress.
> Analysis outputs and results are held pending publication. An abstract based on this work has been accepted for
> poster presentation at CELA 2027 (Denver, March 17–20, 2027); the full paper is in preparation.

---

## Why this matters

Most curb ramp detection asks *"where are the ramps?"* That misses the question accessibility actually turns on:
*"where should ramps be, and are they missing?"* A missing ramp leaves no trace in an image. It can only be found
by first establishing where a ramp is expected.

The framework answers this in three moves:

1. **Required** — derive every position a ramp should occupy, from the pedestrian network and accessibility rules.
2. **Existing** — find the ramps that are there, using more than one source.
3. **Gap** — compare the two, position by position.

## Study area

**Glenfair, East Portland** — bounded by NE 148th Ave, E Burnside St, NE 162nd Ave and NE Holladay St, including
Glenfair Park. Roughly 1 km², public streets only. This is a pilot; the method is designed to scale, and
city-scale application is in progress.

## Framework

![Framework diagram](docs/framework.png)

| Step | What it does | Main sources |
|---|---|---|
| 00 Site selection | Choose a pilot neighborhood | Portland open data |
| 01 Street skeleton | Map public streets, excluding private lanes and driveways | PBOT centerlines, OpenStreetMap |
| 02 Sidewalk network | Determine where sidewalks exist, both sides of every street | PBOT, OSM, PedPDX, Tile2Net |
| 03 Crossings | Generate legal crossings at every intersection leg (ORS 801.220) | Street skeleton, Tile2Net, OSM |
| 04 Required ramps | Place one ramp position at each crossing end (PROWAG R203.6.1) | Steps 02 and 03 |
| 05 Existing ramps | Find ramps from municipal records and computer vision | PBOT Curb Ramps, RampNet, Street View |
| 06 Gap analysis | Compare required against existing | Steps 04 and 05 |

## Key design choices

These are the decisions that make the framework work. Reasoning is in [`docs/decisions.md`](docs/decisions.md).

- **Absence is defined relationally.** A missing ramp is a position where one is *required* by ADA/PROWAG and
  *none is detected*. Detection alone cannot establish absence.
- **Positions, not corners.** A corner may need two ramps facing different crossings. One ramp does not serve
  both directions, so the unit of analysis is the ramp position, not the corner.
- **Required versus deferred.** A ramp is required where a crossing joins two sidewalks. Where a sidewalk is
  missing at either end, the ramp is *deferred* — the sidewalk has to come first. Separating these keeps the
  compliance question distinct from the network-completeness question.
- **Humans check disagreements only.** Where sources agree, the result is accepted. Where they disagree, a person
  reviews street-level imagery. This keeps human effort proportional to uncertainty rather than to area, which is
  what allows the method to scale beyond a single neighborhood.

Threshold values appear in the code. Their justification and sensitivity analysis are in the paper.

## What is in this repository

```
├── docs/        framework diagram, design decisions
├── data/
│   ├── raw/     public source data clipped to the study area (see SOURCES.md)
│   └── detections/gsv_metadata/   panorama IDs and capture dates
└── scripts/
    ├── colab/     panorama download, image check, RampNet inference
    └── pipeline/  one script per step (01–06), plus shared settings and a runner
```

**Not yet included.** RampNet detections, hand-verification records, derived layers, result tables and maps are
held until the paper is published. The pipeline scripts are therefore readable but will not reproduce the
published figures from this repository alone. All will be released with the paper.

**Street View imagery is not included** and will not be. Google's terms do not permit redistribution. The panorama
IDs in `data/detections/gsv_metadata/` and the download script in `scripts/colab/` allow anyone to fetch their own.

## Data sources

- Portland Bureau of Transportation (PBOT) — street centerlines, sidewalks, curb ramps. Portland open data.
- OpenStreetMap contributors — © OpenStreetMap contributors, licensed under ODbL.
- PedPDX sidewalk completeness — City of Portland.
- Tile2Net sidewalk and crosswalk segmentation, Winter 2024 aerial imagery.
- Google Street View panoramas (metadata only in this repository).
- RampNet curb ramp detector, Project Sidewalk.

Links and access dates are in [`data/raw/SOURCES.md`](data/raw/SOURCES.md).

## Tools and models

- **Tile2Net** — sidewalk and crosswalk segmentation from aerial imagery.
  [Code](https://github.com/VIDA-NYU/tile2net).
  Hosseini, M., Sevtsuk, A., Miranda, F., Cesar, R. M., Jr., & Silva, C. T. (2023). Mapping the walk: A scalable
  computer vision approach for generating sidewalk network datasets from aerial imagery.
  *Computers, Environment and Urban Systems, 101*, 101950.
- **RampNet** — curb ramp detection in street-level panoramas.
  [Code](https://github.com/ProjectSidewalk/RampNet) ·
  [Model](https://huggingface.co/projectsidewalk/rampnet-model).
  O'Meara, J. S., Hwang, J., Wang, Z., Saugstad, M., & Froehlich, J. E. (2025). RampNet: A two-stage pipeline for
  bootstrapping curb ramp detection in streetscape images from open government metadata. *ICCV Workshops*.
- **streetview** (Python) — Street View capture dates. https://github.com/robolyst/streetview

## Limitations

- Generated crossings sit farther from the corner than built crosswalks. Outcomes are unaffected because ramps
  are matched by corner, but crossing placement is a target for future work.
- Positions deferred for a missing sidewalk were not individually hand-verified.
- PBOT records and RampNet are not fully independent: RampNet was trained in part on municipal records.
- Ramp compliance — running slope, landings, detectable warnings — was not assessed. "Ramp present" means a ramp
  exists, not that it meets standards.
- Imagery capture dates vary, so recent construction may be missed.
- Results come from one neighborhood and are not yet tested at city scale.

## Citation

If this framework is useful to your work, please cite the paper in preparation:

> Chen, Y., & Zhou, Y. (in preparation). *Required Versus Detected: A Multi-Source Framework for Mapping Missing
> Curb Ramps and Prioritizing Barrier Removal at Neighborhood Scale.*

## Team

- **Yu Chen** — research lead: framework, analysis, pipeline, writing
- **Yuye Zhou** (UC Berkeley) — co-author: pipeline review, editing, issue reporting

## License

Code is released under the MIT License. Documentation is released under CC BY 4.0.
Source data remains under the licenses of its original providers.
