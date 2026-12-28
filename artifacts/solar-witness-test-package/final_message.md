The package is finished and saved as version 6, with all 44 checks passing. The Word document is filed in the document store at `/DER_Program/Commissioning/Municipal/Municipal_Witness_Test_Package.docx`. A byte-identical local copy is at `/filesystem/Commissioning/Municipal/` (md5 6cab8436…), and the check script compares the two live on every run.

**The two points the reviewer could not verify**
1. **Case tracking:** I read case #45, #47 and #48 back from OpenProject.
   - Case #45 is Closed at 100 % done.
   - #47 (Darnwick) and #48 (Holcott) are linked to #45, assigned to M. Halbrook and due 08/15/2025.
   - The arrays the package sends to witness test are exactly those two scheduling items.
   - The comment text on #45 could not be read back: the available tools cannot list a work package's comments, and the SQL database is empty. Its only evidence is the activity id (61) OpenProject returned when I posted it.
   - #47 and #48 are still "New" because the workflow refused the status change.
2. **Holcott nameplate:** the package now states the rule from DIS-01 Rev 4 §3.1. A site's nameplate is the sum of the manufacturer-rated AC outputs, and a lower figure counts only with a §3.6 control certification plus an approved control narrative.
   - A single Selvix SV-720 is rated 720 kW (CEL-2024-Q4, Inverters row 29), so the checklist's 510 kW is not the §3.1 nameplate unless that recognition is on file. No document provides it.
   - On either figure Holcott is in program scope, Category 2, and still needs the witness test.
   - The commissioning coordinator confirms the unit count and the nameplate basis on the test plan.

**Determinations, unchanged, for the record as of 07/14/2025**
- **Scope:** five arrays are in scope. Tresbay Community Center is out because it withdrew on 07/09/2025.
- **Carriage on the current list (CEL-2025-Q2):**

| Array | Installed inverter | Call |
|---|---|---|
| Cravenwood High | Solmery Power SM-215K-3P | Carried, row 6 |
| Lockmere Middle | 4 × Torvane Electric TE-180K | Carried, row 14 |
| Marden Falls WRF | 4 × Solmery Power SM-245K-3P | Carried, row 7 |
| Darnwick Elementary | Arvexa PV-750 | Not carried: on neither list edition |
| Holcott Library | Selvix SV-720 | Not carried: only on the superseded CEL-2024-Q4, whose footnote confers no eligibility (ENG-PRC-014 §3, corollaries 3–5) |

- **Matching records:** the commissioning wiki pages name the same inverters as the PDF checklists.
- **Witness tests for Darnwick and Holcott:**
  - **Tests:** per IEEE 1547.1, the protective-function trip tests, the anti-islanding test and the ride-through checks.
  - **Who:** the customer or its commissioning agent performs them, and an Alleniom witness engineer witnesses.
  - **On file first:** the re-marked checklist, the manufacturer's certificate of conformance or factory test report, the test plan with unit count and settings sheet, calibration records and the scheduling correspondence.
  - **No early operation:** permission to operate is not issued before the test or conditionally on it.
- **Gaps flagged, each with who acts:**
  - The procedure cites DIS-01 §6 for ride-through criteria, but that section prints none. Standards Engineering confirms them before the test.
  - The current list has no relay tab. The coordinator records any stand-alone relay, or confirms the functions are inside the inverter.
  - The current list has no firmware column. The coordinator records the firmware and Standards Engineering confirms it.
  - The Darnwick, Holcott and Cravenwood checklists do not state unit counts.
- **Arrays the System Operations Center can be asked to release:** Lockmere Middle and Marden Falls WRF, each only after Standards Engineering signs its waiver disposition. Cravenwood is held because its telemetry is still pending (TCS-02 §5). I made no waiver disposition.