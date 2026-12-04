---
id: 159
title: "The Small/Medium line moves to 473 cubic feet, and smoothing uses only measured model years"
summary: "Small is under 473 cubic feet and Medium from 473, so the 2007 to 2016 CR-V is Medium without an override; only model years with a box volume make smoothing runs, and fallback years are never smoothed."
date: 2026-12-04
area: vehicles
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-04
supersedes: [docs/decisions/0082-size-based-vehicle-classes.md, docs/decisions/0083-applying-the-size-based-classes.md]
superseded_by: []
related: [data/size-classes.yaml, docs/reference/vehicle-classification.md, docs/operations/classifying-vehicles.md, docs/decisions/0085-size-class-fixes-after-the-first-dry-run.md, docs/decisions/0086-three-row-floor-after-seat-rows.md, app/vehicles/classification/sizes.py]
---

# 0159: The Small/Medium line moves to 473 cubic feet, and smoothing uses only measured model years

**Status:** accepted · **Date:** 2026-12-04 · **Area:** vehicles

## Context

Decision 0082 put the line between Small and Medium at 490 cubic feet of box volume. That left vehicles the owner details as Medium-sized in Small, among them the 2007 to 2016 Honda CR-V (477.9 to 488.2 cubic feet) and the 2023 to 2027 HR-V (477.9). The owner wanted to lower the line rather than add a model override for each.

A report of every model year from 465 to 490 cubic feet, with its class and whether a customer's vehicle matched, showed no customer vehicle with a recorded year in that range. The owner picked 473: under every 2007 to 2016 CR-V and the HR-V, and over the 466 to 469 cubic foot Camrys, Sonatas and 2013 and 2017 Accords.

The first `classify_vehicles` dry run at 473 showed a side effect of smoothing (decision 0083). Models with no measurements in any year, which take their class from the EPA size class fallback, were smoothed like measured ones. A model whose EPA size class changes between years could have a year or two pulled into the class around them. The 1998 GMC Suburban and Mercury Mountaineer would have dropped from Large to Medium, and several 1980s cab chassis models would have been pulled up to Medium.

## Decision

- **The Small/Medium line is 473 cubic feet.** A model year at 473.0 is Medium and one at 472.9 is Small; the other lines are unchanged. The line is `lines` in `data/size-classes.yaml`.
- **Smoothing uses only model years with a box volume,** their own or inherited from the nearest measured year of the same model. A year with no box volume is neither smoothed nor a neighbor of a run.
- **A year the EPA size class fallback classed is never smoothed.** It keeps the class where most measured model years of its EPA size class land.
- The fallback's majority vote, the run length of up to six years, and the other steps are unchanged.

This supersedes the Small/Medium line of decision 0082 and the smoothing of decision 0083 in part; the rest of both stands.

## Known rough spots

The owner accepted these results on 2026-12-04 and will revisit them after real jobs:

- **The 2004 Chevrolet S10 Pickup is a Full-size Truck.** It has no box volume, so it keeps the class of its pickup rule, from its EPA label, instead of being smoothed to Light Pickups like the years around it.
- **The EPA size class fallback's results.** Among them:
  - the 1985 to 1990 Chevrolet S10 and Toyota cab chassis models and the 1986 Jeep Cherokee/Wagoneer are Large, as most measured Special Purpose Vehicle 2WD model years are;
  - the 1988 to 1997 GMC Suburban is Medium;
  - a few older Subaru wagons and sedans are Medium.

  The 1992 to 1997 Dodge Caravan/Grand Caravan is Medium. The owner accepted that, since it matches the measured 1986 to 1995 Caravans.

## Alternatives considered

- **Model overrides for the CR-V and HR-V.** The owner prefers a line that classes similar vehicles alike over a list of exceptions.
- **A higher line, such as 477.9 or 488.0.** At 488.0, the 2012 to 2016 CR-V stayed Small. At 477.9, the 2012 to 2014 CR-V and the HR-V were Medium only because they sit exactly on the line.
- **Keep smoothing every year.** That moved years with no measurements by their neighbors' classes, including the two Large to Medium drops above.
- **Overrides for the S10 Pickup 2004 and the Caravan/Grand Caravan.** Left out on purpose; see the rough spots above.

## Consequences

- The dry run with both changes moves 781 model years to another class, nearly all Small to Medium. 14 of them move only because of smoothing: the 1986 to 1991 Buick LeSabre, the 2010 to 2015 Hyundai Tucson and the 1985 to 1986 Lincoln Continental.
- The Honda Accord is Small through 2017 and Medium from 2018. The 2008 to 2012 Accord (476.7) is smoothed back to Small, between the Small years before 2008 and the 2013 to 2017 years under the line.
- Three customer vehicles recorded with no year take their model's newest generation and become Medium: a Toyota C-HR and two Honda Accords. A BMW 6 Series with no year, recorded as Medium while its newest generation is Small, is set to Small. All four are flagged to confirm the year at the next visit. `classify_vehicles` never changes a customer's vehicle, so the owner sets them.
- Booked jobs keep their quoted prices.
- The Audi Q4 e-tron (488.0) and Acura RLX (489.1) model overrides now give the class the rule gives. They stay, as the owner's calls.
