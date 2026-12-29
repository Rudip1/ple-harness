I fixed the reviewer's confirmed problem: the devices required by keyed notes were being netted against devices drawn elsewhere. R5 rises from 28 to 32 and R7 from 6 to 8, and the basket rises from 19,445.73 to **19,746.89 USD**, matching the reviewer's recomputation. This is saved as version 17. My own check script passes every line (360 pass, none failing or unchecked); no outside verifier was available.

**The keyed-note fix**
- Notes K2 and K3 end "NOT SHOWN" (K3's OCR line breaks after "NOT"), so the devices they require are drawn nowhere.
- The 4 R5 drawn in the entry vestibule and the 2 R7 drawn on E-232 and E-233 are therefore separate devices.
- R5 is 32: 4 drawn (DAMP) plus 28 for the 28 CRAH units on A-101 (DRY-STUD, since the note names no wall).
- R7 is 8: 2 drawn plus 6 for the 6 PDUs (access floor).
- The changed bill items are:

| Item | Required | Bought |
|---|---|---|
| GFCI receptacle | 40 | 50 |
| 4-inch square box | 177 | 200 |
| Plaster ring | 96 | 125 |
| Floor box | 8 | 9 |

**The reviewer's open points**
- **ADD-02 receptacles and the damp patch:** the two quadraplex (R2) receptacles sit at A-102 x 740 and x 842, outside the south-west damp patch (x 578 to 638.5). They stay masonry (DRY-MASONRY), so no change.
- **Grid bay labels:** these were transposed. The manual says bays are "lettered across and numbered up from the hall's south-west internal corner", so I corrected `locations.csv` and the basis. The two R2 are now in bay B1. The manual says bay labels are scored by nothing, and no count changed.
- **Damp box:** the catalogue has no box listed for damp or wet locations, so BOX-4SQ-15 is used. The basis states this, along with the missing while-in-use hood, which carries no line.
- **Earlier fix kept:** enlarged-plan devices still take the nearest wall drawn on their own sheet, so firestop pads stay at 18 required and 20 bought.

**Quantities**

| Type | Qty | Type | Qty | Type | Qty |
|---|---|---|---|---|---|
| J1 | 38 | R5 | 32 | F2 | 4 |
| P1 | 7 | R6 | 4 | F3 | 3 |
| R1 | 53 | R7 | 8 | F4 | 6 |
| R2 | 8 | D1 | 27 | F5 | 24 |
| R3 | 8 | F1 | 22 | | |
| R4 | 6 | | | | |

- **Unused legend symbols:** R8 and F6 have no instance, so they carry zero and have no row.
- **Unresolved symbols:** none; the items examined and excluded are listed in the basis.
- **Addendum ADD-02:** it governs, so 2 R1 are replaced by 2 R2.
- **Pricing and purchase:** each line is priced at its own band for the required quantity. The quantity bought is required plus 5 % spare, rounded up to whole cartons. The basket is the sum of the attribution rows.

Files are in `/filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/`:
- `submission.zip`, containing `takeoff.csv`, `locations.csv`, `bom.csv`, `register.csv` and `basis.md`
- `basis.md` (identical copy)