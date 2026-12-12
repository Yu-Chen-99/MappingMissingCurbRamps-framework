"""Step 05. Existing curb ramps.

  1. Places each RampNet detection on the ground: direction from the panorama heading and
     image column; distance from the angle below the horizon (camera 2.5 m above flat ground).
  2. Merges detections (score >= 0.55) from different panoramas within 3 m into one ramp.
  3. Matches PBOT curb ramp records with RampNet ramps, one to one, within 5 m.
     RampNet points within 5 m of a matched PBOT ramp are the same ramp seen again: removed.
  4. Applies the Street View check of every single-source ramp
     (data/hand_checks/05_single_source_ramps.csv).
  5. Merges RampNet-only ramps within 10 m of a ramp confirmed by another source, and says
     where each ramp is: at a study crossing (within 12 m of a position from step 04),
     at an unmarked main-road crossing outside the study scope, or mid-block / driveway.

Inputs:   data/detections/rampnet/rampnet_raw_detections.csv, data/detections/gsv_metadata/panoramas.csv
          data/raw/analysis_inputs/panorama_headings.csv, pbot_curb_ramps_2026-09-13.gpkg
          outputs/intermediate/03_crossings_generated.pkl, 04_required_ramps.pkl
          data/hand_checks/05_single_source_ramps.csv
Output:   outputs/05_rampnet_ramps.gpkg               (detections and merged RampNet ramps)
          outputs/05_existing_ramps_pbot_vs_rampnet.gpkg
          outputs/05_existing_ramps.gpkg
"""
import os, math
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point, LineString
from common import INPUTS, DETECTIONS, CHECKS, OUT, CRS, read, study_area, write, write_table, out_path

A = AREA = study_area()
INTER = os.path.join(OUT, 'intermediate')
TOL = 5.0
CAM_H = 2.5

# ---- 1. detections on the ground -------------------------------------------------------------
D = pd.read_csv(os.path.join(DETECTIONS, 'gsv_metadata', 'panoramas.csv'))
D['heading'] = D.pid.map(pd.read_csv(os.path.join(INPUTS, 'panorama_headings.csv')).set_index('pid').heading)
G = gpd.GeoDataFrame(D, geometry=gpd.points_from_xy(D.lon, D.lat), crs=4326).to_crs(CRS).set_index('pid')
X = pd.read_csv(os.path.join(DETECTIONS, 'rampnet', 'rampnet_raw_detections.csv'))
X['az'] = (X.pid.map(G.heading) + (X.x_norm - 0.5) * 360) % 360
X['pitch'] = (0.5 - X.y_norm) * 180
X['est_dist'] = np.where(X.pitch < -1, CAM_H / np.tan(np.radians(-X.pitch)), np.nan)
px = X.pid.map(G.geometry.x); py = X.pid.map(G.geometry.y)
X['gx'] = px + X.est_dist * np.sin(np.radians(X.az)); X['gy'] = py + X.est_dist * np.cos(np.radians(X.az))
X['det_id'] = [f'D{i + 1:03d}' for i in range(len(X))]

Dd = D.set_index('pid')
P = gpd.GeoSeries(gpd.points_from_xy(Dd.lon, Dd.lat), index=Dd.index, crs=4326).to_crs(CRS)
X['capture_date'] = X.pid.map(Dd.capture_date)
X['confidence'] = np.where(X.score >= 0.55, 'detected (>= 0.55)', 'weak (0.30-0.55)')
X['est_distance_m'] = X.est_dist.round(1); X['azimuth_deg'] = X.az.round(1); X['pitch_deg'] = X.pitch.round(1)
X['gsv_link'] = [f"https://www.google.com/maps/@?api=1&map_action=pano&pano={p}&heading={round(a)}&pitch={round(t)}&fov=60" for p, a, t in zip(X.pid, X.az, X.pitch)]
det = gpd.GeoDataFrame(X[['det_id', 'pid', 'capture_date', 'score', 'confidence', 'azimuth_deg', 'pitch_deg', 'est_distance_m', 'gsv_link']],
                       geometry=gpd.points_from_xy(X.gx, X.gy), crs=CRS)
