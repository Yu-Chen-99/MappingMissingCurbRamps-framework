"""Step 03. Crossings.

Oregon law (ORS 801.220) makes every leg of a public street intersection a legal
crosswalk, marked or not. This step:
  1. nodes the public street skeleton and finds every intersection (3+ legs);
  2. places one crossing on each leg, set back from the corner;
  3. marks crossings with paint found by Tile2Net or OpenStreetMap (marked / unmarked);
  4. adds painted mid-block crosswalks and the reviewer's crossing C132;
  5. reads the sidewalk status at each end from step 02;
  6. applies the review decisions and sorts crossings into
     Verified (marked, or confirmed on the aerial), Needed (unmarked, sidewalk at both
     ends) and Blocked by missing sidewalk.
On main roads (Glisan, Burnside, 148th, 162nd) only marked crosswalks are in scope.

Inputs:   outputs/01_street_skeleton.gpkg, outputs/intermediate/02_*.pkl
          data/raw/osm_sidewalk_raw_2026-11-14.gpkg, data/raw/analysis_inputs/pbot_sidewalks_2026-11-07.gpkg
          data/hand_checks/03_crossings_aerial_review.csv
Output:   outputs/03_crossings.gpkg  (crossings, study_area, summary)
          outputs/intermediate/03_crossings_generated.pkl  (all generated crossings, before review)
"""
import os, math
import numpy as np
import pandas as pd
import geopandas as gpd
from collections import defaultdict
from shapely.geometry import LineString, Point
from shapely.ops import unary_union, nearest_points, linemerge
from common import INPUTS, RAW, CHECKS, OUT, CRS, STATE, read, study_area, write, write_table, out_path

AREA = study_area()
INTER = os.path.join(OUT, 'intermediate')
K=read(out_path('01_street_skeleton.gpkg'),'skeleton_all'); K=K[K.in_study_skeleton].copy()
K['street']=K.street.fillna('unnamed').str.upper().str.replace('NORTHEAST ','NE ').str.replace(' AVENUE',' AVE').str.replace(' PLACE',' PL')
MAIN='GLISAN|BURNSIDE|162ND|148TH'
# ---- 1. node the public street skeleton; snap street ends that stop just short of another street (data gaps, not dead ends)
lines=[(l,r.street) for r in K.itertuples() for l in getattr(r.geometry,'geoms',[r.geometry]) if l.length>1]
U=unary_union([l for l,_ in lines])
# 1a. merge street ends that sit within 3 m of each other (same point drawn twice in different sources)
pts=[(i,k,Point(l.coords[k])) for i,(l,_) in enumerate(lines) for k in (0,-1)]
cl={}
for i,k,p in pts:
    hit=[c for c in cl if Point(c).distance(p)<=3]
    if hit: cl[hit[0]].append((i,k))
    else: cl[(p.x,p.y)]=[(i,k)]
newc={i:list(l.coords) for i,(l,_) in enumerate(lines)}
for key,mem in cl.items():
    if len(mem)<2: continue
    cx=np.mean([lines[i][0].coords[k][0] for i,k in mem]); cy=np.mean([lines[i][0].coords[k][1] for i,k in mem])
    for i,k in mem: newc[i][k]=(cx,cy)
lines=[(LineString(newc[i]),n) for i,(l,n) in enumerate(lines)]
# 1b. a street end that stops short of another street (within 8 m) is snapped onto it
def snap(l,name):
    c=list(l.coords)
    for k in (0,-1):
        p=Point(c[k]); others=unary_union([m for m,n in lines if m is not l])
        d=others.distance(p)
        if 0.05<d<=8: c[k]=nearest_points(others,p)[0].coords[0]
    return LineString(c)
