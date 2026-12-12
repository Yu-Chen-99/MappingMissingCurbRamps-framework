"""Shared settings and helpers for the Glenfair pipeline (steps 01 to 06).

Every step reads its inputs from data/ and from earlier steps' output in outputs/,
and writes its own GeoPackage to outputs/. Run the steps in order from the top
folder of the repository, for example:  python scripts/pipeline/01_street_skeleton.py
"""
import os
import xml.etree.ElementTree as ET
import geopandas as gpd
import pandas as pd
import pyogrio
from shapely.geometry import LineString, Point

# ---- folders ---------------------------------------------------------------
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
RAW = os.path.join(ROOT, 'data', 'raw')
INPUTS = os.path.join(RAW, 'analysis_inputs')
DETECTIONS = os.path.join(ROOT, 'data', 'detections')
CHECKS = os.path.join(ROOT, 'data', 'hand_checks')
OUT = os.environ.get('GLENFAIR_OUT', os.path.join(ROOT, 'outputs'))
# Set GLENFAIR_STATE=before_final_check to rebuild the earlier state published in results/layers
# for 03 and 04 (before the Street View check of crossings on 2026-11-15 evening).
STATE = os.environ.get('GLENFAIR_STATE', 'final')
os.makedirs(OUT, exist_ok=True)

CRS = 32610          # UTM zone 10N, metres. All analysis is done in this system.
WEB = 4326           # WGS 84, used for the published layers

# Main roads: arterials that bound or cross the study area
MAIN_ROADS = 'GLISAN|BURNSIDE|162ND|148TH'


def study_area():
    """The study area polygon in UTM metres."""
    return gpd.read_file(os.path.join(INPUTS, 'study_area_utm.gpkg')).geometry.iloc[0]


def read(path, layer=None):
    """Read a layer and return it in UTM metres."""
    g = gpd.read_file(path, layer=layer)
    return g.to_crs(CRS) if g.crs is not None and g.crs.to_epsg() != CRS else g.set_crs(CRS, allow_override=True)


def out_path(name):
    return os.path.join(OUT, name)


def write(gdf, name, layer, web=False):
    """Write one layer to outputs/<name>. web=True writes it in WGS 84 like the published files."""
    g = gdf.to_crs(WEB) if web else gdf
    g.to_file(out_path(name), layer=layer, driver='GPKG')


def write_table(df, name, layer):
    pyogrio.write_dataframe(df, out_path(name), layer=layer, driver='GPKG')


def osm_ways(path=os.path.join(INPUTS, 'osm_2026-11-07.osm')):
    """Parse the OpenStreetMap download into (ways with all tags, nodes with tags)."""
    root = ET.parse(path).getroot()
    nodes = {n.get('id'): (float(n.get('lon')), float(n.get('lat'))) for n in root.iter('node')}
    ways = []
    for w in root.iter('way'):
        t = {x.get('k'): x.get('v') for x in w.iter('tag')}
        if 'highway' not in t:
            continue
        c = [nodes[n.get('ref')] for n in w.iter('nd') if n.get('ref') in nodes]
        if len(c) < 2:
            continue
        ways.append(dict(osm_id=int(w.get('id')), tags=t, geometry=LineString(c)))
    pts = []
    for n in root.iter('node'):
        t = {x.get('k'): x.get('v') for x in n.iter('tag')}
        if t:
            pts.append(dict(osm_id=n.get('id'), tags=t, geometry=Point(nodes[n.get('id')])))
    W = gpd.GeoDataFrame(ways, crs=WEB).to_crs(CRS)
    P = gpd.GeoDataFrame(pts, crs=WEB).to_crs(CRS)
    return W, P
