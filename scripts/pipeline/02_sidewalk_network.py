"""Step 02. Sidewalk network.

Samples both sides of every public street every 2 m and looks for a sidewalk in
four sources:
  PBOT sidewalk polygons 3-22 m from the centerline (yes / no on PBOT streets)
  OpenStreetMap sidewalk tags (yes / no / no data)
  PedPDX sidewalk completeness (BOTHSIDES = yes, NEITHERSIDE = no, ONESIDE = no data)
  Tile2Net sidewalk polygons, cleaned, gaps of 12 m or less filled (counts only as yes)
Status: 2+ sources yes = sidewalk, confirmed; 1 = sidewalk, one source;
covered and all no = no sidewalk; otherwise unknown.

Then applies the Street View review of every one-source stretch
(data/hand_checks/02_sidewalk_one_source.csv):
  no sidewalk -> missing; sidewalk -> confirmed; partly -> stays one source.
Side points lying inside another street's roadway are dropped, and one-source pieces
shorter than 8 m take the status of the neighbouring stretch.

Inputs:   outputs/01_street_skeleton.gpkg
          data/raw/analysis_inputs/  PBOT streets, sidewalks, curbs; PedPDX; OSM; Tile2Net
          data/raw/OSM_Street.gpkg   (off-street paths)
          data/hand_checks/02_sidewalk_one_source.csv
Output:   outputs/02_sidewalk_network_before_review.gpkg
          outputs/02_sidewalk_network.gpkg
          outputs/intermediate/02_*.pkl  (sample points and Tile2Net layers for step 03)
"""
import os
import numpy as np
import pandas as pd
import geopandas as gpd
import shapely
from collections import Counter, defaultdict
from shapely.geometry import Point, LineString
from shapely.ops import unary_union
from common import INPUTS, RAW, CHECKS, CRS, OUT, read, study_area, osm_ways, write, write_table, out_path

AREA = study_area()
INTER = os.path.join(OUT, 'intermediate'); os.makedirs(INTER, exist_ok=True)
MAIN = {'GLISAN', 'BURNSIDE', 'HALSEY', '162ND', '148TH'}

# ---- inputs ---------------------------------------------------------------------
st = read(os.path.join(INPUTS, 'pbot_streets_2026-11-07.gpkg'))
PBOT_SW = read(os.path.join(INPUTS, 'pbot_sidewalks_2026-11-07.gpkg'))
CURBS = read(os.path.join(INPUTS, 'pbot_curbs_2026-11-07.gpkg'))
PEDPDX = read(os.path.join(INPUTS, 'pedpdx_2026-11-08.gpkg'))
t2n = read(os.path.join(INPUTS, 'tile2net_glenfair_winter2024.gpkg'), 'polygons')
K = read(out_path('01_street_skeleton.gpkg'), 'skeleton_all')

# ---- Tile2Net cleaning ------------------------------------------------------------
# Rule A: a sidewalk must lie alongside a street (within 18 m of a residential
# centerline, 24 m of a main road). Specks under 3 m2 are dropped.
buf = unary_union([g.buffer(24 if n in MAIN else 18) for g, n in zip(st.geometry, st.STREETNAME)])
sw_clean = t2n[t2n.f_type == 'sidewalk'].copy()
sw_clean['geometry'] = sw_clean.geometry.intersection(buf); sw_clean = sw_clean[~sw_clean.is_empty]
sw_clean = sw_clean.explode(index_parts=False); sw_clean = sw_clean[sw_clean.area >= 3]
crosswalks = t2n[t2n.f_type == 'crosswalk'].copy()

# ---- OpenStreetMap sidewalk tags, as lines 8 m to each side of the street -----------
W, _ = osm_ways()
ways = []
for w in W.itertuples():
    t = w.tags
    if t.get('highway') not in ('residential', 'secondary', 'tertiary', 'unclassified', 'primary', 'living_street'):
        continue
    s = t.get('sidewalk'); L = t.get('sidewalk:left'); R = t.get('sidewalk:right'); B = t.get('sidewalk:both')
    left = right = None
    if s == 'both' or B in ('yes', 'separate'): left = right = True
    elif s in ('no', 'none') or B == 'no': left = right = False
    elif s == 'left': left, right = True, False
    elif s == 'right': left, right = False, True
    elif s == 'separate': left = right = True
    if L: left = L in ('yes', 'separate')
    if R: right = R in ('yes', 'separate')
    ways.append(dict(osm_id=str(w.osm_id), name=t.get('name'), highway=t['highway'], left=left, right=right, geometry=w.geometry))
