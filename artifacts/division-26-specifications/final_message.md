The Division 26 package is complete and saved as version 16. My own hard-requirement check passes all 479 lines with none failing. No official verifier was available, so that check is the only one run. Every section opens, starts with its `SECTION nn nn nn` line, carries PART 1, 2 and 3, ends with `-- End of Section --`, and has no unresolved bracketed choices left.

**Files**
- `/filesystem/final_batch4__electrical_task8_electrical_specs__blind/output/submission.zip`
  - `specs/26 05 73 POWER SYSTEM STUDIES.docx`
  - `specs/26 20 00 INTERIOR DISTRIBUTION SYSTEM.docx`
  - `specs/26 24 13 SWITCHBOARDS.docx`
  - `specs/26 32 15 ENGINE-GENERATOR SET STATIONARY 15-2500 KW, WITH AUXILIARIES.docx`
  - `specs/26 36 23 AUTOMATIC TRANSFER SWITCHES AND BY-PASS-ISOLATION SWITCH.docx` (the "/" in BY-PASS/ISOLATION is a "-" in the file name only)
  - `design_basis.xlsx`, with sheets Sections (6 rows), Feeders (17), ShortCircuit (11), Photometric (36), StepLoad (3), Register (121) and Findings (11). It also carries an extra Summary sheet.
- A readable copy of the workbook is at `output/design_basis.xlsx`.

**Key design results**
- **Feeders:** the service is 5 sets of 250 kcmil copper XHHW-2 with a 4/0 ground in 4 in PVC: 251.5 ft, 1.576 % voltage drop, 14.99 % fill, 1275 A against the 1250 A design load.
  - The modelled raceway for LE1 is too small for any compliant conductor, so I enlarged it to 1-1/2 in EMT (37.67 % fill), recorded as Finding F01.
- **Short circuit:** the transformer is 1000 kVA (UP-4410 Rev 2). Each bus is rated at the next standard rating above its calculated fault, with no series ratings:

| Bus | Available fault (kA) | Specified rating (kA) |
|---|---|---|
| MSB | 17.178 | 18 |
| HM1 | 11.291 | 14 |
| H1A | 15.179 | 18 |
| H2A | 10.385 | 14 |
| ATS-E | 15.267 | 18 |
| HE1 | 14.341 | 18 |
| ATS-L | 10.88 | 14 |
| 208 V panels | 2.788 to 5.84 | 10 |

- **Lighting:** all 36 spaces meet their illuminance targets with the fewest luminaires. The building lighting power density is 0.2605 W/ft² (10,002 W over 38,400 ft²) against a 0.285 limit.
- **Generator step loading:** 3 steps, with the life-safety loads (ATS-L) first.
  - The voltage dips are 2.496 %, 9.068 % and 9.143 % against the 15 % limit, and the longest recovery is 1.331 s against 3 s.
  - Putting all the ATS-E loads on in one step would give a 16.94 % dip, so 3 steps is the minimum.
- **Transfer switches:** ATS-L is 100 A with bypass-isolation, and ATS-E is 260 A.

**Changes in this last version**
- **Elevator:** the elevator paragraph is back in 26 20 00; its controller and cab lighting are fed through ATS-L.
- **Section titles:** the guide-specification titles are used in every heading, file name, cross-reference and the Sections sheet. The scope of work uses shorter titles for 26 32 15 and 26 36 23; this is recorded as Finding F10.
- **Surge protection:** 26 20 00 now names switchboard MSB and panelboard LC1 as the surge-protection locations.
- **Motor contribution (new Finding F11):**
  - I recomputed it by the method in SCB-01 Rev 1, using the motor currents in the mechanical schedule M-601. For the motors on ATS-E/HE1 that gives 103.4 A, or 0.4136 kA. The one-line note and the old study table used 77.6 A, or 0.31 kA.
  - For HM1 I kept the 182 A on the one-line diagram. M-601 gives no currents for the normal-power motors, so no document provides a better figure.
  - The specified ratings do not change.