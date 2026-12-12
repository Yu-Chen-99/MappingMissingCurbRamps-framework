# Data Sources

Public data used as input to the pipeline. File names follow the original downloads.

**Clipping.** Citywide downloads are clipped to the study area plus a 150 m buffer, so the repository
stays small. Nothing else in the data was changed; the full files can be downloaded again from the
links below. All files in this directory are in WGS 84 (EPSG:4326).

## Files in this directory

| File | Source | Downloaded | Used in step |
|---|---|---|---|
| `study_area.geojson` | Study area boundary: NE 148th Ave, E Burnside St, NE 162nd Ave, NE Holladay St (0.949 km²) | 2026-11-07 | All |
| `OSM_Street.gpkg` | OpenStreetMap streets and paths, extract made in QGIS. Read for off-street paths. | 2026-11-05 | 02 |
| `osm_sidewalk_raw_2026-11-14.gpkg` | OpenStreetMap API, study area plus 150 m. Crossing lines and kerb points. See the README layer inside the file. | 2026-11-14 | 03 |

## analysis_inputs/

The exact files the analysis reads. These differ slightly in extent and date from equivalent QGIS
downloads, so the pipeline uses these rather than the files above. All GeoPackages here are in
UTM zone 10N (EPSG:32610), the coordinate system used throughout the analysis.

| File | Source | Downloaded | Used in step |
|---|---|---|---|
| `study_area_utm.gpkg` | Study area, same boundary as `study_area.geojson` | 2026-11-07 | All |
| `osm_2026-11-07.osm` | OpenStreetMap API download for a box around the study area (raw OSM XML) | 2026-11-07 | 01, 02 |
| `pbot_streets_2026-11-07.gpkg` | PBOT Transportation MapServer, layer 68 (streets), study area plus about 60 m | 2026-11-07 | 01, 02 |
| `pbot_sidewalks_2026-11-07.gpkg` | PBOT Transportation MapServer, layer 77 (sidewalks) | 2026-11-07 | 02, 03 |
| `pbot_curbs_2026-11-07.gpkg` | PBOT Transportation MapServer, layer 74 (curbs) | 2026-11-07 | 02, 04 |
| `pbot_curb_ramps_2026-09-13.gpkg` | City of Portland Curb Ramps near the study area | 2026-09-13 | 05 |
| `pedpdx_2026-11-08.gpkg` | PedPDX sidewalk completeness lines near the study area | 2026-11-08 | 02 |
| `building_year_built_2026-11-07.csv` | Building Footprints (year built, size, centroid), within 300 m | 2026-11-07 | 01b, street era in 06 |
| `tile2net_glenfair_winter2024.gpkg` | Tile2Net segmentation output, Winter 2024 aerial imagery | 2026-11-07 | 02, 03 |
| `panorama_headings.csv` | Camera heading for each panorama | 2026-11-15 | 05 |

## Site selection

Step 00 used three additional datasets to choose the study area. They are not included here, as they
played no part in the analysis itself.

| Data | Source | Downloaded |
|---|---|---|
| Disability and age by census tract | American Community Survey 5-year estimates, tables B18101 and B18105 | 2026-11-07 |
| Parks | City of Portland, Parks boundaries | 2026-11-07 |
| Building year built | City of Portland, Building Footprints | 2026-11-07 |

## Links

- Portland GIS Open Data portal: https://gis-pdx.opendata.arcgis.com/
- Curb Ramps: https://gis-pdx.opendata.arcgis.com/datasets/PDX::curb-ramps/about
- PedPDX: https://www.portland.gov/transportation/planning/pedpdx
- OpenStreetMap: https://www.openstreetmap.org/
- Tile2Net: https://github.com/VIDA-NYU/tile2net

## Licenses and attribution

- **City of Portland data** — Portland open data terms.
- **OpenStreetMap** — © OpenStreetMap contributors, available under the Open Database License
  (ODbL 1.0). https://www.openstreetmap.org/copyright
  The OSM files include the last editor of each feature, as published by OSM.

## Not included

**Google Street View panoramas.** Google's terms of service do not permit redistribution, so no
imagery is stored in this repository. Panorama identifiers, capture dates and camera headings are
included, and `scripts/colab/download_panoramas.py` retrieves the images.

**RampNet detections, hand-verification records and analysis results** are held pending publication
and will be released with the paper.
