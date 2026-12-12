"""Step 06. Gap analysis: required ramp positions against existing ramps.

  1. Boundary fix: the far-side ends of five Burnside crossings lie outside the sampled
     sidewalk network; PBOT, Tile2Net and OSM all show a sidewalk there, so they are required.
  2. Each existing ramp (step 05, plus PBOT/RampNet ramps across the boundary roads) is
     assigned to the nearest corner within 12 m. A corner's ramps serve its required
     positions first; only extra ramps count for deferred positions.
  3. The Street View checks are applied (data/hand_checks/06_*.csv and
     02_no_sidewalk_sample.csv): ramps both sources missed, confirmed missing ramps,
     single diagonal ramps, and confirmed matches.
  4. Outcome for every position, summary tables, and accuracy for each step.

Inputs:   outputs/intermediate/03_*, 04_*, 05_* and outputs/01, 02, 03 GeoPackages
          data/hand_checks/
Output:   outputs/06_gap_analysis.gpkg
"""
import os
import numpy as np
import pandas as pd
import geopandas as gpd
import pyogrio
from common import CHECKS, OUT, CRS, read, study_area, write, write_table, out_path

AREA = study_area()
INTER = os.path.join(OUT, 'intermediate')
T = 12
R = gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER, '04_required_ramps.pkl')), geometry='geometry', crs=CRS)
hc = lambda f: pd.read_csv(os.path.join(CHECKS, f))
pct = lambda n, d: f'{n / d * 100:.1f}%'


def position_reviews():
    """Street View answers per final position ID, by field (ramp / match / sidewalk_check)."""
    ramp, match, sw = {}, {}, {}
    for f in ['06_ramp_to_position_matches.csv']:
        d = hc(f); match.update({p: 'confirmed' for p, a in zip(d.position_id, d.serves_this_crossing) if a == 'yes'})
    d = hc('06_corners_one_ramp.csv')
    for ps, a in zip(d.position_ids, d.answer):
        if a.startswith('one diagonal'):
            ramp.update({p: 'single diagonal ramp' for p in ps.split()})
    d = hc('06_no_ramp_required.csv').dropna(subset=['position_id'])
    ramp.update({p: ('present, found in Street View (missed by PBOT and RampNet)' if a == 'ramp there' else 'missing, confirmed in Street View')
                 for p, a in zip(d.position_id, d.ramp_there)})
    d = hc('02_no_sidewalk_sample.csv'); sw.update(dict(zip(d.position_id, d.answer)))
    return {'ramp': pd.Series(ramp, dtype=object), 'match': pd.Series(match, dtype=object), 'sidewalk_check': pd.Series(sw, dtype=object)}


def review_checks(nR):
    """Agreement rates from the hand checks."""
    m = hc('06_ramp_to_position_matches.csv'); far = m[m.group.str.startswith('6-10')]; near = m[~m.group.str.startswith('6-10')]
    ms = hc('06_no_ramp_required.csv'); kept = ms[ms.position_id.notna()]
    sd = hc('02_no_sidewalk_sample.csv'); nr = hc('06_no_ramp_second_view.csv'); xc = hc('03_crossings_street_view.csv')
    n_ms_cross = len(STREETVIEW_REJECTED) + R[R.ramp_id.isin(kept.position_id) & ~R.crossing_category.eq('Verified')].crossing_id.nunique()   # unmarked crossings only
    found = int((kept.ramp_there == 'ramp there').sum())
    exist = int((~xc.drawn_correctly.eq('no, no crossing here')).sum()); placed = int(xc.drawn_correctly.eq('yes').sum())
    rows = [
        ('Ramp matches confirmed in Street View (6-10 m apart, all checked)', int(far.serves_this_crossing.eq('yes').sum()), len(far)),
        ('Ramp matches confirmed in Street View (under 6 m, random sample)', int(near.serves_this_crossing.eq('yes').sum()), len(near)),
        ('Automated "no ramp" confirmed in Street View', int((kept.ramp_there == 'no ramp').sum()), len(kept)),
        ('Required positions where both sources missed an existing ramp', found, nR),
        ('Unmarked crossings checked in Street View that were drawn incorrectly (removed)', len(STREETVIEW_REJECTED), n_ms_cross),
        (f'"No sidewalk" corners confirmed in Street View (random sample; {int(sd.answer.eq("partly").sum())} partly)', int(sd.answer.eq('no sidewalk').sum()), len(sd)),
        ('"No ramp" confirmed again from a second panorama', int(nr.ramp_there.eq('no ramp').sum()), len(nr)),
        (f'Generated crossings that exist ({int(xc.group.str.startswith("Needed").sum())} unmarked + {int(xc.group.str.startswith("Blocked").sum())} sampled blocked)', exist, len(xc)),
        ('Generated crossings placed correctly (most sit too far from the corner)', placed, len(xc))]
    return pd.DataFrame([(a, b, c, pct(b, c)) for a, b, c in rows], columns=['check', 'agree', 'checked', 'rate'])


