I settled all three unverified grounding conductor points; the fixes add 15.54 USD and the package is now **160,802.46 USD** (material 107,997.15 + labour 52,805.30). It is saved as version 11, and my hard check passes on all 778 lines with none failing or unchecked.

**1. B-07 grounding conductor (was #8 on a 1-cmil margin).** Each grounding conductor must now meet the circular-mil increase on both the Cascadia engineering-data areas and the price-list areas, so rounding in the published areas cannot decide compliance. On the price-list areas B-07 needs 16,510.0 cmil and #8 is listed at 16,509, so B-07 goes to #6 copper in the same 1¼ in conduit. That is the only design change in this round, and the cost optimisation was rerun with the rule built in.

**2. B-08 #4 grounding conductor at KEF-1, which accepts #6 at most.** EDS-26 Rev 4 §3.3 covers this case: a conductor increased for voltage drop that cannot be terminated may be reduced under UFC 3-520-01 3-6.3.2. The reduced length must not exceed 10 ft or 10 % of the circuit length, whichever is less, and must be shown on the wire schedule.
- The #4 is reduced to #6 over the final 5 ft at the KEF-1 terminal. The limit for this 207 ft circuit is 10 ft.
- The reduction is stated in B-08's `governing_constraint` column (CSV and E-621) and in the design basis.
- Two new register rows record it: R023 (EDS-26 3.3, 10 ft) and R024 (UFC 3-520-01 3-6.3.2).
- KEF-1's grounding lug size should still be confirmed at the equipment submittal.

**3. F-04/F-12 and F-08/F-13.** All four pass on both area sets, so they are unchanged.
- F-04/F-12 need at most 83,692.6 cmil; #1 is 83,693 in the engineering data and 83,692 in the price list.
- F-08/F-13 need at most 41,740.9 cmil; #4 is 41,741 in both.

**New checks.** Every circuit now has a hard-check line for the circular-mil increase on the price-list areas. Every circuit also has a line confirming that its grounding conductor fits the equipment terminal, or, where it does not, that a reduction is stated and stays under 97 % of its length limit. The families map, findings and design basis are updated to match.

The rest of the design is unchanged from version 10:
- **Duct banks:**
  - SE-1 is 6 sets of copper 500 kcmil in D1, D2, D3, D5, D9 and D10, with a 300 kcmil grounding conductor and a mutual-heating rise of 26.731 K.
  - F-10 is 2 sets of copper 350 kcmil in D4 and D8.
  - F-05 is 3 sets of aluminium 600 kcmil in E1, E2 and E3.
  - Reserved ducts D11, D12 and E4 are left empty.
- **Voltage drop:** counted from the T-1 secondary lugs with no restart. The feeder chain spends 2.726 %, the worst total at a load is 4.928 % (B-17) against 5 %, and the fire pump drops 1.34 % running and 2.71 % at locked rotor.
- **Codes of record:** NFPA 70 2023 and IBC 2024, adopted by UFC 1-200-01, with the most restrictive requirement governing (EDS-26 Rev 4 §1.1).
- **Soil:** 0.60 K·m/W backfill was used; the native 0.95 K·m/W was rejected.

One gap remains: the harness's own constraint list still shows the old total of 160,729.52 USD and does not include the two new register rows. The delivered files all carry the new total and rows.

Files are in `/filesystem/electrical__lv_cable_sizing__blind/output/`:
- submission.zip
  - wire_schedule.csv
  - E-621_wire_schedule.dxf
  - calc_book.xlsx
  - design_basis.md
  - constraint_register.xlsx