lines=[(snap(l,n),n) for l,n in lines]
U=unary_union([l for l,_ in lines]); U=linemerge(U) if U.geom_type=='MultiLineString' else U   # join pieces that meet end-to-end (same street, data split)
segs=list(getattr(U,'geoms',[U]))
name_of=lambda s: min(lines,key=lambda ln: ln[0].distance(s.interpolate(.5,normalized=True)))[1]
SEG=[(s,name_of(s)) for s in segs if s.length>0.5]
legs=defaultdict(list)   # node -> [(angle, street, segment)]
for s,n in SEG:
    c=list(s.coords)
    for end,inner in ((c[0],s.interpolate(min(12,s.length*.9))),(c[-1],s.interpolate(max(s.length-12,s.length*.1)))):
        key=(round(end[0],1),round(end[1],1)); a=math.atan2(inner.y-end[1],inner.x-end[0])
        legs[key].append((a,n,s))
def halfw(n): return 14.0 if any(k in n for k in MAIN.split('|')) else 8.0
rows=[]
for node,L in legs.items():
    if len(L)<3: continue                     # 1 = dead end, 2 = same street continuing or a bend: not an intersection
    nx,ny=node; L=sorted(L,key=lambda t:t[0]); m=len(L)
    # corner between consecutive legs: point at half-width distance from both leg lines
    corners=[]
    for i in range(m):
        a1,n1,_=L[i]; a2,n2,_=L[(i+1)%m]
        th=(a2-a1)%(2*math.pi); w1,w2=halfw(n1),halfw(n2)
        u1=np.array([math.cos(a1),math.sin(a1)]); u2=np.array([math.cos(a2),math.sin(a2)])
        p1=np.array([-u1[1],u1[0]]); p2=np.array([u2[1],-u2[0]])          # normals pointing into the corner
        if abs(math.sin(th))<0.2:                                          # nearly straight through (T-junction far side)
            c=np.array([nx,ny])+p1*w1
        else:
            A=np.array([[p1[0],p1[1]],[p2[0],p2[1]]]); b=np.array([w1+p1@[nx,ny],w2+p2@[nx,ny]])
            c=np.linalg.solve(A,b)
        corners.append(c)
    for i in range(m):
        a,n,s=L[i]; u=np.array([math.cos(a),math.sin(a)]); pn=np.array([-u[1],u[0]]); w=halfw(n)
        cprev,cnext=corners[i-1],corners[i]
        setback=max(6.0,max((cprev-[nx,ny])@u,(cnext-[nx,ny])@u))+1.5
        if setback>s.length+2: continue                                    # leg too short to hold a crossing
        mid=np.array([nx,ny])+u*setback
        ln=LineString([tuple(mid-pn*w),tuple(mid+pn*w)])
        inside=s.intersection(AREA.buffer(13)).length/s.length
        rows.append(dict(junction=f'J{round(nx)}_{round(ny)}',legs=m,crosses=n,_inside=inside,road_class='main road' if w>10 else 'residential',source='generated (ORS 801.220)',geometry=ln,_mid=Point(mid),_pnx=pn[0],_pny=pn[1]))