STREETVIEW_REJECTED = ['C018', 'C109', 'C112', 'C114']   # as in step 03

# boundary fix (2026-11-15): far-side ends of Burnside crossings sit outside the sidewalk network, so they were read as 'no sidewalk'.
# PBOT sidewalks (<= 7 m), Tile2Net (<= 9 m) and OSM (Burnside sidewalk=right; SE side streets sidewalk=both) all show a sidewalk there.
# The far-side ends north of Holladay/Multnomah stay deferred: OSM tags sidewalk=no and PBOT/Tile2Net have nothing within 20 m.
_A=AREA
BFIX=list(R[R.crossing_id.isin(['C045','C046','C084','C095','C118'])&~R.within(_A.buffer(1))&(R.sidewalk=='no sidewalk')].ramp_id)   # keyed by crossing, survives renumbering
R['boundary_fix']=np.where(R.ramp_id.isin(BFIX),'far side of Burnside: sidewalk confirmed by PBOT, Tile2Net and OSM','')
R.loc[R.ramp_id.isin(BFIX),['category','sidewalk']]=['Ramp required','sidewalk, confirmed (outside study area)']
E=gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER,'05_existing_ramps.pkl')),geometry='geometry',crs=CRS)
# ramps across the boundary roads (outside the study polygon) serve the far ends of boundary-road crossings
O=gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER,'05_compared_checked.pkl')),geometry='geometry',crs=CRS)
O=O[~O.in_study_area].copy()
O['evidence']=np.where(O.category.str.startswith('Verified'),'Outside area: PBOT + RampNet','Outside area: one source, not checked')
O=O.rename(columns={'ramp_check_id':'ramp_id'})[['ramp_id','evidence','pbot_id','rampnet_id','rampnet_score','geometry']]
O['location_type']='Across a boundary road'
E=pd.concat([E,O],ignore_index=True)
E['corner']=None; E['nearest_position']=None
for j,e in E.iterrows():
    d=R.distance(e.geometry); i=d.idxmin()
    if d[i]<=T: E.loc[j,'corner']=R.corner_id[i]; E.loc[j,'nearest_position']=R.ramp_id[i]
ex=E[E.corner.notna()].groupby('corner').ramp_id.apply(lambda s:' '.join(sorted(s)))
R['existing_ramps_at_corner']=R.corner_id.map(ex).fillna('')
R['n_existing_at_corner']=R.existing_ramps_at_corner.str.split().str.len().fillna(0).astype(int)
R['n_required_at_corner']=R.groupby('corner_id').category.transform(lambda s:(s=='Ramp required').sum())
req=R.category=='Ramp required'
# ramps at a corner serve its required positions first; only extra ramps count for deferred positions
R['extra_ramps']=(R.n_existing_at_corner-R.n_required_at_corner).clip(lower=0)
R['_rank']=R[~req].assign(_d=[E[E.corner==c].distance(g).min() if (E.corner==c).any() else 1e9 for c,g in zip(R[~req].corner_id,R[~req].geometry)]).groupby('corner_id')._d.rank(method='first')
R['_rank']=R._rank.fillna(0)
R['status']=np.select([
    ~req & (R._rank<=R.extra_ramps) & (R.extra_ramps>0),
    ~req,
    R.n_existing_at_corner>=R.n_required_at_corner,
    R.n_existing_at_corner==0],
   ['Deferred: a ramp already exists at the corner','Deferred: needed once sidewalk is built','Ramp present','Missing ramp'],
   'One ramp for two crossings: check')

