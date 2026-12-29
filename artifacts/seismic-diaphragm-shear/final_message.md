The package is complete and saved as version 13; my own hard check passes with 856 lines PASS, 0 FAIL and 0 UNCHECKED. The design changed to settle the three open points, so the installed cost rose from 338,702.56 to **342,830.56 USD**, still under the 395,000 USD cap in PROC-114 Rev 2. No verifier was available, so these are my own checks only.

**Deliverable:** `/filesystem/final_batch4__structural_task6_seismic_diaphragm_shear__blind/output/submission.zip`, holding the five files flat. Loose copies of `design_record.json`, `diaphragm_plan.dxf`, `seismic_calculations.xlsx` and `design_basis.md` are also in `output/`; `constraint_register.xlsx` (103 rows) is inside the zip only. The drawing title reads Revision 2, LRFD.

**How the three open points were settled**

1. **Deflection limit of 4.0 in (SDC-02 Rev 2 §7).**
   - The reported figure is the peak total movement of the semi-rigid model, in which the walls are springs to ground. It therefore already includes the wall drift; a new check line confirms this in every case.
   - The hard check now also adds the largest wall drift a second time, as the conservative reading. The worst case is S10 at 3.850 in, then S06 at 3.826 in and S12 at 3.757 in, all under 4.0 in.
   - On the prescribed 10 ft grid, S12 is now 3.614 in. A re-run on a finer 5 ft grid gives 3.773 in.

2. **S12 west wall force above the applied load.** The excess came from two errors in my model, both now fixed.
   - The wall mass at the fastened edge (X = 180 ft) counted a full 10 ft strip of wall where it should count half.
   - Part of roof-top unit RTU-3, which sits on the edge of roof opening RO-1, was assigned to points inside the opening and dropped. It now goes to the nearest deck point, in every case.
   - The west wall force is now 105.44 kips, equal to the hand calculation of the applied force to within the 0.5 % check tolerance.

3. **Wall anchors at the joist seats (S-201 Rev 2 notes 1 and 4).**
   - The joists run E-W at 6 ft centres and seat on the west and east walls, so those walls now have WA2 anchors at 6 ft, one at every seat. This adds 4,128 USD.
   - The south and north walls have no joist seats, so their anchors stay at 10 ft, a spacing the RPC catalogue Section 7 permits.
   - I added a register row for S-201 Rev 2 note 1, and `design_basis.md` states all three resolutions.

**Design**
- **Wall system:** intermediate precast shear walls, a bearing wall system, with R = 4, overstrength 2.5 reduced to 2.0 for the flexible diaphragm, and Cd = 4 (UFC 3-301-01 Table 3-1). Ordinary precast walls are not permitted in Seismic Design Category D, so this is the cheapest permitted system.
- **Deck attachment patterns:**

| Zone | Pattern |
|---|---|
| Z1 | P5 |
| Z2 | P3 |
| Z3 | P3 |
| Z4 | P4 |
| Z5 | P4 |
| Z6 | P4 |
| Z7 | P2 |
| Z8 | P4 |
| Z9 | P4 |
| Z10 | P4 |
| Z11 | P3 |
| Z12 | P4 |

- **Chords and collectors:** south and north chords are C2; west and east chords and all drag struts are C1.
- **Walls:** no panel-to-panel joint connectors, and one BA2 base tie-down on each of the 81 panels.

**Cost (USD)**

| Item | Cost |
|---|---|
| Deck | 71,282.56 |
| Chords, collectors and drag struts | 29,412 |
| Base tie-downs | 73,710 |
| Wall anchors | 18,576 |
| System detailing premium | 149,850 |
| **Total** | **342,830.56** |

**Largest wall load per line**

| Wall line | Largest load (kips) | Case |
|---|---|---|
| South | 160.92 | S05 |
| North | 165.22 | S09 |
| West | 165.09 | S10 |
| East | 166.36 | S08 |

The highest governing in-plane tie-down utilisation is 81.6 %, on the south wall.

I did not re-run the search for cheaper deck patterns after the model fixes. With the lower S12 deflection, the only change I see worth trying is zone Z10 down to P3, which would save about 157 USD.