X=gpd.GeoDataFrame(rows,crs=32610)
BOUND=['148TH AVE','BURNSIDE','162ND AVE','HOLLADAY','MULTNOMAH','152ND AVE']
md=X._mid.apply(lambda p: p.distance(AREA))
onb=X['crosses'].apply(lambda n: any(b in n for b in BOUND))
X=X[(md<=3)|(onb&(md<=15))].copy()   # keep crossings inside the area and across boundary roads; drop those over street legs outside
# number the junctions
jid={j:f'X{i+1:03d}' for i,j in enumerate(sorted(X.junction.unique(),key=lambda s:(-int(s.split('_')[1]),int(s[1:].split('_')[0]))))}
X['junction_id']=X.junction.map(jid)
# ---- 2. marked evidence: Tile2Net crosswalk polygons + fresh OSM crossing lines and points
T2C=pd.read_pickle(os.path.join(INTER,'02_tile2net_crosswalks.pkl'))
OL=read(os.path.join(RAW,'osm_sidewalk_raw_2026-11-14.gpkg'),'crossing_lines')
OP=read(os.path.join(RAW,'osm_sidewalk_raw_2026-11-14.gpkg'),'crossing_and_kerb_points')
MK={'marked','zebra','traffic_signals','uncontrolled'}
def ev(ln):
    t2=T2C.intersects(ln.buffer(4)).any()
    ol=OL[OL.distance(ln.interpolate(.5,normalized=True))<=8]; olm=ol.crossing.isin(MK).any() or ol.crossing_markings.notna().any() if len(ol) else False
    op=OP[OP.distance(ln)<=6]; opm=op.crossing.isin(MK).any() or op.crossing_markings.fillna('no').ne('no').any() if len(op) else False
    opu=op.crossing.isin(['unmarked']).any() or ol.crossing.isin(['unmarked']).any() if (len(op) or len(ol)) else False
    sig=op.crossing.eq('traffic_signals').any() or (ol.crossing.eq('traffic_signals').any() if len(ol) else False)
    e=[k for k,v in (('Tile2Net',t2),('OSM line',olm),('OSM point',opm)) if v]
    return pd.Series(dict(marked='marked' if e else 'unmarked',marked_evidence=' + '.join(e) if e else ('OSM tagged unmarked' if opu else 'none (no paint detected)'),signalized=bool(sig)))
X=pd.concat([X,X.geometry.apply(ev)],axis=1)
# ---- 3. painted mid-block crossings not at an intersection
jn=unary_union(X.geometry.buffer(10))
nodes=unary_union([Point(k) for k,v in legs.items() if len(v)>=3]).buffer(25)
cand=[]
for g in list(T2C.geometry)+[l for l,c in zip(OL.geometry,OL.crossing) if c in MK]:
    if g.intersects(jn) or g.intersects(nodes) or not g.intersects(AREA.buffer(3)): continue
    near=min(SEG,key=lambda t:t[0].distance(g.centroid))
    if near[0].distance(g.centroid)>10: continue
    s,n=near; d=s.project(g.centroid); p=s.interpolate(d); q=s.interpolate(min(d+1,s.length)); q0=s.interpolate(max(d-1,0))
    u=np.array([q.x-q0.x,q.y-q0.y]); u=u/np.linalg.norm(u); pn=np.array([-u[1],u[0]]); w=halfw(n)
    cand.append(dict(junction_id='mid-block',legs=0,crosses=n,road_class='main road' if w>10 else 'residential',source='painted mid-block crosswalk',
                     geometry=LineString([(p.x-pn[0]*w,p.y-pn[1]*w),(p.x+pn[0]*w,p.y+pn[1]*w)]),_mid=p,_pnx=pn[0],_pny=pn[1],marked='marked',marked_evidence='Tile2Net or OSM',signalized=False))
if cand:
    M=gpd.GeoDataFrame(cand,crs=32610); M=M[~M.geometry.buffer(6).intersects(unary_union(X.geometry))]
    M=M.loc[~M.geometry.centroid.buffer(8).duplicated()] if len(M) else M
    X=pd.concat([X,M],ignore_index=True)