# ---- outcomes -------------------------------------------------------------------------
RS=R.drop(columns=['_rank']).copy()
EA=E
rv=position_reviews()
RS['street_view_ramp']=RS.ramp_id.map(rv['ramp']).fillna('')
RS['street_view_match']=RS.ramp_id.map(rv['match']).fillna('')
RS['street_view_sidewalk']=RS.ramp_id.map(rv['sidewalk_check']).fillna('')
req=RS.category=='Ramp required'
found=RS.street_view_ramp.str.startswith('present')
SECOND=pd.read_csv(os.path.join(CHECKS,'06_no_ramp_second_view.csv'))
RS.loc[RS.ramp_id.isin(SECOND.loc[SECOND.ramp_there.eq('no ramp'),'position_id']),'street_view_ramp']='missing, confirmed in Street View from two panoramas'
RS['outcome']=np.select([
  req&(RS.status=='Ramp present'),
  req&found,
  req&(RS.status=='One ramp for two crossings: check'),
  req&(RS.status=='Missing ramp'),
  ~req&(RS.status=='Deferred: a ramp already exists at the corner')],
 ['Required: ramp present','Required: ramp present','Required: single diagonal ramp (substandard)','Required: no ramp','Deferred: ramp built, sidewalk missing'],
 'Deferred: no ramp, sidewalk missing')
RS['ramp_evidence']=np.select([req&(RS.status=='Ramp present'),req&found,req&(RS.status=='Missing ramp')],
 ['PBOT / RampNet, matched within 12 m','Street View only (missed by PBOT and RampNet)','Street View: no ramp'],'')
RS.loc[RS.outcome.str.contains('diagonal'),'ramp_evidence']='PBOT / RampNet, Street View: one diagonal ramp'
RS['inside_study_area']=RS.within(AREA.buffer(1))
RS['offset_to_ramp_m']=[round(EA[EA.corner==c].distance(g).min(),1) if (EA.corner==c).any() else np.nan for c,g in zip(RS.corner_id,RS.geometry)]
# existing ramps, plus those found only in street-level review
EI=gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER,'05_existing_ramps.pkl')),geometry='geometry',crs=CRS)
EI['corner']=EI.ramp_id.map(EA.set_index('ramp_id').corner)
add=RS[found].copy()
new=gpd.GeoDataFrame(dict(ramp_id=[f'SV{i+1:02d}' for i in range(len(add))],evidence='Street View only (missed by PBOT and RampNet)',
    location_type='At a study crossing',location_detail='At a study crossing',corner=add.corner_id.values,geometry=add.geometry.values),crs=32610)
EI=pd.concat([EI,new],ignore_index=True)
nreq=RS.groupby('corner_id').category.apply(lambda s:(s=='Ramp required').sum())
EI['serves']=np.select([EI.location_type=='Not at a crossing',EI.corner.map(nreq).fillna(0)>0],['Not at a crossing','A required position'],'A deferred position only')
pct=lambda n,d:f'{n/d*100:.1f}%'
nR=int(req.sum()); nD=int((~req).sum()); nE=len(EI)
rows=[]
for o in ['Required: ramp present','Required: single diagonal ramp (substandard)','Required: no ramp']:
    n=int((RS.outcome==o).sum()); rows.append(('Required positions',o,n,nR,pct(n,nR)))
for o in ['Deferred: no ramp, sidewalk missing','Deferred: ramp built, sidewalk missing']:
    n=int((RS.outcome==o).sum()); rows.append(('Deferred positions',o,n,nD,pct(n,nD)))
for s in ['A required position','A deferred position only','Not at a crossing']:
    n=int((EI.serves==s).sum()); rows.append(('Existing ramps serving',s,n,nE,pct(n,nE)))
for d in ['Unmarked main-road crossing, outside study scope','Mid-block or driveway']:
    n=int((EI.location_detail==d).sum()); nN=int((EI.serves=='Not at a crossing').sum()); rows.append(('Ramps not at a crossing',d,n,nN,pct(n,nN)))
