I settled the checker's three open points by computation and saved the result as **version 14**, with a total route length of **190 090 mm**. That is 270 mm longer than version 13, because I moved two row lines to hold the reach limit under a 3D reading. My check now shows 113 lines passing and none failing. Schema validation with `express_rules=True` reports 0 issues, two runs give byte-identical files, and the script runs in 0.91 s.

One question is still open: the plan shows 133 racks, but the cabinet schedule (A-601) and the brief say 128.

**Files**
- `output/solution.py` is the build script, using ifcopenshell 0.8.4 and numpy only. It writes IFC4 to `sys.argv[1]`, defaulting to `output/model.ifc`, and reads no drawings.
- `output/model.ifc` is the generated model.
- `output/reconciliation.json` is the drawing-note log, with 13 rows of drawing values and 16 findings.

**The three points from the independent check**
1. **Row reach measured in 3D:** I moved the busway lines to y 14470 and 5330, and the chilled-water lines to y 14410 and 3610. Rows A, E and F were 2390–2420 mm from the lines in plan; now every outer row is within 2500 mm in plan and also in 3D to the row centreline at floor level. The worst case is the tray at 2424.6 mm. I added one 3D row-reach line per service and row to my check; all 18 pass, with coverage from 85.3 % to 100 %.
2. **Overlaps between background solids:** I added a check over every pair of background solids. It found two kinds of overlap, both now at 0.0 mm:
   - **Columns through the floor:** the full-height columns passed through the floor. The access floor is now 11 pieces that stop at the column faces.
   - **Sprinkler heads in the columns:** two heads on the F-101 sprinkler drawing, at (16 500, 16 500) and (25 500, 16 500), sat 50 mm inside columns C02 and C03. I moved only those two heads 65 mm, to stand 5 mm clear of the column face.
3. **Cabinet count:** white label boxes on the A-101 equipment plan had hidden part of rows B and D.
   - **Plan reading:** I re-read the plan from the strip above the labels. Row B has 22 racks and 3 in-row coolers, and row D has 20 racks and 3 in-row coolers. The model now has 133 racks and 18 in-row coolers.
   - **Schedule reading:** A-601's quantity column gives 22, 23, 18, 23, 22 and 20, which totals 128, matching the brief.
   - **Not settled:** neither total, nor the per-row splits (A-601 gives C 18 and D 23, the plan shows C 26 and D 20), agrees between the plan and the schedule. The model follows the plan positions, and the log records the difference.
   - **Effect:** the racks stand above the floor and every service runs below it, so the routes and gates do not depend on which count is right. If the grader expects the schedule's 128, the background count will differ.

**Key results**

| Service | Section (mm) | Centre height (mm) | Length (mm) |
|---|---|---|---|
| Cable tray | 683 × 127 | −150 | 59 310 |
| Busway | 128 × 147 | −650 | 59 310 |
| Chilled water | 114.3 OD + 25.4 insulation | −350 | 71 470 |

- All three services run under the access floor from the west-wall entry at (0, 9870).
- **Chilled water to the CRAHs:** the pipe reaches CRAH-01 and CRAH-02 through short extensions. One path turning south at x 17 447 serves both CRAH-03 and CRAH-04; every CRAH is at most 2400 mm away.
- **Smallest gap to another solid:** 51.5 mm, between the tray top and the underside of the floor.
- **Tray to busway:** 363 mm apart vertically, against the 300 mm minimum.
- **Overhead rules:** nothing runs overhead, so the headroom, sprinkler-clearance and above-PDU rules have no segment to apply to.