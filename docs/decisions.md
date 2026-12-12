# Design Decisions and Limitations

This file records why the method works the way it does. Step numbers follow the repository (00 to 06).

> Threshold values appear in the code. Their justification and sensitivity analysis are in the paper.
> Quantitative results are held pending publication.

---

## 1. Framework decisions

| Decision | Reason |
|---|---|
| **Establish where ramps should be first, then where they are** | A missing ramp leaves no trace in an image. It can only be found by knowing where a ramp is expected. |
| **Count ramp positions, not corners** | A corner can need two ramps, one per crossing. One ramp does not serve both directions, so a corner count would hide gaps. |
| **Split positions into required and deferred** | A ramp is useful only if there is a sidewalk to land on. Where a sidewalk is missing at either end, the ramp is deferred until the sidewalk is built. |
| **No full human audit as ground truth** | The method is meant to scale to a whole city, where a full audit is not realistic. |
| **Humans check only where sources disagree** | Agreement between sources is accepted; disagreements are reviewed in street-level imagery. This keeps human effort proportional to uncertainty rather than to area. |
| **Public streets only** | Ownership follows municipal street type codes. Private lanes, driveways and parking aisles are excluded, because the city is not responsible for ramps there. |

## 2. Decisions by step

### 01 Street skeleton
- **Municipal centerlines plus OSM residential streets missing from them.** Neither source alone is complete.

### 02 Sidewalk network
- **Four sources, combined by vote.** Two or more sources reporting a sidewalk makes it confirmed. A single source makes it provisional, to be reviewed.
- **Aerial segmentation counts only as evidence of presence.** Failing to detect a sidewalk in an aerial image is not evidence that none exists, since trees and shadows obscure them.
- **Partial sidewalks retain sidewalk status.** In street-level review, only "no sidewalk" reclassified a segment as missing.

### 03 Crossings
- **Every leg of every public intersection is a crossing.** Oregon law (ORS 801.220) makes unmarked crosswalks legal at intersections.
- **On main roads, only marked crosswalks are in scope.** Unmarked arterial crossings are legal, but there is no clear evidence pedestrians are directed to them. Required counts on main roads are therefore a lower bound.
- **Ramp evidence alone does not create a crossing.** An earlier iteration added arterial crossings because ramps sat at them. Aerial review showed this was wrong and they were removed. Only crossings confirmed by a reviewer were added.
- **A ramp at a crossing outside the study set counts as "not at a crossing."** This keeps the required-versus-existing comparison consistent.

### 04 Required ramps
- **One ramp per crossing end** (PROWAG R203.6.1).
- **A single diagonal ramp is recorded as substandard.** PROWAG permits it only where two ramps are technically infeasible in alterations. Feasibility was not assessed corner by corner, so "substandard" means "does not meet the default rule."

### 05 Existing ramps
- **Municipal records and model detections are matched one to one within a fixed distance tolerance.** Outcomes are stable across a range of tolerances.
- **Model operating point follows the RampNet authors' recommended threshold.**
- **Duplicate detections are merged.** Detections falling near a ramp already confirmed by another source are treated as the same ramp. Many sit in the roadway, because the model sees a ramp from across the intersection and the distance estimate pulls it off the curb.

### 06 Gap analysis
- **Ramps are matched to positions by corner, within a fixed tolerance.** Generated crossings sit farther from the corner than built crosswalks (see limitations), so a point-to-point match would fail. Required positions are served first; remaining ramps serve deferred positions.
- **Counts are reported over all positions,** required and deferred together. This shows the full gap and how much of it comes from missing sidewalk rather than missing ramps.
- **Deferred positions with no ramp were not individually hand-checked.** Both sources agree no ramp is present, which follows the disagreements-only rule.

## 3. How accuracy is measured

- **Reference set:** ramps confirmed either by agreement between sources or by street-level review of single-source reports.
- **Recall:** of the confirmed ramps, the share a given source found.
- **Errors are described as counts and types rather than a precision rate.** The study area is small and only disagreements were checked, so the error profile shows the *kind* of mistake each source makes rather than a reliable precision figure.
- **Agreement is not accuracy.** The share of municipal records that the model also found is an agreement rate, not a measure of correctness, because the municipal inventory is itself incomplete.

## 4. Limitations

1. **Crossing placement.** Generated crossings sit farther from the corner than built crosswalks. Outcomes are unaffected because matching is by corner, but the placement rule needs revision. Left for future work.
2. **Deferred positions were not hand-checked.** They rest on agreement between the two automated sources. At required positions, that agreement did miss some real ramps, so "ramp present" may be a slight undercount.
3. **The sources are not fully independent.** The detection model was trained in part on municipal records. Only a sample of agreements was re-checked, so recall figures should be read as upper bounds.
4. **Main-road scope.** Unmarked arterial crossings are excluded from scope, although some carry existing ramps, which suggests the city treats them as crossings.
5. **Compliance not assessed.** Running slope, landings and detectable warnings were not measured. "Ramp present" means a ramp exists, not that it meets standards.
6. **Street era is a proxy,** based on the median year built of nearby buildings.
7. **Imagery dates vary** (2011 to 2026, most recent). Changes since the capture date may be missed, and some panoramas are partly occluded by parked vehicles.
8. **One small study area.** Results are not yet tested at city scale.

## 5. Next steps

- **Crossing placement:** position crossings at the corner, using curb geometry.
- **City-scale run:** apply the pipeline to all of Portland.
- **Ramp compliance:** determine what can be measured from imagery and what requires other data.
- **Sidewalk completeness:** the gap analysis points to sidewalk completeness as the critical follow-up question.
- **Prioritization:** join results with sociodemographic and destination-access data.