det['in_study_area'] = det.within(A.buffer(2))
sight = gpd.GeoDataFrame(det[['det_id', 'pid', 'score']].copy(), geometry=[LineString([P[p], g]) for p, g in zip(det.pid, det.geometry)], crs=CRS)

# ---- 2. one point per ramp --------------------------------------------------------------------
# merge detections of the same ramp seen from different panoramas
S=det[det.score>=0.55].copy(); S['w']=S.score/np.maximum(S.est_distance_m,2)
S=S.sort_values('w',ascending=False)
clusters=[]
for i,r in S.iterrows():
    best=None
    for c in clusters:
        if r.pid in c['pids']: continue
        cx=np.average([S.geometry[j].x for j in c['ids']],weights=[S.w[j] for j in c['ids']]); cy=np.average([S.geometry[j].y for j in c['ids']],weights=[S.w[j] for j in c['ids']])
        d=Point(cx,cy).distance(r.geometry)
        if d<=3.0 and (best is None or d<best[0]): best=(d,c)
    if best: best[1]['ids'].append(i); best[1]['pids'].add(r.pid)
    else: clusters.append(dict(ids=[i],pids={r.pid}))
rows=[]
for k,c in enumerate(sorted(clusters,key=lambda c:-max(S.score[j] for j in c['ids']))):
    ids=c['ids']; w=S.w[ids]
    g=Point(np.average(S.geometry[ids].x,weights=w),np.average(S.geometry[ids].y,weights=w))
    rows.append(dict(rampnet_id=f'N{k+1:03d}',max_score=round(S.score[ids].max(),3),n_panoramas=len(ids),
        detections=' '.join(S.det_id[ids]),newest_image=max(S.capture_date[ids]),closest_view_m=round(S.est_distance_m[ids].min(),1),
        gsv_link=S.gsv_link[S.score[ids].idxmax()],geometry=g))
ramps=gpd.GeoDataFrame(rows,crs=32610)
ramps['in_study_area']=ramps.within(A.buffer(2))
ramps=ramps.sort_values(['geometry'],key=lambda s:[-p.y for p in s]).reset_index(drop=True)
ramps['rampnet_id']=[f'N{k+1:03d}' for k in range(len(ramps))]

pano = gpd.GeoDataFrame(Dd.reset_index()[['pid', 'capture_date']], geometry=P.values, crs=CRS)
name = '05_rampnet_ramps.gpkg'
if os.path.exists(out_path(name)):
    os.remove(out_path(name))
for g, l in ((ramps, 'rampnet_ramps'), (det, 'rampnet_detections'), (sight, 'sight_lines'), (pano, 'panoramas')):
    write(g, name, l, web=True)

# ---- 3. PBOT records against RampNet ramps ----------------------------------------------------
PB = read(os.path.join(INPUTS, 'pbot_curb_ramps_2026-09-13.gpkg')).reset_index(drop=True)
RN = ramps[ramps.intersects(A.buffer(40))].reset_index(drop=True)
PG = gpd.GeoDataFrame(D, geometry=gpd.points_from_xy(D.lon, D.lat), crs=4326).to_crs(CRS)
d=np.array([[p.distance(r) for r in RN.geometry] for p in PB.geometry])
pairs=sorted([(d[i,j],i,j) for i in range(d.shape[0]) for j in range(d.shape[1]) if d[i,j]<=TOL]); ui=set(); uj=set(); M=[]
for dd,i,j in pairs:
    if i in ui or j in uj: continue
    ui.add(i); uj.add(j); M.append((i,j,dd))
def best_view(p):
    dist=PG.distance(p); c=PG.assign(dist=dist)[dist<=25]
    if not len(c): return None
    c=c.assign(yr=c.capture_date.str[:4].astype(int)).sort_values(['yr','dist'],ascending=[False,True]).iloc[0]
    az=math.degrees(math.atan2(p.x-c.geometry.x,p.y-c.geometry.y))%360
    pitch=-math.degrees(math.atan2(2.5,max(c.dist,1)))
    return c.pid,c.capture_date,round(c.dist,1),f"https://www.google.com/maps/@?api=1&map_action=pano&pano={c.pid}&heading={round(az)}&pitch={round(pitch)}&fov=60"
