I've written the Section 7 validation memo and its requirements register. The short answer is that the E119 companion simulation does not validate against the certified test. My check script passes on every line and the files are saved as version 10.

One change you should know about first: the paragraph for Bianca (memo §13) now carries no simulation numbers. Our QA Verification Standard §3 bars sending a CFD result to a client without verification evidence, and none exists for this run. The paragraph gives the determination, the 118 min test value, why 129 min can't be used and the rating position. Whether to send it today is your call.

**Assembly:** The run uses geometry revC, which matches every parameter in Ironwood's certification §1.2:

| Parameter | revC = certified |
|---|---|
| Leaves | 50 mm each |
| Open cavity | 205 mm |
| Overall | 305 mm |
| Tie gauge | 3.8 mm |
| Tie spacing | 600 mm o.c. |
| Tie embedment | 25 mm |

- **Thin record:** The only evidence that the run used revC is the header of its own results file. It has no case setup, mesh log or solver log of its own.
- **Drawing:** Measured from the drawing image and scaled to 305 mm, the section reads 49.8 mm, 204.4 mm and 50.8 mm, within one pixel of the certified sizes. The tie details are as read from the drawing notes and were not measured.
- **revD:** revD, with a 610 mm parapet, was emailed at 16:12 on 10/09. It is not in the run and would fall outside the certification.

**Governing criterion:** The single-point 181 °C rise governs in both test and run.
- **Test:** 118 min, against 163 min for the 139 °C average criterion.
- **Run:** 131 min, against 176 min for the average.
- **Stub:** The 131 min prediction in the section 7 stub stands.

**Experimental value:** I adopt 118 min from Red Butte's report §5.2. Bianca's 129 min is inadmissible under our Validation Procedure §6. There is no reissued report, calibration certificate or statement that it replaces the original.

**Result:** S = 131 min, D = 118 min, E = +13 min, u_val = ±9 min.
- **Against the criterion:** The error exceeds the 11.8 min criterion (10 % of 118 min) by 1.2 min.
- **Against the uncertainty:** It exceeds the 9 min uncertainty by 4 min, so it is a real model error rather than scatter.
- **Direction:** The run predicts the wall lasting longer than it did, which is the unsafe direction.
- **Largest clearing prediction:** 129.8 min would have cleared the criterion.
- **Method check:** The memo reproduces the procedure's own §8 worked example (+6 min, 12 min, 9 min).

**What the model gets wrong:**
- **Separation between the criteria:** 45 min in the test and 45 min in the run.
- **Governing point above the nine-point mean:** 85 °C in the test and 91 °C in the run.

So the hot spots at the ties are reproduced, and the error is a uniform 13 min delay in heat getting through the whole wall. The rework belongs in radiation across the cavity, a multi-region wall model and temperature-dependent properties (Modeling Standard rev 4 §3.4, §3.5 and §6). It has not started. The only case setup on file is the one inherited from Dry Wash Aerospace, with radiation off. Change order CO-002 is a mesh refinement on two wildfire cases only.

**Rest of Phase 1:**
- **Wildfire cases:** It is not documented that they use the same wall treatment as the companion run. Because they could carry the same delay, none of their through-wall temperature histories should be produced until the rebuilt treatment is documented and revalidated against the E119 test.
- **Emissivity:** Report §4.1 says surfaces radiate at emissivity 0.9 (dimensionless), but the setup on file has radiation off.
- **10/27 test:** The report calls it a wildfire test and the staffing sheet calls it a confirmatory E119 test.
- **Uncertainty values:** The 9 min uses the procedure's default values; no project-specific breakdown is on file.

**Wildfire claim:** This exercise speaks at most to E119 accuracy for this wall and establishes nothing about wildfire performance. Closing that gap needs a certified physical test of the same wall under a wildfire-type exposure. Any future comparison must be reported as simulation, test, error and uncertainty on one line, citing the test report and the run.

**Rating:** The wall is certified at 1 hour because 118 min is 2 min short of the 120 min two-hour threshold. If 129 min were ever substantiated, it would clear that threshold by 9 min. Only Red Butte (by reissuing its report) and then Ironwood (by a new certification) may act on that.

**Stamp:** "CFD thermal analysis only. Fire-resistance rating certified separately by others."

**Checklist:** The memo lets you close item 6; items 1 and 8 were already closed. Items 2, 3, 4, 5, 7, 9 and 10 stay open.

Files are in `/app/files/output/`:
- CFDME-2025-041_E119_validation_memo_20251010.docx
- CFDME-2025-041_E119_requirements_register.xlsx — 61 rows, identical to the register in memo §15