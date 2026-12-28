I've fixed the confirmed bearing problem and one of the unverified points, and saved the result as version 11 at an installed cost of **USD 231,983.76**. That is USD 1,311 more than version 10. My hard check gives 260 PASS and 0 FAIL, and its cost matches the bill of materials. No independent verifier was available, so that check is the only test.

The bearing requirement is not met everywhere. At the joists where two sheets lap, each sheet bears on 1.25 in, below the 1.5 in minimum. The framing is fixed, so no deck design can fix this. The engineer of record must accept a remedy before the deck is laid, and my check prints this as a referral line, not as a pass.

**1. Bearing (confirmed problem):**
- **Source:** joist schedule S-101 Rev 3, note N2, says the 2.5 in top chord width is shared by the two sheets that lap on a joist. That gives 1.25 in per sheet at end-lap joists, against the 1.5 in minimum of EOR-DC-RD-01 Rev 2 clause 10.6, NORDECK clause 7.4 and note N1.
- **Where a sheet runs continuously over a joist:** it bears on 2.5 in, which meets the minimum.
- **Catalogue scope:** NORDECK clause 4.1 puts bearing under 1.5 in outside the catalogue, so its end reaction does not cover the lap joists.
- **What `design_basis.md` now says:**
  - The determination is conditional on the remedy.
  - It names the action under note N1: the deck contractor reports every end-lap joist to the engineer of record (Sandalwood Marlow Structural Engineers, PLLC) before laying deck.
  - No project document states the remedy. The routes open are more bearing at the lap joists, or the engineer of record accepting the lapped condition by a check outside the catalogue.
- **Register:** note N2 and NORDECK clause 4.1 are added, for 141 rows. The zoning is unchanged by this, as you asked.

**2. Drifts touching a zone boundary (I confirmed this one and changed the design):**
- **Problem:** if a cell counts a drift that just touches its edge, the drifts at RTU-1 to RTU-4 reach the 22 gage strip at y 18–24. Under that reading version 10 reached 1.42 times its gravity capacity.
- **Fix:** I moved that strip from 22 gage into 18 gage zone Z3.
- **Result:** the design now passes under both readings, with a worst ratio of 0.928. The design basis states the convention.

**3. Overlapping drifts (no change):** EOR clause 5.4.5 takes the largest surcharge at each point, so drifts from two obstructions are not added. The design basis states this.

**4. Z2 deflection (no change):** clause 9.1 sets the limit under the live or snow load, so deflection is computed without dead load. The design basis states this basis.

**Design (3 zones, 13 rectangles, 2 gages, 3 fastener patterns):**

| Zone | Where | Gage | Pattern | Sidelaps per span |
|---|---|---|---|---|
| Z1 | West and east edge strips, and south-west corner up to y 18 | 18 | 36/9 | 5 SCREW-10 |
| Z2 | South band (y 0–18) and north band (y 168–180) | 22 | 36/9 | 4 button punch |
| Z3 | Interior, drift bands and inside the open-top enclosure MEP-PH-1 | 18 | 36/7 | 3 SCREW-10 |

**Governing results:**
- **Tightest check:** wind uplift in Z2, at a ratio of 0.928 (74.2 against 79.99 psf).
- **Gravity:** the highest ratio is 0.91.
- **Collector, seismic along x with overstrength:** 51.6 kip against the 58 kip limit.
- **Diaphragm deflection, seismic along y:** 1.243 in against the 1.60 in limit; the diaphragm is semi-rigid in every lateral scenario.

**Design basis values:**

| Item | Value |
|---|---|
| Ground snow load | 63 psf |
| Balanced snow load | 43.66 psf |
| Snow density | 22.19 pcf |
| Roof live load | 20 psf |
| Wind velocity pressure | 29.93 psf |
| Wind uplift zone width | 12.8 ft |
| Roof wind force along x / y | 118 / 152 kip |
| Seismic SDS / Ie / R | 0.44 / 1.25 / 3.25 |
| Effective seismic weight | 26.73 psf |
| Roof diaphragm design force | 195.4 kip |

**Drift surcharges at the outer faces:**

| Location | Face | Peak surcharge (psf) |
|---|---|---|
| MEP-PH-1 | W | 104.28 |
| SCR-N | S | 89.46 |
| PARAPET | N | 34.01 |
| RTU-1 | E | 98.17 |

The drifts inside the open-top enclosure, with a peak of 103.64 psf, are also designed for.

My last layout search ran out of time before finding a result, so version 11 may not be the cheapest compliant layout.

The deliverable is `/filesystem/final_batch4__structural_task7_roof_deck_design__blind/output/submission.zip`, holding:
- `deck_design.xlsx`
- `roof_deck_plan.dxf`
- `constraint_register.xlsx`
- `design_basis.md`