# ---- reviewer addition (Yu Chen, 2026-11-15): crossing over the south leg of NE 157th Ave at Glisan.
# The south leg exists only in OSM and stops ~11 m short of Glisan, so it never joined the junction and got no crossing.
# Built like the generated crossings: perpendicular to the leg, mirrored from the north-leg crossing at the same junction.
_gl=unary_union([l for l,n in lines if 'GLISAN' in str(n)])
_s=[(l,n) for l,n in lines if n=='NE 157TH AVE' and l.distance(_gl)>0.5 and l.distance(_gl)<15]
if _s:
    _l=_s[0][0]; _g=unary_union([l for l,n in lines if 'GLISAN' in str(n)])
    _c=list(_l.coords); _e=min((Point(_c[0]),Point(_c[-1])),key=lambda p:p.distance(_g)); _node=nearest_points(_g,_e)[0]
    _in=_l.interpolate(min(12,_l.length*.9)) if _e.equals(Point(_c[0])) else _l.interpolate(max(_l.length-12,_l.length*.1))
    _u=np.array([_in.x-_node.x,_in.y-_node.y]); _u=_u/np.linalg.norm(_u); _pn=np.array([-_u[1],_u[0]])
    _north=X[X['crosses']=='NE 157TH AVE']; _north=_north.loc[[_north._mid.apply(lambda q:q.distance(_node)).idxmin()]] if len(_north) else _north
    _sb=_north._mid.iloc[0].distance(_node) if len(_north) else 14.0
    _mid=np.array([_node.x,_node.y])+_u*_sb
    _row=dict(junction=_north.junction.iloc[0] if len(_north) else 'manual',junction_id=_north.junction_id.iloc[0] if len(_north) else 'manual',legs=4,crosses='NE 157TH AVE (south leg, OSM)',
              road_class='residential',source='added by reviewer (2026-11-15)',geometry=LineString([tuple(_mid-_pn*8.0),tuple(_mid+_pn*8.0)]),_mid=Point(_mid),_pnx=_pn[0],_pny=_pn[1])
    _row.update(ev(_row['geometry']).to_dict())
    X=pd.concat([X,gpd.GeoDataFrame([_row],crs=32610)],ignore_index=True)
# drop near-duplicates: two parallel crossings of the same street within 6 m (e.g. where two side streets meet a main road a few metres apart)
keep=[]
for i,r in X.reset_index(drop=True).iterrows():
    c=r.geometry.centroid
    if any(X.reset_index(drop=True).loc[j,'crosses']==r['crosses'] and X.reset_index(drop=True).loc[j].geometry.centroid.distance(c)<6 for j in keep): continue
    keep.append(i)
X=X.reset_index(drop=True).loc[keep]
X=gpd.GeoDataFrame(X.drop(columns=['junction','_inside'],errors='ignore'),geometry='geometry',crs=32610)
# ---- 4. sidewalk status at each end (from the final sidewalk network points)
S=gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER,'02_points_reviewed.pkl')),geometry='geometry',crs=32610)
SW=S[S.status.str.startswith('sidewalk')]; shp=SW.sindex
PBp=read(os.path.join(INPUTS,'pbot_sidewalks_2026-11-07.gpkg'))
T2=pd.read_pickle(os.path.join(INTER,'02_tile2net_sidewalks.pkl'))
OS=pd.read_pickle(os.path.join(INTER,'02_osm_sides.pkl'))
def endstat(p,mid,pn,sgn):
    # status of the sidewalk at one end of a crossing. Only sidewalk points on THIS side of the crossed street count:
    # (point - crossing midpoint) . normal must have the same sign as the end, and be at least 3 m off the street centre.
    if AREA.buffer(2).contains(p):
        near=SW.iloc[list(shp.query(p.buffer(10)))]; near=near[near.distance(p)<=10]
        if len(near):
            side=(near.geometry.x-mid.x)*pn[0]+(near.geometry.y-mid.y)*pn[1]
            near=near[side*sgn>=3]
        if not len(near): return 'no sidewalk'
        return 'sidewalk, confirmed' if (near.status=='sidewalk, confirmed').any() else 'sidewalk, one source'
    # far side of a boundary road: outside the sampled network, so read the sources directly
    pb=PBp.distance(p).min()<=6; t2=T2.distance(p).min()<=6
    o=OS[OS.distance(p)<=10]; osy=(o.osm_sidewalk=='yes').any()
    n=int(pb)+int(t2)+int(osy)
    return 'sidewalk, confirmed' if n>=2 else ('sidewalk, one source' if n==1 else 'no sidewalk')
