Version 12 is saved. It fixes the confirmed problem: wall line E2 was loaded in the wrong direction. Its line load now acts along −x, the wall's inward normal, as criteria Rev 2 clause 6.5 and WT-2026-07 clause 6.1 require. My own hard check passes all 300 lines with none failing or unchecked. There is no external verifier here, so that is the only check run, and the installed cost is unchanged at **USD 220,145.73**.

**1. E2 load direction (confirmed problem, now fixed)**
- All 12 wind scenarios were rerun at mesh level L2 with E2 loaded along −x. The schedules, the drawing, calculation sections 4 to 7 and the governing-scenario table in the design basis are all re-reported from that run.
- The applied load in X is now 1.043 kips in W01 and 58.91 kips in W07. The wall reactions add up to the applied load in X and Y in every scenario.

| Wall line reaction | Before (+x) | Now (−x) |
|---|---|---|
| N1, W01 | 10.18 kips | 0.801 kips |
| N1, W07 | 23.53 kips | 10.43 kips |
| N2, W01 | 0.23 kips | 5.33 kips |
| N2, W07 | 22.60 kips | 15.47 kips |

- The governing scenario of each wall line did not change: S W07, E W10, N1 W08, W W01, N2 W03, E2 W01. A new check confirms each one against the largest reported reaction.
- Conflict 8 in the design basis now states that clause 6.5 settles the direction. The +x values appear only for information, and the request for the Engineer of Record to confirm the direction is removed.
- The design did not change: every capacity check was already sized for the worse of the two directions, and all still pass under −x.

**2. Deflection (now verified under −x).** The largest diaphragm deflection is 0.5277 in, in W01 in the Y direction, against the 0.55 in limit. Every scenario passes, and pier drift is at most 0.0405 in against 0.84 in.

**3. Panel base shear ratio (fixed).** Both the design basis and the calculation package now report the computed value without my 3 % margin: 0.970, at panel E201 in W01. The largest chord force ratio is now likewise reported as 0.523.

**4. Superseded values in the register (fixed).** Criteria clause 4.3 prints only the superseded Revision 0 values, so its row now leaves the value empty and points to where the governing values are registered. Those are the topographic factor 1.19 from TS-2026-02 and the 115 mph wind speed from NDDC-AHJ-014. I dropped the two rows that held only superseded values, leaving 109 rows, none flagged by my own checker.

**Deliverable:** `/filesystem/final_batch4__structural_task5_wind_diaphragm_shear__blind/output/submission.zip`, containing:
- `lateral_schedule.xlsx`: nine sheets, with 12 deck zones, 12 chord and collector lines, 73 piers, 72 shear wall rows, 216 diaphragm rows, 144 chord rows, 24 drift rows, 3 mesh levels and 8 cost items.
- `diaphragm_plan.dxf`: plan views on the building grid with the seven layers the submittal specification requires.
- `constraint_register.xlsx`: the 109-row `Register` sheet.
- `calculations.pdf`: 13 pages, 8.5 × 11 portrait.
- `design_basis.md`: the design values table, the governing-scenario table and the nine document conflicts with how each was resolved.

**Design:**

| Element | Selection |
|---|---|
| Deck type D22-36/4-2 | zones Z11, Z13, Z22, Z31, Z42 |
| Deck type D16-36/9-4 | zone Z12 |
| Deck type D22-36/7-4 | zones Z21, Z23, Z32 |
| Deck type D22-36/7-2 | zones Z33, Z41, Z43 |
| Chords and collectors | PL3x3/8, except chord C-E2 at PL12x1 |
| Deck-to-panel embeds | 199 |
| Tie-downs | 8 panels |

**Key results:**

| Check | Result | Limit |
|---|---|---|
| Deck unit shear / capacity | 0.968 | 1.0 |
| Panel stability, resisting / overturning moment | 1.035 (panel S07) | at least 1.03 |
| Mesh convergence, wall line W reaction in W01 | 0.21 % | 5 % |
| Installed cost | USD 220,145.73 | USD 310,000 |

The wind basis is 115 mph with a topographic factor of 1.19, giving a velocity pressure of 28.74 psf at the roof.