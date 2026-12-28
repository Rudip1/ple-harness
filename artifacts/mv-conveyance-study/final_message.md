The study package is complete and saved as version 30, which passes my own check in full: 735 lines pass, none fail and none are unchecked. The seven recommended conveyances now total **1,513,652 USD**, up from 1,488,071 USD because fixing the jam-ratio breach (point 1) cost about 26,000 USD.

**1. Jam ratio — this was a real breach, now fixed.**
- The cable data sheet (clause 4.5) defines the ratio as duct inside diameter over cable diameter, with no 1.05 factor; the reported 3.209 was already that plain ratio.
- Clause 3 allows the cable diameter to vary by ±5 %. At the large end, 500 kcmil cable in 5 in duct gives 3.056, inside the 2.8–3.2 band to avoid, so the 5 in duct could not be built safely.
- C01, C02 and C03 now use 6 in duct: 3.82 nominal, and 3.638 to 4.021 across the tolerance.
- C04 and C07 keep 5 in duct at 3.786, C06's riser cable is 3.509, and the bored road crossings stay in 6 in steel conduit at 3.698. All stay outside the band across the tolerance.
- The check script now works the ratio out from each duct size at both tolerance extremes.

**2. C05 interior rules.**
- The new checks find the wall crossings by tracing the C05 route through the building's room schedule.
- The enclosed tray crosses two 2-hour walls, ER-A/COR-1 and COR-1E/MR-1. The 4 in steel sleeves there are 35.76 % full, under the 40 % limit.
- The sleeve and fire-stop counts match the take-off, and the route stays at least 15 ft from the secure room (the limit is 10 ft).

**3. Manhole spacing.**
- UFC 3-550-01 clause 3-11.6 allows at most 600 ft between structures, and at most 200 ft from a riser pole or pad-mounted transformer to the nearest structure.
- C07's first pull was 590 ft, too close to the limit. I moved the manhole C04 and C07 share to (1015, 1087), which makes it 575 ft, with 91.2 ft on to the warehouse W-3 transformer pad. This also saved about 1,100 USD.

**4. Electrician wage.**
- RFP 2.1 and 29 CFR 1.6(c)(2)(ii) make the latest revision issued before award govern, so Mod 5 (60.80 + 31.59 USD/h) stays.
- Mod 5 prints that rate with an older date than Mod 2's 65.00 entry. That is now finding F10, asking the Contracting Officer to confirm the rate before award.
- Register row R89 cites the regulation.

**5. Findings.** F09 reports that the geotechnical report's Table 2 lists borings B-7 and B-10 as soil Type B. The boring logs and design standard clause 4.12 make them Type C, which the design already uses.

| Item | Recommended conveyance | Cable (kcmil) × sets | Route (ft) | Total project cost (USD) |
|---|---|---|---|---|
| C01 | Concrete-encased ductbank, 6 in duct | 500 × 2 | 826.64 | 305,289.13 |
| C02 | Concrete-encased ductbank, 6 in duct | 500 × 2 | 1152.33 | 421,379.63 |
| C03 | Concrete-encased ductbank, 6 in duct | 500 × 1 | 472.43 | 110,201.23 |
| C04 | Concrete-encased ductbank, 5 in duct | 250 × 1 | 1247.89 | 278,707.65 |
| C05 | Enclosed tray with steel sleeves | 250 × 2 | 400 | 150,560.25 |
| C06 | Overhead, ACSR 1/0 (350 kcmil riser cable) | 350 × 1 | 1942.97 | 124,622.03 |
| C07 | Concrete-encased ductbank, 5 in duct | 250 × 1 | 666.27 | 122,891.92 |

The workbook has all 11 template sheets with the template headers:
- 34 Alternatives rows, which price every conveyance type including the ones the criteria do not permit;
- 636 take-off lines;
- 90 register rows;
- 10 findings.

Direct cost through cost per foot in Alternatives, and the loaded labour rates, are live formulas.

Files are in `/filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/`:
- submission.zip (contains conveyance_study.xlsx and conveyance_study_report.md)
- conveyance_study_report.md (the same report, outside the zip)