OW = gpd.GeoDataFrame(ways, crs=CRS); OW = OW[OW.intersects(AREA.buffer(30))]
rows = []
for w in OW.itertuples():
    for side, sgn, val in (('left', 1, w.left), ('right', -1, w.right)):
        g = w.geometry.offset_curve(8 * sgn)
        if g.is_empty:
            continue
        rows.append(dict(osm_id=w.osm_id, street=w.name, highway=w.highway, side=side,
                         osm_sidewalk=('unknown' if val is None else 'yes' if val else 'no'), geometry=g))
osm_sides = gpd.GeoDataFrame(rows, crs=CRS); osm_sides['geometry'] = osm_sides.geometry.intersection(AREA.buffer(2))
osm_sides = osm_sides[~osm_sides.is_empty]

# ---- street skeleton and off-street paths ---------------------------------------------
K = K[K.in_study_skeleton].explode(ignore_index=True)
K['street'] = K.street.fillna('unnamed street').str.upper().str.replace('NORTHEAST ', 'NE ').str.replace(' AVENUE', ' AVE')
SK = K.assign(skeleton_source=np.where(K.match.eq('OSM only'), 'OSM only', 'OSM & PBOT'),
              road_class=np.where(K.street.str.contains('GLISAN|BURNSIDE|162ND|148TH'), 'main road', 'residential'))[['street', 'skeleton_source', 'road_class', 'ownership', 'geometry']]
H = read(os.path.join(RAW, 'OSM_Street.gpkg'))
paths = H[H.highway.isin(['footway', 'path', 'cycleway', 'steps']) & ~H.footway.eq('sidewalk')].copy()
paths['geometry'] = paths.geometry.intersection(AREA)      # the analysis used paths clipped to the study area
paths = paths[~paths.geometry.is_empty]

# ---- sample both sides every 2 m ----------------------------------------------------------
# ---- evidence layers
PBp=PBOT_SW; PB=unary_union(list(PBp.geometry.buffer(0.3))); shapely.prepare(PB)
T2=sw_clean; TS=unary_union(list(T2.geometry.buffer(0.3))); shapely.prepare(TS)
O=osm_sides
PP=PEDPDX
rows=[]
for sid,r in enumerate(SK.itertuples()):
    for li,line in enumerate(getattr(r.geometry,'geoms',[r.geometry])):
        L=line.length
        if L<4: continue
        for d in np.arange(1,L-1,2.0):
            p=line.interpolate(d); q=line.interpolate(min(d+.5,L)); q0=line.interpolate(max(d-.5,0))
            tx,ty=q.x-q0.x,q.y-q0.y; n=np.hypot(tx,ty) or 1
            for side,sgn in (('left',1),('right',-1)):
                nx,ny=-ty/n*sgn,tx/n*sgn; hp=ht=False
                for o in np.arange(3,22,0.75):
                    pt=Point(p.x+nx*o,p.y+ny*o); hp=hp or PB.contains(pt); ht=ht or TS.contains(pt)
                    if hp and ht: break
                rows.append(dict(seg=f'{sid}_{li}',d=d,street=r.street,ownership=r.ownership,road_class=r.road_class,skeleton_source=r.skeleton_source,side=side,
                    pbot=hp if (hp or r.skeleton_source=='OSM & PBOT') else None, t2n_raw=ht, px=p.x,py=p.y,geometry=Point(p.x+nx*8,p.y+ny*8)))

# ---- round street ends (cul-de-sac bulbs) and sharp bends (knuckles)
# Side lines offset from a centerline stop where the centerline stops, so the sidewalk that wraps
# around a turnaround bulb or the outside of a sharp bend is never sampled. Add arc samples there.
CB=CURBS; CBU=unary_union(list(CB.geometry)); shapely.prepare(CBU)
allL=[(l,r) for r in SK.itertuples() for l in getattr(r.geometry,'geoms',[r.geometry])]
deg=Counter((round(x,1),round(y,1)) for l,_ in allL for (x,y) in (l.coords[0],l.coords[-1]))
SKU=unary_union(list(SK.geometry))
def probe(cx,cy,ux,uy):
    hp=ht=False
    for o in np.arange(3,22,0.75):
        pt=Point(cx+ux*o,cy+uy*o); hp=hp or PB.contains(pt); ht=ht or TS.contains(pt)
        if hp and ht: break
    return hp,ht
