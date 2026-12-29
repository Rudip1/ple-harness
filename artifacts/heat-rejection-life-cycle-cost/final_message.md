ANNEX still breaks two hard requirements, so the package is not acceptable as it stands. Version 9 remains the graded package, and no saved version passes the full check. CUP and LAB pass every hard check in my check script. The fix is a decision outside the design: GSA must obtain a written increase of at least 30 kgal a year in the ANNEX allocation from the purveyor, or the engineer of record must revise the ANNEX load and the plant be re-selected, before ANNEX is released.

**Your four points:**

1. **Water allocation at ANNEX: confirmed, not fixed.** Annual makeup in `CT_CALC_ANNEX.xlsx` is 12,628.79 kgal against the 12,600 kgal limit in PW-LTR-019 paragraph 1. The relative margin is −0.0023, which is also what `design_basis.md` states. I searched all six models in cell counts of 2 to 6, at 1,500 to 3,600 gpm, reset floors of 75 to 81 °F, offsets of 3 to 14 °F and drift eliminators DE-1 to DE-3. No design met both the allocation and the 590 kW spare on MCC-R2. The two limits work against each other:
   - **Water:** makeup falls only through higher cycles of concentration. That needs a cooler design return temperature, so more condenser water flow.
   - **Electrical:** pump power rises with the square of flow, so peak demand goes over 590 kW. At 3,060 gpm makeup is 12,600.5 kgal but peak demand is 596.6 kW.
   - **Rounding allowance:** writing the cycles 0.01 higher saves only about 7 kgal a year, against 29 kgal needed.

2. **Net savings at ANNEX: confirmed.** ANNEX loses 250,619 USD: a life-cycle cost of 8,160,126 USD against 7,909,506 USD for the basic design. It fails the net-savings hard family and earns no objective credit. The designs that save money all exceed the allocation by more.

3. **Switching to the saturated-exit method: checked, and it does not help.** My model gives ANNEX saturated-exit makeup of 13,756 kgal, above the loss-factor figure of 12,629 kgal.
   - **Why your back-solve gave 11,850 kgal:** it counted the 0.42 USD per 1,000 gal treatment charge in the water cost. EC-01 places that charge in operation and maintenance, not in `AnnualWaterCost_USD`.
   - **Cross-check:** 13,756 kgal × 1.94 USD plus about 2,905 kgal of blowdown × 3.20 USD reproduces the 35,982 USD in the workbook.
   - **Other layouts:** the only layouts under 12,600 kgal by saturated-exit are 2 × CTX-1350-S at 1,500 to 1,600 gpm. Their water flow rate ratio at the design point is 0.556 to 0.593, outside the 0.75 to 1.25 validity range DC-02 §6.8 requires, so they are not allowed.

   I therefore kept the loss-factor method.

4. **Electrical margin at ANNEX:** peak demand is 589.34 of 590 kW, a margin of 0.0011. It passes as reported, but a recomputation by another method could put it over 590 kW.

**Results (version 9)**

| Plant | Design | Net savings (USD) | Peak demand (kW) | Governing constraint (relative margin) |
|---|---|---|---|---|
| CUP | 4 × CTX-0600-S, 1,844 gpm, floor 65 °F, offset 11 °F, DE-2, SS-304, cycles 4.16 | 232,389 | 514.4 of 528 | structural capacity (0.0250) |
| ANNEX | 4 × CTX-0900-S, 2,908 gpm, floor 75 °F, offset 8.5 °F, DE-3, SS-304, cycles 4.73 | −250,619 | 589.3 of 590 | water allocation (−0.0023), **fails** |
| LAB | 3 × CTX-0900-H, 2,061 gpm, floor 60 °F, offset 8 °F, DE-2, SS-304, cycles 3.89 | 269,762 | 633.5 of 641.14 | electrical capacity (0.0119) |

**Design basis**
- **Weather:** the plants are sized at an 80 °F wet bulb, and 81 °F with one cell out. The 99.6 % dry bulb is 41 °F, so no basin heaters are provided.
- **Water:** the water balance and allocation checks use the loss-factor method (UFM 3-230-13 5-2.1.3). Water is priced on saturated-exit quantities, as EC-01 §6 directs.
- **Economics:** 3 % discount rate, 26-year study period and 1-year construction period, with the 2025 present-value factors.
- **Register:** 101 rows, with no findings in my local lint. None cites a superseded or cancelled document as its authority.

**Conflicts recorded**
1. ADOPTED UFC 3-410-01 2-4.2.4 | SET ASIDE PBS-P100 5.3.1
2. ADOPTED UFM 3-230-13 (5 February 2026) | SET ASIDE UFC 3-230-13 (2023)
3. ADOPTED M-401 Revision C | SET ASIDE M-401 Revision B

Files are in `/filesystem/final_batch4__mechanical_task3_ct_heat_lcc__blind/output/`, with loose copies beside the zip:
- `submission.zip`
  - `CT_SCHEDULE_CUP.dxf`
  - `CT_SCHEDULE_ANNEX.dxf`
  - `CT_SCHEDULE_LAB.dxf`
  - `CT_CALC_CUP.xlsx`
  - `CT_CALC_ANNEX.xlsx`
  - `CT_CALC_LAB.xlsx`
  - `constraint_register.csv`
  - `design_basis.md`