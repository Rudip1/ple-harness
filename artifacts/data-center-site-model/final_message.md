The final submission is `submission/model.ifc`, saved as version 4. All 104 lines of my own check script pass in Phase 1 alone and at full build-out, and the independent check reproduced every result with no problem open. No oracle was available, so the real verifier has not run on it.

The model is an IFC4 file with 7 buildings, their storeys and layout property sets, and the road, power-line and connection data stored on the site.

**Layout**
- **Road:** a single entrance at (180, 0) on the south frontage. One continuous 6 m road runs north through the upland corridor and then along y = 188, with spurs to x = 240 and x = 104.
- **North of the wetlands:**
  - DH_P2 (Phase 2): x 20–95, y 196–258, 9 m high, 2 storeys, 9,300 m² floor area.
  - DH_P1 (Phase 1): x 100–175, y 196–258, 9 m high, 2 storeys, 9,300 m² floor area.
  - Berm: x 188–234, y 204–215, 8 m high.
  - Generator yard: x 204–226, y 225–258, 3 m high.
  - Substation: x 255–300, y 196–228, 8 m high.
  - Cooling plant: x 255–300, y 232–258, 6 m high.
- **South:** a 2,025 m² retention basin at x 30–75, y 20–65.
- **Medium-voltage lines:** utility entry to substation, substation to DH_P1, and substation to DH_P2 (Phase 2). Every line ends at or within 0.71 m of the substation, and no line runs under a building of another phase.

**Results**

| Check | Phase 1 | Full build-out | Limit |
|---|---|---|---|
| Weighted cost (power-line length + 0.3 × road length) | 269.8 | 437.1 | 314 / 473 |
| Noise at R1 | 37.75 dB(A) | 38.27 dB(A) | 42.35 dB(A) |
| Noise at R2 | 37.22 dB(A) | 37.41 dB(A) | 42.35 dB(A) |
| Building footprint | 7,986 m² | 12,636 m² | 13,529.6 m² |
| Retention area required | about 1,196 m² | about 1,749 m² | 2,025 m² provided |

- **Generator yard:** it is 29 m from every occupied building (28 m required). It cannot be seen from either receptor: DH_P1 blocks the view from R1 and the berm blocks it from R2.
- **Setbacks and access:** every building is at least 20 m from the lot lines (18 m required). The furthest building from the road is 15.5 m away (18 m allowed).
- **Wetlands:** buildings stay well clear of the 8 m buffers, and no road crosses a wetland.
- **Data halls:** 4.5 m floor-to-floor and an aspect ratio of 1.21, both within the limits.

Version 4 costs 437.1 rather than the 430.6 of version 3. I extended the power-line ends to the substation so each line joins it within the brief's 2 m tolerance, which removed a risk to feasibility. Feasibility is all that is graded, so I did not optimise further.

My check script is `/tmp/ple-gate/hard_check.py`, the model generator is `/tmp/design.py`, and the first baseline copy is in `/tmp/base/`.