The overhead MEP for hall_seed005_d100 is routed and modelled. The current deliverables are saved as version 12, and all 129 lines of my check script pass, with none failing or unchecked.

**Main finding: there is no overhead band, so all three services run under the floor.** Keeping 460 mm clear below the 3025 mm sprinkler deflectors leaves only 2565 mm, which is below the 2600 mm minimum headroom. So the tray, busway and chilled water all run in the under-floor plenum, between the slab at −600 and the floor panels at −35, which the brief allows.

**Route lengths**

| Service | Length (mm) | Route |
|---|---|---|
| Telecom tray (635 × 127) | 43 812 | From the entry east along y 9635 between rows C and D, then back west along y 5400 between rows A and B |
| Power busway (128 × 147) | 43 112 | Trunk at x 1800, then lanes east along y 8935 and y 4700; supports at 1400 mm centres or less (1500 mm maximum on E-101) |
| Chilled water (114.3 OD plus 25.4 mm insulation, centre at −150) | 54 790 | Trunk at x 1800, lanes for rows A–B and C–D, plus spurs to the perimeter CRAHs |
| **Total** | **141 714** | Down from 160 964 mm in the first conservative design |

**Results against the requirements**
- **Clashes:** none deeper than 2 mm, with insulation included.
- **Connectivity:** each service is one network starting at the filled entry marker on the west wall at (0, 12480).
- **Row coverage:** every row is covered for at least 80 % by all three services, within 2500 mm across the row. The tightest is row A for tray and busway at about 0.805–0.83, depending on whether you measure by row span, rack count or rack length.
- **CRAHs:** chilled water passes within 2500 mm of every CRAH, including the perimeter units.
- **Sprinklers and headroom:** the smallest clearance from a service top to a sprinkler deflector is 2007.5 mm.
- **Other code rules:** tray and busway are at least 300 mm apart on one axis, and there is no chilled water in the space above any PDU.
- **Schema:** the model validates as IFC4 with `express_rules=True`.
- **Script:** it runs in about 8 s with no network and without reading the drawings. Two runs gave identical files.

**Change in this last step:** I corrected the columns from 500 mm to 600 mm square. No sheet prints the column size, so I measured the symbol on M-101 at 590 mm against the 1200 mm CRAH on the same sheet; 500 mm would draw noticeably smaller. Everything still clears the larger columns; the nearest solid is a containment roof 50 mm from a column face.

**Cross-checks against the drawings:** my check script re-measures several inputs from the sheet pixels and compares them with the model:
- **Sprinkler heads:** 104 found on F-101, each within 0.7 mm of a modelled head.
- **Columns:** 8 found on M-101, centres within 12.9 mm.
- **Slab level:** −599 mm measured on A-301, against −600 mm modelled.
- **Service entry:** the marker on M-101 has a radius of about 419 mm, and every service starts inside it.

**Optional items**
- **Included:**
  - clearance values stored on the sprinklers, PDUs and route summary;
  - the under-floor versus overhead length split;
  - elevations on every segment;
  - busway supports;
  - `output/reconciliation.json`, which logs each drawing note and how it was applied.
- **Not modelled:** explicit service drops. A drop through the access floor would itself clash, and the reason is logged in the JSON.

**Remaining cost:** further length savings looked marginal. The main trade-off is that moving the chilled-water A–B lane south far enough to reach CRAH-02 directly would break coverage of row B, so that CRAH keeps a 1325 mm spur.

Files are in `output/`:
- `solution.py`
- `model.ifc`
- `reconciliation.json`