rows=[]
for i,j,dd in M:
    p=PB.iloc[i]; r=RN.iloc[j]
    rows.append(dict(category='Verified: PBOT and RampNet',pbot_id=p.NonAssetID,rampnet_id=r.rampnet_id,gap_m=round(dd,1),rampnet_score=r.max_score,
        n_panoramas=r.n_panoramas,image_date=r.newest_image,pbot_install=str(p.InstallDate)[:10] if pd.notna(p.InstallDate) else '',gsv_link=r.gsv_link,geometry=p.geometry))
for i in set(range(len(PB)))-ui:
    p=PB.iloc[i]; v=best_view(p.geometry)
    cat='PBOT only: check' if v else 'PBOT only: no panorama within 25 m'
    rows.append(dict(category=cat,pbot_id=p.NonAssetID,rampnet_id='',gap_m=round(d[i].min(),1),rampnet_score=np.nan,n_panoramas=0,
        image_date=v[1] if v else '',pbot_install=str(p.InstallDate)[:10] if pd.notna(p.InstallDate) else '',gsv_link=v[3] if v else '',geometry=p.geometry))
matchedPB=[PB.geometry[i] for i in ui]
for j in set(range(len(RN)))-uj:
    r=RN.iloc[j]
    near=min([r.geometry.distance(g) for g in matchedPB]+[999])
    cat='RampNet only: same ramp as a verified one' if near<=TOL else 'RampNet only: check'
    rows.append(dict(category=cat,pbot_id='',rampnet_id=r.rampnet_id,gap_m=round(d[:,j].min(),1),rampnet_score=r.max_score,n_panoramas=r.n_panoramas,
        image_date=r.newest_image,pbot_install='',gsv_link=r.gsv_link,geometry=r.geometry))
C=gpd.GeoDataFrame(rows,crs=32610)
C['in_study_area']=C.within(A.buffer(2))
order=['Verified: PBOT and RampNet','PBOT only: check','RampNet only: check','PBOT only: no panorama within 25 m','RampNet only: same ramp as a verified one']
C['category']=pd.Categorical(C.category,order); C=C.sort_values(['category','geometry'],key=lambda s: s if s.name=='category' else [-g.y for g in s]).reset_index(drop=True)
C['category']=C.category.astype(str)
C.insert(0,'ramp_check_id',[f'Q{i+1:03d}' for i in range(len(C))])
C['manual_check']=''

# RampNet points within 5 m of a matched PBOT ramp are the same ramp seen from another panorama
C[C.category == 'RampNet only: same ramp as a verified one'].to_pickle(os.path.join(INTER, '05_same_ramp.pkl'))
C = C[C.category != 'RampNet only: same ramp as a verified one'].reset_index(drop=True)
CMP = C.copy()
CMP['has_panorama'] = ~CMP.category.str.contains('no panorama')
CMP['category'] = CMP.category.replace({'PBOT only: no panorama within 25 m': 'PBOT only: check'})
CMP['draw_order'] = CMP.category.map({'PBOT only: check': 1, 'RampNet only: check': 2, 'Verified: PBOT and RampNet': 3})
name = '05_existing_ramps_pbot_vs_rampnet.gpkg'
if os.path.exists(out_path(name)):
    os.remove(out_path(name))
write(CMP, name, 'curb_ramps_compared', web=True)
write(gpd.GeoDataFrame(dict(name=['Glenfair study area']), geometry=[AREA], crs=CRS), name, 'study_area', web=True)
write_table(pd.crosstab(CMP.category, CMP.in_study_area.map({True: 'inside study area', False: 'across boundary roads'}),
                        margins=True, margins_name='total').reset_index(), name, 'summary')

# ---- 4. Street View check of single-source ramps ---------------------------------------------
chk = pd.read_csv(os.path.join(CHECKS, '05_single_source_ramps.csv')).set_index('ramp_id').answer
C['check_result'] = C.ramp_check_id.map(chk).fillna('')
I = C[C.in_study_area].copy()
# distance to the nearest end of any generated crossing (before the reviewer's addition C132),
# used to tell unmarked main-road crossings from mid-block ramps
XG = pd.read_pickle(os.path.join(INTER, '03_crossings_generated.pkl'))
XG = XG[~XG.source.str.startswith('added by reviewer')]
ends = gpd.GeoSeries([Point(g.coords[0]) for g in XG.geometry] + [Point(g.coords[-1]) for g in XG.geometry], crs=CRS)
I['to_any_crossing_end'] = I.geometry.apply(lambda p: ends.distance(p).min()).round(1)
_RP = gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER, '04_required_ramps.pkl')), geometry='geometry', crs=CRS)
I['to_position'] = I.geometry.apply(lambda p: _RP.distance(p).min()).round(1)