def arc(cx,cy,a0,a1,r,tag,step=2.0):
    n=max(int(abs(a1-a0)*8/step),1)      # spacing 2 m measured at the 8 m display offset, like the straight sides
    out=[]
    for k in range(n+1):
        a=a0+(a1-a0)*k/n; ux,uy=np.cos(a),np.sin(a); hp,ht=probe(cx,cy,ux,uy)
        out.append(dict(seg=tag,d=k*step,street=r.street,ownership=r.ownership,road_class=r.road_class,skeleton_source=r.skeleton_source,side='around end',
            pbot=hp if (hp or r.skeleton_source=='OSM & PBOT') else None,t2n_raw=ht,px=cx,py=cy,geometry=Point(cx+ux*8,cy+uy*8)))
    return out
ncap=nbend=0
for i,(l,r) in enumerate(allL):
    if l.length<4: continue
    for end,prev in ((l.coords[-1],l.coords[-2]),(l.coords[0],l.coords[1])):
        if deg[(round(end[0],1),round(end[1],1))]!=1: continue
        e=Point(end)
        if SKU.difference(l).distance(e)<15: continue          # end sits next to another street: not a true dead end
        v=np.array(end)-np.array(prev); v=v/np.linalg.norm(v); a=np.arctan2(v[1],v[0])
        hits=sum(CBU.intersects(LineString([end,(end[0]+np.cos(a+t)*25,end[1]+np.sin(a+t)*25)])) for t in np.radians([-60,-30,0,30,60]))
        hb=sum(PB.intersects(LineString([end,(end[0]+np.cos(a+t)*22,end[1]+np.sin(a+t)*22)])) for t in np.radians([-60,-30,0,30,60]))
        if hits>=4 or hb>=4:                                    # curb or PBOT sidewalk wraps the end = turnaround bulb
            rows.extend(arc(end[0],end[1],a-np.pi/2,a+np.pi/2,r,f'cap_{i}_{round(end[0])}')); ncap+=1
    c=list(l.coords)
    for k in range(1,len(c)-1):
        v1=np.array(c[k])-np.array(c[k-1]); v2=np.array(c[k+1])-np.array(c[k])
        if np.linalg.norm(v1)<1 or np.linalg.norm(v2)<1: continue
        a1,a2=np.arctan2(v1[1],v1[0]),np.arctan2(v2[1],v2[0]); turn=(a2-a1+np.pi)%(2*np.pi)-np.pi
        if abs(turn)<np.radians(50): continue
        sgn=-1 if turn>0 else 1                                  # outer side of the bend
        rows.extend(arc(c[k][0],c[k][1],a1+sgn*np.pi/2,a2+sgn*np.pi/2,r,f'bend_{i}_{k}')); nbend+=1
# bends where two street lines meet at a node (e.g. NE 149th Pl turning into NE Davis Ct)
ends=defaultdict(list)
for i,(l,r) in enumerate(allL):
    c=list(l.coords)
    ends[(round(c[-1][0],1),round(c[-1][1],1))].append((np.array(c[-1])-np.array(c[-2]),r,'in'))
    ends[(round(c[0][0],1),round(c[0][1],1))].append((np.array(c[1])-np.array(c[0]),r,'out'))
for node,lst in ends.items():
    if len(lst)!=2: continue
    (v1,r1,d1),(v2,r2,d2)=lst
    if d1=='out': v1=-v1           # make v1 point into the node
    if d2=='in': v2=-v2            # make v2 point out of the node
    a1,a2=np.arctan2(v1[1],v1[0]),np.arctan2(v2[1],v2[0]); turn=(a2-a1+np.pi)%(2*np.pi)-np.pi
    if abs(turn)<np.radians(50): continue
    sgn=-1 if turn>0 else 1
    r=r1; rows.extend(arc(node[0],node[1],a1+sgn*np.pi/2,a2+sgn*np.pi/2,r,f'bend_n{round(node[0])}')); nbend+=1
