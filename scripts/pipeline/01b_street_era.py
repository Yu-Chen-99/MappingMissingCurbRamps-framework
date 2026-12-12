"""Step 01b. Build era of each street segment.

Splits the study skeleton into block segments (street pieces between junctions) and
gives each one the median year built of the buildings along it (primary structures
of 500 sq ft or more, each assigned to its nearest segment within 60 m). Eras:
before 1968, 1968-1989, 1990 or later. Used as a proxy for pre-ADA construction.

Inputs:   outputs/01_street_skeleton.gpkg (skeleton_all)
          data/raw/analysis_inputs/building_year_built_2026-11-07.csv
Output:   outputs/06_street_era.gpkg  (street_segments_era: WGS 84, as published; era_utm: UTM)
          The file is numbered 06 because street era is a factor in the gap analysis.
"""
import os
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.ops import unary_union, linemerge, substring
from common import INPUTS, CRS, read, study_area, write, out_path

AREA = study_area()
K = read(out_path('01_street_skeleton.gpkg'), 'skeleton_all')
K = K[K.in_study_skeleton].copy()
K['street']=K.street.fillna('unnamed').str.upper().str.replace('NORTHEAST ','NE ').str.replace(' AVENUE',' AVE').str.replace(' PLACE',' PL')
# 1. block segments: merge pieces of the same street, then split at every junction with another street
nodes=unary_union(list(K.geometry))   # nodes all lines at intersections
segs=[]
for name,g in K.groupby('street'):
    u=unary_union(list(g.geometry)); m=linemerge(u) if u.geom_type=="MultiLineString" else u
    parts=list(getattr(m,'geoms',[m]))
    other=unary_union(list(K[K.street!=name].geometry))
    for p in parts:
        cut=p.intersection(other)          # junction points along this street
        pts=[q for q in getattr(cut,'geoms',[cut]) if q.geom_type=='Point'] if not cut.is_empty else []
        ds=sorted(set([0,p.length]+[p.project(q) for q in pts]))
        for a,b in zip(ds[:-1],ds[1:]):
            if b-a>=8: segs.append(dict(street=name,source=g.source.iloc[0] if 'source' in g else g.match.iloc[0],geometry=substring(p,a,b)))
S=gpd.GeoDataFrame(segs,crs=32610)
# drop segments outside the area (keep boundary streets: within 20 m)
dmid=S.geometry.apply(lambda g: g.interpolate(.5,normalized=True).distance(AREA))
S=S[S.geometry.intersection(AREA.buffer(12)).length/S.length>=0.5]; S=S[~((S.length<20)&(dmid.loc[S.index]>=3))].reset_index(drop=True); S['segment_id']=[f'S{i+1:03d}' for i in range(len(S))]
S['length_m']=S.length.round(1)
# 2. buildings: primary structures (>= 500 sq ft), each assigned to its nearest street segment within 60 m
B=pd.read_csv(os.path.join(INPUTS,'building_year_built_2026-11-07.csv')); B=gpd.GeoDataFrame(B,geometry=gpd.points_from_xy(B.lon,B.lat),crs=4326).to_crs(32610)
B=B[B.within(AREA.buffer(150))&(B.sqft>=500)].copy()
j=gpd.sjoin_nearest(B,S[['segment_id','geometry']],how='inner',max_distance=60,distance_col='dist'); j=j[~j.index.duplicated()]
j['dated']=j.year>0
def era(y):
    if pd.isna(y): return 'unknown'
    return 'before 1968' if y<1968 else ('1968-1989' if y<1990 else '1990 or later')
agg=j.groupby('segment_id').apply(lambda d: pd.Series(dict(n_buildings=len(d),n_dated=int(d.dated.sum()),
    earliest_year=d.loc[d.dated,'year'].min() if d.dated.any() else np.nan,
    median_year=d.loc[d.dated,'year'].median() if d.dated.any() else np.nan,
    latest_year=d.loc[d.dated,'year'].max() if d.dated.any() else np.nan,
    share_before_1968=round(100*(d.loc[d.dated,'year']<1968).mean(),0) if d.dated.any() else np.nan,
    share_1968_1989=round(100*d.loc[d.dated,'year'].between(1968,1989).mean(),0) if d.dated.any() else np.nan,
    share_1990_later=round(100*(d.loc[d.dated,'year']>=1990).mean(),0) if d.dated.any() else np.nan)),include_groups=False)
S=S.merge(agg,left_on='segment_id',right_index=True,how='left')
S['n_buildings']=S.n_buildings.fillna(0).astype(int); S['n_dated']=S.n_dated.fillna(0).astype(int)
S['era_median']=S.median_year.apply(era)
S['confidence']=np.select([S.n_dated>=5,S.n_dated>=2,S.n_dated==1],['good (5+ dated buildings)','fair (2-4)','low (1 building)'],'no data')
for i in S.index[S.n_dated==0]:
    same=S[(S.street==S.street[i])&(S.n_dated>0)]
    if len(same):
        k=same.distance(S.geometry[i]).idxmin()
        for c in ['earliest_year','median_year','latest_year','share_before_1968','share_1968_1989','share_1990_later','era_median']: S.loc[i,c]=S.loc[k,c]
        S.loc[i,'confidence']='borrowed from adjacent segment on same street'
S['segment_id']=[f'S{i+1:03d}' for i in range(len(S))]

S = gpd.GeoDataFrame(S, geometry='geometry', crs=CRS)
if os.path.exists(out_path('06_street_era.gpkg')):
    os.remove(out_path('06_street_era.gpkg'))
cols = ['segment_id', 'street', 'length_m', 'era_median', 'median_year', 'earliest_year', 'latest_year', 'n_buildings',
        'n_dated', 'share_before_1968', 'share_1968_1989', 'share_1990_later', 'confidence', 'geometry']
write(S[cols], '06_street_era.gpkg', 'street_segments_era', web=True)
write(S, '06_street_era.gpkg', 'era_utm')
print(len(S), 'segments,', round(S.length_m.sum() / 1000, 2), 'km')
print(S.groupby('era_median').length_m.sum().div(1000).round(2).to_string())