S=pd.DataFrame(rows,columns=['group','outcome','count','out_of','percent'])
q=RS[req]
B=pd.concat([pd.crosstab(q[c],q.outcome).assign(variable=c) for c in ['road_class','crossing_category','street_era']]).reset_index().rename(columns={'index':'value'})
B.columns=[str(c) for c in B.columns]
A=review_checks(nR)

# ---- accuracy for each step ---------------------------------------------------------------
def accuracy():
    K = read(out_path('01_street_skeleton.gpkg'), 'skeleton_all')
    km = lambda d: d.length_m.sum() / 1000
    cand = K[K.ownership.eq('public') | K.note.astype(str).str.contains('OSM tags residential')]
    agreed = K[K.ownership.eq('public') & K.match.eq('OSM & PBOT agree')]; used = K[K.in_study_skeleton]
    sw = hc('02_sidewalk_one_source.csv')
    M2 = pyogrio.read_dataframe(out_path('02_sidewalk_network.gpkg'), layer='summary_metrics').set_index('group').loc['all public streets']
    sd = hc('02_no_sidewalk_sample.csv')
    X = gpd.GeoDataFrame(pd.read_pickle(os.path.join(INTER, '03_crossings.pkl')), geometry='geometry', crs=CRS)
    XG = pd.read_pickle(os.path.join(INTER, '03_crossings_generated.pkl'))
    ver = X[X.category == 'Verified']; det = int((ver.verified_by == 'detection').sum())
    n_marked = int((XG.marked == 'marked').sum())
    xc = hc('03_crossings_street_view.csv'); ms = hc('06_no_ramp_required.csv'); kept = ms[ms.position_id.notna()]
    n_ms_cross = len(STREETVIEW_REJECTED) + R[R.ramp_id.isin(kept.position_id) & ~R.crossing_category.eq('Verified')].crossing_id.nunique()   # unmarked crossings only
    ex = int((~xc.drawn_correctly.eq('no, no crossing here')).sum()) + (n_ms_cross - len(STREETVIEW_REJECTED))
    F = pd.read_pickle(os.path.join(INTER, '05_existing_ramps.pkl')); C = pd.read_pickle(os.path.join(INTER, '05_compared_checked.pkl'))
    ev = F.evidence; both = int((ev == 'Confirmed: PBOT + RampNet').sum()); pb_sv = int((ev == 'Confirmed: PBOT + Street View').sum())
    rn_sv = int((ev == 'Confirmed: RampNet + Street View').sum()); cant = int((ev == "PBOT only: Street View can't tell").sum())
    sv_only = int(found.sum()); ref = both + pb_sv + rn_sv + sv_only
    rn = both + rn_sv; pb = both + pb_sv
    ia = C[C.in_study_area]
    nopano = int(ia.category.str.contains('no panorama').sum())
    merged = int(len(pd.read_pickle(os.path.join(INTER, '05_merged.pkl'))))
    rn_raw = rn + merged + int(SAME_RAMP_IN_AREA)
    rows = [
        ('1 Street skeleton', 'OSM and PBOT agree (public streets, by length)', km(agreed), km(cand), 'km'),
        ('1 Street skeleton', 'Final skeleton kept', km(used), km(cand), 'km'),
        ('2 Sidewalk network', 'One-source stretches with a sidewalk in Street View', int(sw.answer.eq('sidewalk').sum()), len(sw), f"({int(sw.answer.eq('partly').sum())} more partly)"),
        ('2 Sidewalk network', '"No sidewalk" corners confirmed (random sample)', int(sd.answer.eq('no sidewalk').sum()), len(sd), f"({int(sd.answer.eq('partly').sum())} partly)"),
        ('2 Sidewalk network', 'Final sidewalk length confirmed by 2+ sources or Street View', M2.confirmed_km, M2.sidewalk_km, 'km'),
        ('3 Crossings', 'Marked crosswalks found by Tile2Net/OSM (recall)', det, len(ver), ''),
        ('3 Crossings', 'Tile2Net/OSM crosswalk detections that were real (precision)', det, n_marked, ''),
        ('3 Crossings', 'Generated unmarked crossings that exist', ex, len(xc) + n_ms_cross, 'checked'),
        ('3 Crossings', 'Generated crossings placed correctly', int(xc.drawn_correctly.eq('yes').sum()), len(xc), 'checked'),
        ('4 Curb ramps', 'RampNet precision (unique ramps)', rn, rn, ''),
        ('4 Curb ramps', 'RampNet precision (raw points; duplicates counted as errors)', rn, rn_raw, ''),
        ('4 Curb ramps', 'RampNet recall (all confirmed ramps)', rn, ref, ''),
        ('4 Curb ramps', 'RampNet recall (ramps within 25 m of a panorama)', rn, ref - nopano, ''),
        ('4 Curb ramps', 'PBOT precision (records confirmed; 2 could not be seen)', pb, pb, ''),
        ('4 Curb ramps', 'PBOT recall (all confirmed ramps)', pb, ref, ''),
        ('4 Curb ramps', 'PBOT and RampNet combined recall', ref - sv_only, ref, ''),
        ('4 Curb ramps', 'RampNet agreement with PBOT (share of PBOT records RampNet found)', both, pb + cant, ''),
        ('5 Gap analysis', 'Automated "no ramp" confirmed in Street View', int((kept.ramp_there == 'no ramp').sum()), len(kept), ''),
        ('5 Gap analysis', 'Ramp-to-position matches confirmed', int(hc('06_ramp_to_position_matches.csv').serves_this_crossing.eq('yes').sum()), len(hc('06_ramp_to_position_matches.csv')), '')]
    out = []
    for step, meas, a, b, unit in rows:
        if unit == 'km':
            cnt = f'{a:.2f} km of {b:.2f} km'
        else:
            cnt = f'{a} of {b}' + (f' {unit}' if unit else '')
        r = a / b * 100
        if meas.startswith('Final sidewalk length'):
            r = M2.confirmed_share_of_sidewalk_pct          # from unrounded lengths
        rate = f'{r:.1f}%' if round(r, 1) != 100 else '100%'
        out.append((step, meas, cnt, rate))
    return pd.DataFrame(out, columns=['step', 'measure', 'count', 'rate'])