# ---- 5. final existing ramps ------------------------------------------------------------------
# --- evidence category
def cat(r):
    if r.category.startswith('Verified'): return 'Confirmed: PBOT + RampNet'
    if r.check_result=="can't tell": return "PBOT only: Street View can't tell"
    if r.category.startswith('PBOT'): return 'Confirmed: PBOT + Street View'
    return 'Confirmed: RampNet + Street View'
I['evidence']=I.apply(cat,axis=1)
# --- merge RampNet-only points that are the same ramp as a nearby confirmed ramp (<= 10 m)
I['merged_into']=''
rn=I[I.evidence=='Confirmed: RampNet + Street View'].sort_values('rampnet_score')
for i,r in rn.iterrows():
    others=I[(I.index!=i)&(I.merged_into=='')]
    d=others.distance(r.geometry)
    # a higher-confidence partner: any non-RampNet-only ramp, or a RampNet-only ramp with a higher score
    ok=(others.evidence!='Confirmed: RampNet + Street View')|(others.rampnet_score>r.rampnet_score)
    d=d[ok]
    if len(d) and d.min()<=10: I.loc[i,'merged_into']=others.ramp_check_id[d.idxmin()]
M=I[I.merged_into!=''].copy(); F=I[I.merged_into==''].copy()
# --- where the ramp is
def loc(r):
    if r.to_position<=12: return 'At a study crossing'
    if r.to_any_crossing_end<=10: return 'At a crossing outside the study set'
    return 'Not at a crossing'
F['location_detail']=F.apply(loc,axis=1).replace({'At a crossing outside the study set':'Unmarked main-road crossing, outside study scope','Not at a crossing':'Mid-block or driveway','At a study crossing':'At a study crossing'})
F['location_type']=np.where(F.location_detail=='At a study crossing','At a study crossing','Not at a crossing')
F=F.rename(columns={'ramp_check_id':'ramp_id'})
keep=['ramp_id','evidence','location_type','location_detail','pbot_id','rampnet_id','rampnet_score','n_panoramas','image_date','pbot_install','check_result','to_position','gsv_link','geometry']
F=F[keep].rename(columns={'to_position':'dist_to_study_position_m'})
F['street_view_note']=F.ramp_id.map({'Q081':'View blocked by cars','Q084':'View blocked by cars'}).fillna('')
O=C[~C.in_study_area].copy(); O['note']='Across a boundary road, outside the study area; not checked'
O=O[['ramp_check_id','category','pbot_id','rampnet_id','rampnet_score','gap_m','note','geometry']]
M=M.rename(columns={'ramp_check_id':'ramp_id'})[['ramp_id','merged_into','rampnet_id','rampnet_score','n_panoramas','gsv_link','geometry']]
M['reason']='RampNet point within 10 m of a ramp confirmed by another source (or a stronger RampNet point); same ramp seen from another panorama, its position pulled off by the distance estimate'

F['map_class'] = F.evidence + ' | ' + F.location_type
name = '05_existing_ramps.gpkg'
if os.path.exists(out_path(name)):
    os.remove(out_path(name))
write(F, name, 'existing_curb_ramps', web=True)
write(M, name, 'merged_duplicates', web=True)
write(gpd.GeoDataFrame(O, geometry='geometry', crs=CRS), name, 'outside_study_area', web=True)
write(gpd.GeoDataFrame(dict(name=['Glenfair study area']), geometry=[AREA], crs=CRS), name, 'study_area', web=True)
write_table(pd.crosstab(F.evidence, F.location_type, margins=True, margins_name='total').reset_index(), name, 'summary')
F.to_pickle(os.path.join(INTER, '05_existing_ramps.pkl')); M.to_pickle(os.path.join(INTER, '05_merged.pkl')); C.to_pickle(os.path.join(INTER, '05_compared_checked.pkl'))
print(pd.crosstab(F.evidence, F.location_type, margins=True).to_string())