print('round ends added',ncap,'sharp bends added',nbend)
S=gpd.GeoDataFrame(rows,crs=32610); S=S[S.within(AREA)].copy()
# Tile2Net gap fill along each side (<=12 m gaps), drop runs <4 m
def fill(v,gap=6,minrun=2):
    v=v.copy(); idx=np.where(v)[0]
    for a,b in zip(idx[:-1],idx[1:]):
        if 1<b-a<=gap: v[a:b]=True
    out=v.copy(); i=0
    while i<len(v):
        if v[i]:
            j=i
            while j<len(v) and v[j]: j+=1
            if j-i<minrun: out[i:j]=False
            i=j
        else: i+=1
    return out
S=S.sort_values(['seg','side','d']); S['t2n']=S.groupby(['seg','side'])['t2n_raw'].transform(lambda s: fill(s.values.astype(bool)))
j=gpd.sjoin_nearest(S[['geometry']],O[['osm_sidewalk','geometry']],how='left',max_distance=7); j=j[~j.index.duplicated()]
S['osm']=j.osm_sidewalk.map({'yes':True,'no':False})
cl=gpd.GeoDataFrame(S[['px','py']],geometry=gpd.points_from_xy(S['px'],S['py']),crs=32610)
jp=gpd.sjoin_nearest(cl,PP[['SidewalkCompleteness','geometry']],how='left',max_distance=10); jp=jp[~jp.index.duplicated()]
S['pedpdx']=jp.SidewalkCompleteness.map({'BOTHSIDES':True,'NEITHERSIDE':False})   # ONESIDE = side unknown -> no evidence
# ---- Step 3 final status
pb=S.pbot.map({True:1,False:0}); os_=S.osm.map({True:1,False:0}); pp=S.pedpdx.map({True:1,False:0})
yes=pb.fillna(0)+os_.fillna(0)+pp.fillna(0)+S.t2n.astype(int)
no_cover=pb.notna()|os_.notna()|pp.notna()
S['n_sources_yes']=yes.astype(int)
S['status']=np.select([yes>=2,yes==1,no_cover],['sidewalk, confirmed','sidewalk, one source','no sidewalk'],'unknown')
S['evidence']=[ ' '.join(k for k,v in (('PBOT',a),('OSM',b),('PedPDX',c),('Tile2Net',dd)) if v is True) for a,b,c,dd in zip(S.pbot,S.osm,S.pedpdx,S.t2n)]

# ---- build the network lines from the sample points ----------------------------------------
CAT = {'sidewalk, confirmed': 'Sidewalk, confirmed (2+ sources)', 'sidewalk, one source': 'Sidewalk, one source (check)',
       'no sidewalk': 'No sidewalk (missing)'}
ORDER = ['Sidewalk, confirmed (2+ sources)', 'Sidewalk, one source (check)', 'No sidewalk (missing)',
         'Private street or driveway (excluded)', 'Off-street path']


def network(S, reviewed):
    """Join consecutive sample points with the same status into lines; add private streets and paths."""
    S = S.sort_values(['seg', 'side', 'd'])
    rows = []
    for (seg, side), g in S.groupby(['seg', 'side']):
        run = []; cur = None; prev = None; meta = None

        def flush():
            if len(run) >= 2:
                rows.append(dict(**meta, geometry=LineString([(p.x, p.y) for p in run])))
        for r in g.itertuples():
            key = (r.status, r.evidence, r.review) if reviewed else (r.status, r.evidence)
            if cur is None or (key == cur and r.d - prev <= 2.5):
                run.append(r.geometry)
            else:
                flush(); run = [r.geometry]
            cur = key; prev = r.d
            meta = dict(category=CAT[r.status], street=r.street, road_class=r.road_class, side=side,
                        sources_saying_yes=r.evidence if r.status != 'no sidewalk' else 'none', n_sources_yes=int(r.n_sources_yes),
                        pbot={True: 'yes', False: 'no'}.get(r.pbot, 'no data'), osm={True: 'yes', False: 'no'}.get(r.osm, 'no data'),
                        pedpdx={True: 'yes', False: 'no'}.get(r.pedpdx, 'no data'), tile2net='detected' if r.t2n else 'not detected')
            if reviewed:
                meta['street_view_review'] = r.review
        flush()
    L = gpd.GeoDataFrame(rows, crs=CRS)
    Kall = read(out_path('01_street_skeleton.gpkg'), 'skeleton_all')
    pr = Kall[~Kall.in_study_skeleton].copy(); pr['geometry'] = pr.geometry.intersection(AREA.buffer(2))
    pr = pr[~pr.geometry.is_empty & (pr.length > 3)]
    pr = gpd.GeoDataFrame(dict(category='Private street or driveway (excluded)', street=pr.street,
                               road_class=pr.osm_kind.fillna('PBOT private'), note=pr.ownership_basis, geometry=pr.geometry), crs=CRS)
    op = paths.copy(); op['geometry'] = op.geometry.intersection(AREA.buffer(2)); op = op[~op.geometry.is_empty & (op.length > 3)]
    op = gpd.GeoDataFrame(dict(category='Off-street path', street=op['name'], road_class='OSM ' + op.highway, geometry=op.geometry), crs=CRS)
    F = pd.concat([L, pr, op], ignore_index=True); F = gpd.GeoDataFrame(F, geometry='geometry', crs=CRS).explode(ignore_index=True)
    F['length_m'] = F.length.round(1)
    F['category'] = pd.Categorical(F.category, ORDER); F = F.sort_values('category'); F['category'] = F.category.astype(str)
    return F