# RampNet points removed in step 05 as the same ramp as a matched PBOT ramp, inside the study area
SAME_RAMP_IN_AREA = int(pd.read_pickle(os.path.join(INTER, '05_same_ramp.pkl')).in_study_area.sum())

# ---- output ------------------------------------------------------------------------------------
pos = RS[['ramp_id', 'outcome', 'ramp_evidence', 'category', 'crossing_id', 'crossing_category', 'crosses', 'road_class', 'sidewalk', 'edge',
          'street_era', 'street_median_year_built', 'existing_ramps_at_corner', 'offset_to_ramp_m', 'street_view_ramp', 'street_view_match',
          'street_view_sidewalk', 'boundary_fix', 'inside_study_area', 'corner_id', 'geometry']].rename(columns={'ramp_id': 'position_id'})
ex = EI[['ramp_id', 'serves', 'location_detail', 'evidence', 'pbot_id', 'rampnet_id', 'pbot_install', 'gsv_link', 'geometry']]
o = pos.outcome
TA = pd.DataFrame([
    ('Ramp present (directional)', int(o.isin(['Required: ramp present', 'Deferred: ramp built, sidewalk missing']).sum())),
    ('Single diagonal ramp (substandard)', int((o == 'Required: single diagonal ramp (substandard)').sum())),
    ('No ramp: sidewalk missing', int((o == 'Deferred: no ramp, sidewalk missing').sum())),
    ('No ramp: truly missing', int((o == 'Required: no ramp').sum()))], columns=['outcome', 'positions'])
TA['share_of_all_positions'] = (TA.positions / len(pos) * 100).round(1).astype(str) + '%'
name = '06_gap_analysis.gpkg'
if os.path.exists(out_path(name)):
    os.remove(out_path(name))
write(pos, name, 'ramp_positions', web=True)
write(ex, name, 'existing_ramps', web=True)
write(gpd.GeoDataFrame(dict(name=['Glenfair study area']), geometry=[AREA], crs=CRS), name, 'study_area', web=True)
write_table(S, name, 'summary_outcomes'); write_table(B, name, 'summary_required_by_factor'); write_table(A, name, 'summary_checks')
write_table(TA, name, 'summary_all_positions'); write_table(accuracy(), name, 'summary_accuracy_by_step')
print(TA.to_string(index=False))
