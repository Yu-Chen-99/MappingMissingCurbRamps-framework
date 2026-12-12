"""Step 04. Required ramp positions.

One ramp position at each end of every crossing (PROWAG R203.6.1: one ramp per crosswalk).
  Ramp required: the crossing is Verified or Needed, a sidewalk reaches that end, and a
                 real curb separates it from the street (PBOT curb types 3110, 3120, 3130
                 within 6 m; the point is placed on the curb).
  Deferred:      the crossing is blocked, or there is no sidewalk at that end. A ramp is
                 needed there once the missing sidewalk is built.
Positions where PBOT maps no curb or only a shoulder were checked in Street View
(data/hand_checks/04_curb_type.csv). Positions within 8 m of each other form one corner.
PBOT curb ramp records are NOT used here: this step only says where ramps should be.

Inputs:   outputs/intermediate/03_*.pkl, outputs/06_street_era.gpkg
          data/raw/analysis_inputs/pbot_curbs_2026-11-07.gpkg
          data/hand_checks/04_curb_type.csv
Output:   outputs/04_required_ramps.gpkg  (curb_ramps, study_area, summary)
"""
import os
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point
from shapely.ops import nearest_points
from common import INPUTS, CHECKS, OUT, CRS, read, study_area, write, write_table, out_path

A = study_area()
INTER = os.path.join(OUT, 'intermediate')


def curb_review():
    """(crossing, end) -> Street View answer, from the hand-check file."""
    c = pd.read_csv(os.path.join(CHECKS, '04_curb_type.csv'))
    X = pd.read_pickle(os.path.join(INTER, '03_crossings.pkl'))
    vp = gpd.GeoSeries(gpd.points_from_xy(c.lon, c.lat), crs=4326).to_crs(CRS)
    heading = c.street_view_link.str.extract(r'heading=(\d+)')[0].astype(float)
    mids = X.geometry.interpolate(.5, normalized=True)
    out = {}
    for i in c.index:
        d = mids.distance(vp[i]); j = d.idxmin()
        assert d[j] < 1, f'{c.check_id[i]}: no crossing at the Street View point'
        g = X.geometry[j]; p = vp[i]
        ang = lambda e: np.degrees(np.arctan2(e[0] - p.x, e[1] - p.y)) % 360
        diff = lambda e: min(abs(ang(e) - heading[i]), 360 - abs(ang(e) - heading[i]))
        end = 'a' if diff(g.coords[0]) < diff(g.coords[-1]) else 'b'
        out[(X.crossing_id[j], end)] = 'curb' if c.answer[i] == 'curb' else 'no sidewalk (gravel shoulder)'
    return out


X=gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER,'03_crossings.pkl')),geometry='geometry',crs=CRS)
V=pd.read_pickle(os.path.join(INTER,'03_crossings_generated.pkl')).set_index('crossing_id')
X['end_a']=X.crossing_id.map(V.end_a); X['end_b']=X.crossing_id.map(V.end_b)
CB=read(os.path.join(INPUTS,'pbot_curbs_2026-11-07.gpkg'))
RC=CB[CB.CurbType.isin([3110,3120,3130])]; SH=CB[CB.CurbType==3140]
ERA=read(out_path('06_street_era.gpkg'),'era_utm')
CT={3110:'blockface curb',3120:'corner curb',3130:'island curb'}
rows=[]
for r in X.itertuples():
    for e,p in (('a',Point(r.geometry.coords[0])),('b',Point(r.geometry.coords[-1]))):
        st=getattr(r,'end_'+e)
        RS=RC[RC.CurbType!=3130]; d=RS.distance(p); i=d.idxmin()        # prefer the sidewalk-side curb over a traffic island
        if d[i]>6: d=RC.distance(p); i=d.idxmin()
        if d[i]<=6:
            edge='real curb'; curb=CT[int(RC.CurbType[i])]; g=nearest_points(RC.geometry[i],p)[0]
        else:
            edge='shoulder' if SH.distance(p).min()<=6 else 'nothing mapped'; curb=''; g=p
        rows.append(dict(crossing_id=r.crossing_id,end=e,crossing_category=r.category,crosses=r.crosses,road_class=r.road_class,
                         sidewalk=st,edge=edge,curb_type=curb,geometry=g))
R=gpd.GeoDataFrame(rows,crs=32610)
R['scope']=np.where(R.crossing_category.isin(['Verified','Needed']),'audit','deferred')
R['category']=np.select([(R.scope=='deferred')|~R.sidewalk.str.startswith('sidewalk'),R.edge=='real curb'],['Deferred: needed once missing sidewalk is built','Ramp required'],'Ramp required, curb to verify')
# corners: positions within 8 m form one corner
g=R.geometry.buffer(4).union_all(); parts=list(getattr(g,'geoms',[g]))
cid={}
for k,poly in enumerate(sorted(parts,key=lambda q:(-round(q.centroid.y,-1),q.centroid.x))):
    for i in R.index[R.within(poly)]: cid[i]=f'K{k+1:03d}'
R['corner_id']=R.index.map(cid)
R['crossings_at_corner']=R.groupby('corner_id').crossing_id.transform('nunique')
j=gpd.sjoin_nearest(R[['geometry']],ERA[['segment_id','era_median','median_year','geometry']],how='left',max_distance=40); j=j[~j.index.duplicated()]
R['street_era']=j.era_median.fillna('unknown'); R['street_median_year_built']=j.median_year
R=R.sort_values(['corner_id','crossing_id']).reset_index(drop=True); R['ramp_id']=[f'R{i+1:03d}' for i in range(len(R))]
# Street View review of the 'curb to verify' positions (Yu Chen, 2026-11-15),
# data/hand_checks/04_curb_type.csv. Each check opened Street View at the middle of a
# crossing, looking towards one end: the crossing and end are found from that view.
REVIEW = curb_review()
R['street_view_review']=[REVIEW.get((c,e),'') for c,e in zip(R.crossing_id,R.end)]
R.loc[(R.category=='Ramp required, curb to verify')&(R.street_view_review=='curb'),'category']='Ramp required'
R=R[['ramp_id','category','street_view_review','corner_id','crossings_at_corner','crossing_id','crossing_category','crosses','road_class','sidewalk','edge','curb_type','street_era','street_median_year_built','geometry']]

name = '04_required_ramps.gpkg'
if os.path.exists(out_path(name)):
    os.remove(out_path(name))
write(R, name, 'curb_ramps', web=True)
write(gpd.GeoDataFrame(dict(name=['Glenfair study area']), geometry=[A], crs=CRS), name, 'study_area', web=True)
T = pd.crosstab(R.category, R.road_class, margins=True, margins_name='total').reset_index(); T.columns = [str(c) for c in T.columns]
write_table(T, name, 'summary')
R.to_pickle(os.path.join(INTER, '04_required_ramps.pkl'))
print(T.to_string(index=False))