def metrics(S):
    km = lambda m: m.sum() * 2 / 1000

    def met(d):
        tot = len(d) * 2 / 1000; sw = km(d.status.str.startswith('sidewalk')); conf = km(d.status == 'sidewalk, confirmed')
        return dict(street_side_km=round(tot, 2), sidewalk_km=round(sw, 2), missing_km=round(tot - sw, 2),
                    completeness_pct=round(100 * sw / tot, 1), confirmed_km=round(conf, 2), one_source_km=round(sw - conf, 2),
                    confirmed_share_of_sidewalk_pct=round(100 * conf / sw, 1))
    M = pd.DataFrame({'all public streets': met(S), 'residential': met(S[S.road_class == 'residential']),
                      'main roads': met(S[S.road_class == 'main road'])}).T
    return M.reset_index().rename(columns={'index': 'group'})


def save(F, S, name):
    if os.path.exists(out_path(name)):
        os.remove(out_path(name))
    write(F, name, 'sidewalk_network', web=True)
    write(gpd.GeoDataFrame(dict(name=['Glenfair study area']), geometry=[AREA], crs=CRS), name, 'study_area', web=True)
    write_table(metrics(S), name, 'summary_metrics')


S['review'] = ''
before = network(S, reviewed=False)
save(before, S, '02_sidewalk_network_before_review.gpkg')

# ---- one-source stretches to check in Street View ----------------------------------------
# Read back from the saved file, as in the study: the stretches were built from the published layer.
before = read(out_path('02_sidewalk_network_before_review.gpkg'), 'sidewalk_network')
O1 = before[before.category.str.startswith('Sidewalk, one')]
rows = []
for (stn, side), grp in O1.groupby(['street', 'side']):
    blobs = unary_union(grp.geometry.buffer(8)); blobs = getattr(blobs, 'geoms', [blobs])
    for bl in blobs:
        part = grp[grp.intersects(bl)]
        srcs = part.groupby('sources_saying_yes').length_m.sum().sort_values(ascending=False)
        rows.append(dict(street=stn, side=side, length_m=round(part.length_m.sum(), 1), source=srcs.index[0],
                         geometry=unary_union(part.geometry)))
T = gpd.GeoDataFrame(rows, crs=CRS)
T['mid'] = [g.interpolate(.5, normalized=True) if g.geom_type == 'LineString' else shapely.ops.nearest_points(g, g.centroid)[0] for g in T.geometry]
# A stretch is 'inside another roadway' when most of its sample points fall inside the
# roadway of a crossing street (an artefact at intersections, not a real sidewalk to check).
S = S.reset_index(drop=True)
MAINF = {'NE GLISAN ST', 'E BURNSIDE ST', 'NE 148TH AVE', 'NE 162ND AVE'}
inroad = np.zeros(len(S), bool)
for stn, g in K.groupby('street'):
    zone = g.geometry.buffer(11 if stn.upper() in MAINF else 6).union_all()
    inroad |= ((S.street != stn) & S.within(zone)).values
