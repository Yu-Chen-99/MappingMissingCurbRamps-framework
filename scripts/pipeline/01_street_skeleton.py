"""Step 01. Public street skeleton.

Combines PBOT street centerlines with OpenStreetMap. Each street is sampled every
2 m: where a road from the other source runs within 9 m in the same direction, the
two sources agree. Agreed parts keep the PBOT geometry; OSM-only parts are added.
Ownership follows PBOT street type codes (1700 and above = private); for OSM-only
parts, service roads and access=private/no/customers count as private.

Inputs:   data/raw/analysis_inputs/pbot_streets_2026-11-07.gpkg
          data/raw/analysis_inputs/osm_2026-11-07.osm
Output:   outputs/01_street_skeleton.gpkg
            study_street_skeleton   public streets used by the study (WGS 84, as published)
            skeleton_all            every street piece with its source and ownership (UTM)
"""
import numpy as np
import geopandas as gpd
from shapely.ops import substring
from common import INPUTS, CRS, read, study_area, osm_ways, write, out_path
import os

AREA = study_area()
CLIP = AREA.buffer(30)

# ---- inputs ------------------------------------------------------------------
st = read(os.path.join(INPUTS, 'pbot_streets_2026-11-07.gpkg'))
st = st[st.intersects(CLIP)].explode(ignore_index=True)

W, _ = osm_ways()
for k in ['name', 'highway', 'service', 'access']:
    W[k] = W.tags.apply(lambda t: t.get(k))
ROADS = ['motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential', 'living_street', 'service', 'track']
H = W[W.highway.isin(ROADS) & W.intersects(CLIP)].explode(ignore_index=True)
H['geometry'] = H.geometry.intersection(CLIP.buffer(40))
H = H[~H.geometry.is_empty].explode(ignore_index=True)

# ---- ownership rules -----------------------------------------------------------
TYP = {1300: 'Primary arterial', 1400: 'Secondary arterial', 1450: 'Major residential', 1500: 'Minor residential',
       1521: 'Local connector', 1600: 'Alley', 1700: 'Private named road, private right-of-way',
       1740: 'Private street with address', 1750: 'Private named driveway', 1760: 'Private road, no name or address',
       1780: 'Private street, planned (retired code)', 1800: 'Unnamed private road, private right-of-way',
       1850: 'Unnamed private driveway'}


def pb_own(t):
    return 'private' if t >= 1700 else 'public'


def osm_own(r):
    if r.access in ('private', 'no', 'customers'):
        return 'private'
    if r.highway == 'service':
        return 'private'       # driveways, parking aisles, untagged service lanes
    return 'public'


def osm_kind(r):
    if r.highway != 'service':
        return f'OSM {r.highway}'
    return f"OSM service ({r.service})" if isinstance(r.service, str) else 'OSM service (untagged)'


# ---- matching the two sources ---------------------------------------------------
def bearing(line, d):
    a = line.interpolate(max(d - 1, 0)); b = line.interpolate(min(d + 1, line.length))
    return np.degrees(np.arctan2(b.y - a.y, b.x - a.x)) % 180


def matched(line, other, tol=9, ang=30):
    """For each 2 m sample: is there a road in `other` within tol m running in the same direction?"""
    out = []
    for d in np.arange(1, line.length, 2.0):
        p = line.interpolate(d); bi = bearing(line, d); ok = False
        for j in other.sindex.query(p.buffer(tol)):
            g = other.geometry.iloc[j]
            if g.distance(p) <= tol:
                dd = g.project(p); diff = abs(bearing(g, dd) - bi); diff = min(diff, 180 - diff)
                if diff <= ang:
                    ok = True; break
        out.append((d, ok))
    return out


def runs(line, flags, minlen=6):
    """Split a line into runs of equal flag; runs shorter than minlen join their neighbour."""
    if not flags:
        return []
    seq = []; cur = flags[0][1]; start = 0
    for d, f in flags:
        if f != cur:
            seq.append([start, d - 1, cur]); start = d - 1; cur = f
    seq.append([start, line.length, cur])
    changed = True
    while changed and len(seq) > 1:
        changed = False
        for i, (a, b, f) in enumerate(seq):
            if b - a < minlen:
                k = i - 1 if i > 0 else i + 1
                seq[k][0] = min(seq[k][0], a); seq[k][1] = max(seq[k][1], b); seq.pop(i); changed = True; break
        m = [seq[0]]
        for s in seq[1:]:
            if s[2] == m[-1][2]:
                m[-1][1] = s[1]
            else:
                m.append(s)
        seq = m
    return [(substring(line, a, b), f) for a, b, f in seq]