X['end_a']=[endstat(Point(g.coords[0]),m,(px,py),-1) for g,m,px,py in zip(X.geometry,X._mid,X._pnx,X._pny)]; X['end_b']=[endstat(Point(g.coords[-1]),m,(px,py),1) for g,m,px,py in zip(X.geometry,X._mid,X._pnx,X._pny)]
nsw=X.end_a.str.startswith('sidewalk').astype(int)+X.end_b.str.startswith('sidewalk').astype(int)
X['sidewalk_ends']=np.select([nsw==2,nsw==1],['both ends','one end'],'neither end')
X['crossing_id']=[f'C{i+1:03d}' for i in range(len(X))]
X['length_m']=X.length.round(1)
X=X.drop(columns=['_mid','_pnx','_pny'])
X=X[['crossing_id','junction_id','legs','crosses','road_class','source','marked','marked_evidence','signalized','end_a','end_b','sidewalk_ends','length_m','geometry']]

X.to_pickle(os.path.join(INTER, '03_crossings_generated.pkl'))

# ---- review decisions ----------------------------------------------------------------------
# Aerial review (Yu Chen, 2026-11-15), recorded in data/hand_checks/03_crossings_aerial_review.csv
AER = pd.read_csv(os.path.join(CHECKS, '03_crossings_aerial_review.csv'))
# human review on the Winter 2024 aerial (Yu Chen, 2026-11-15)
HUMAN_VERIFIED=list(AER.loc[AER.decision.isin(['confirmed','added']),'crossing_id'])   # unmarked by detection, confirmed (or added) by the reviewer
HUMAN_REJECTED=list(AER.loc[AER.decision.eq('rejected'),'crossing_id'])   # C094: Tile2Net crosswalk across Glisan, none visible on the aerial
X.loc[X.crossing_id.isin(HUMAN_REJECTED),'marked']='unmarked'

RAMP_VERIFIED=[]
X=X[~((X.road_class=='main road')&(X.marked!='marked')&~X.crossing_id.isin(RAMP_VERIFIED))].copy()
# Street View review (2026-11-15, Check missing tab): the generated line does not join two sidewalks, so the crossing is removed
STREETVIEW_REJECTED=['C018','C109','C112','C114']   # data/hand_checks/06_no_ramp_required.csv, 'crossing drawn correctly' = no
if STATE=='before_final_check': STREETVIEW_REJECTED=[]
X=X[~X.crossing_id.isin(STREETVIEW_REJECTED)].copy()
X['category']=np.select([X.marked=='marked',X.crossing_id.isin(HUMAN_VERIFIED),X.crossing_id.isin(RAMP_VERIFIED),X.sidewalk_ends=='both ends'],['Verified','Verified','Verified','Needed'],'Blocked by missing sidewalk')
X['verified_by']=np.select([X.marked=='marked',X.crossing_id.isin(HUMAN_VERIFIED),X.crossing_id.isin(RAMP_VERIFIED)],['detection','human review of aerial','existing curb ramp'],'')
X['marked_by']=np.where(X.marked=='marked',X.marked_evidence.str.replace('OSM line','OSM').str.replace('OSM point','OSM').str.replace('OSM \\+ OSM','OSM',regex=True),'')
X['sidewalk_at_ends']=X.sidewalk_ends
X['sidewalk_gap']=np.select([X.sidewalk_ends=='both ends',X.sidewalk_ends=='one end'],['none','one end'],'both ends')
F=X[['crossing_id','category','verified_by','junction_id','crosses','road_class','marked_by','signalized','sidewalk_at_ends','sidewalk_gap','legs','length_m','geometry']].copy()
F['signalized']=F.signalized.map({True:'yes',False:'no'})

name = '03_crossings.gpkg'
if os.path.exists(out_path(name)):
    os.remove(out_path(name))
write(F, name, 'crossings', web=True)
write(gpd.GeoDataFrame(dict(name=['Glenfair study area']), geometry=[AREA], crs=CRS), name, 'study_area', web=True)
T = pd.crosstab(F.category, F.road_class, margins=True, margins_name='total').reset_index(); T.columns = [str(c) for c in T.columns]
write_table(T, name, 'summary')
F.to_pickle(os.path.join(INTER, '03_crossings.pkl'))
print(T.to_string(index=False))