one = S.status == 'sidewalk, one source'
share = []
for r in T.itertuples():
    m = one & (S.street == r.street) & (S.side == r.side) & (S.distance(r.geometry) < 0.5)
    share.append(inroad[m.values].mean() if m.any() else 0)
inside = np.array(share) > 0.5
# Review decision: the 4 m piece on the right side of NE Holladay St where it meets NE 160th Ave
# (half its points inside the 160th roadway) was also treated as inside another roadway.
HOLLADAY_160TH = Point(539136.4, 5041943.8)
inside |= (T.street.eq('NE HOLLADAY ST') & T.side.eq('right') & (T.length_m < 8) & (T.distance(HOLLADAY_160TH) < 15)).values
T['check'] = np.where(inside, 'inside another roadway', np.where(T.length_m >= 8, 'check', 'short piece'))
T = T.sort_values(['check', 'street', 'mid'], key=lambda s: s if s.name != 'mid' else s.map(lambda p: -p.y)).reset_index(drop=True)
T['stretch_id'] = [f"S{i + 1:02d}" for i in range(len(T))]

# ---- apply the Street View review ----------------------------------------------------------
review = pd.read_csv(os.path.join(CHECKS, '02_sidewalk_one_source.csv')).set_index('check_id')
chk = T[T.check == 'check']
assert len(chk) == len(review), 'the stretches to check no longer match the hand-check file'
for r in chk.itertuples():          # safety: each answer must belong to the same street, side and length
    h = review.loc[r.stretch_id]
    assert h.street.upper() == r.street.upper() and h.side == r.side and abs(h.length_m - r.length_m) <= 1, r.stretch_id

# 1. drop side points that lie inside another street's roadway (pieces inside intersections)
S = S[~inroad].reset_index(drop=True)
# 2. the review answers
one = S.status == 'sidewalk, one source'
for r in chk.itertuples():
    m = one & (S.street == r.street) & (S.side == r.side) & (S.distance(r.geometry) < 0.5)
    v = review.loc[r.stretch_id, 'answer']
    if v == 'no sidewalk':
        S.loc[m, ['status', 'review']] = ['no sidewalk', 'Street View 2026-11-15: no sidewalk']
    elif v == 'sidewalk':
        S.loc[m, ['status', 'review']] = ['sidewalk, confirmed', 'Street View 2026-11-15: sidewalk']
        S.loc[m, 'evidence'] = S.loc[m, 'evidence'] + ' + Street View'
    elif v == 'partly':
        S.loc[m, 'review'] = 'Street View 2026-11-15: partly'
# 3. short one-source pieces follow the neighbouring stretch
one = (S.status == 'sidewalk, one source') & (S.review == '')
for r in T[T.check == 'short piece'].itertuples():
    m = one & (S.street == r.street) & (S.side == r.side) & (S.distance(r.geometry) < 0.5)
    if not m.any():
        continue
    seg = S.loc[m, 'seg'].iloc[0]; ds = S.loc[m, 'd']
    nb = S[(S.seg == seg) & (S.side == r.side) & ~m & (S.status != 'sidewalk, one source')]
    if not len(nb):
        continue
    nb = nb.assign(gap=np.minimum((nb.d - ds.min()).abs(), (nb.d - ds.max()).abs())).sort_values('gap')
    if nb.gap.iloc[0] > 6:
        continue
    stt = nb.status.iloc[0]
    S.loc[m, ['status', 'review']] = [stt, 'short piece: follows neighbouring ' + ('sidewalk' if stt.startswith('sidewalk') else 'missing stretch')]
    if stt == 'no sidewalk':
        S.loc[m, 'evidence'] = ''

after = network(S, reviewed=True)
save(after, S, '02_sidewalk_network.gpkg')

# ---- hand-over to step 03 ---------------------------------------------------------------------
S.to_pickle(os.path.join(INTER, '02_points_reviewed.pkl'))
sw_clean.to_pickle(os.path.join(INTER, '02_tile2net_sidewalks.pkl'))
crosswalks.to_pickle(os.path.join(INTER, '02_tile2net_crosswalks.pkl'))
osm_sides.to_pickle(os.path.join(INTER, '02_osm_sides.pkl'))
print(metrics(S).to_string(index=False))