rows = []
for r in st.itertuples():
    for g, ok in runs(r.geometry, matched(r.geometry, H)):
        rows.append(dict(match='OSM & PBOT agree' if ok else 'PBOT only', street=r.FULL_NAME, pbot_type_code=int(r.TYPE),
                         pbot_type_meaning=TYP.get(int(r.TYPE), 'other'), ownership=pb_own(r.TYPE),
                         ownership_basis=f'PBOT TYPE {int(r.TYPE)}',
                         jurisdiction=r.LEFT_JUR if r.LEFT_JUR == r.RIGHT_JUR else f'{r.LEFT_JUR}/{r.RIGHT_JUR}', geometry=g))
for r in H.itertuples():
    for g, ok in runs(r.geometry, matched(r.geometry, st)):
        if ok:
            continue           # agreed parts are already drawn from the PBOT geometry
        rows.append(dict(match='OSM only', street=r.name if isinstance(r.name, str) else None, osm_id=int(r.osm_id),
                         osm_kind=osm_kind(r), osm_access=r.access, ownership=osm_own(r),
                         ownership_basis=f"OSM highway={r.highway}" + (f", service={r.service}" if isinstance(r.service, str) else '')
                         + (f", access={r.access}" if isinstance(r.access, str) else ''), geometry=g))
K = gpd.GeoDataFrame(rows, crs=CRS)

# OSM attributes for the agreed parts (nearest parallel OSM way) and an ownership cross-check
ag = K.match.eq('OSM & PBOT agree')
for i in K[ag].index:
    g = K.geometry[i]; p = g.interpolate(.5, normalized=True); c = H.iloc[list(H.sindex.query(p.buffer(9)))]
    if len(c):
        c = c.assign(_d=c.distance(p) + np.where(c.highway.eq('service'), 15, 0)); o = c.loc[c._d.idxmin()]
        K.loc[i, 'osm_id'] = int(o.osm_id); K.loc[i, 'osm_kind'] = osm_kind(o); K.loc[i, 'osm_access'] = o.access
        oo = osm_own(o)
        K.loc[i, 'ownership_check'] = 'PBOT and OSM agree' if oo == K.ownership[i] else f'differs: OSM suggests {oo}'
K = K[K.length >= 3].copy()
K['category'] = K.match + ', ' + K.ownership

# ---- trim to the study area -------------------------------------------------------
# Keep 15 m beyond the boundary, so streets meeting the boundary roads reach them.
K['geometry'] = K.geometry.intersection(AREA.buffer(15))
K = K[~K.geometry.is_empty].explode(ignore_index=True)
K = K[K.length >= 1].copy()                       # drop slivers left by the trim
K['length_m'] = K.length.round(1)

# ---- review decisions ----------------------------------------------------------------
# Two PBOT-only pieces where NE 150th Pl jogs across Glisan are a drafting connector,
# not a street (checked on the aerial).
K['note'] = None
CONNECTOR = 'PBOT connector drawn across the Glisan roadway where 150th Pl jogs; not a separate street'
jog = (K.match.eq('PBOT only') & K.street.eq('NE 150TH PL') & K.ownership.eq('public'))
K.loc[jog, 'note'] = CONNECTOR
PRIVATE_NOTE = 'PBOT TYPE 1700 (private); OSM tags residential. Excluded: ownership follows PBOT.'
K.loc[K.ownership_check.astype(str).str.startswith('differs: OSM suggests public') & K.pbot_type_code.eq(1700), 'note'] = PRIVATE_NOTE
K['in_study_skeleton'] = K.ownership.eq('public') & K.note.isna()

# ---- output -------------------------------------------------------------------------
if os.path.exists(out_path('01_street_skeleton.gpkg')):
    os.remove(out_path('01_street_skeleton.gpkg'))
SOURCE = {'OSM & PBOT agree, public': 'Agreed (OSM & PBOT)', 'OSM only, public': 'OSM only', 'PBOT only, public': 'PBOT only'}
used = K[K.in_study_skeleton].copy()
used['source'] = used.category.map(SOURCE)
F = used[['street', 'source', 'ownership', 'ownership_basis', 'pbot_type_code', 'osm_id', 'osm_kind', 'note', 'length_m', 'geometry']]
write(F, '01_street_skeleton.gpkg', 'study_street_skeleton', web=True)
write(K, '01_street_skeleton.gpkg', 'skeleton_all')

print(f"Street pieces: {len(K)}; in the study skeleton: {len(used)} ({used.length.sum() / 1000:.2f} km)")
print(used.source.value_counts().to_string())
