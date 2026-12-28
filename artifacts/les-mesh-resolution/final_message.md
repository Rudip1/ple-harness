I've corrected the note for the three points; the computed checks cover what the record allows, and two points still need Renata Ellsworth to confirm from the study files. The note is still at `/filesystem/CFDME-2025-041_resolution_note_revA.docx`, saved as version 13 with all 46 check lines passing.

**What changed for each point**
1. **Twenty-cycle sampling claim (wording):** the note no longer says the study record supports the Pope average.
   - It now attributes the twenty-cycle sampling to report rev B §5.3 and the study's coarse-grid block.
   - It says plainly that the fine-grid block carrying the 0.84 gives only "t = 40 s" and does not state the averaging window.
   - So the claim that the Pope average spans the ten cycles of QA Verification Standard rev 3 §5.2 rests on report §5.3, not on the study.
   - The check computes what the files do show:
     - Report §5.3 says no fewer than twenty cycles, against the ten required.
     - The fine-grid run spans 32 s after the transient (8 s to 40 s). That is 27.7 puffing periods, which is enough room for ten cycles but does not prove the averaging used them.
2. **The "to be confirmed post-solve" line in the mesh log:** the note now gives both readings. One is that no Pope value exists yet for the production mesh; the other is that the study's 0.84 had not been confirmed when the mesh was built. Renata's action now includes confirming that the 0.84 is a time average over the window, as Appendix C's "over the sampled interval" suggests, and not a single value at t = 40 s. This depends on Decision 3.
3. **Probe inside the 0.125 m zone (assumption):** unchanged. The cylinder bounds (2454 m³ zone, radius 3.61 m to 16.6 m, or 16.1 m read horizontally) put the probe at 2.82 m inside the zone only if the zone starts at the source top. No document gives the zone's dimensions, and the note says so.

**What still cannot be settled from the files:** the averaging window in seconds, whether the 0.84 is a time average, and where the zone starts. All three are routed to Renata and to Marguerite's Decision 3.

**The answer is unchanged:** item 4 cannot close on rev B as written.
- **Index:** D* is 3.74 m and the fire-zone cell is 0.125 m, so the plume resolution index is 29.9, outside our band of 5 to 10. Rev B's 7.5 uses the 0.5 m background cell instead.
- **Acceptance basis:** it rests only on the Pope fraction of 0.84 against 0.80. No waiver is needed, but Marguerite has three decisions to make:
  - whether the index uses the fire-zone cell;
  - whether the end use counts as life-safety;
  - whether the probe and window evidence is enough.
- **Ambient values:** the D* inputs are sea-level air at 20 °C. At the site (about 750 m, 35 to 42 °C) D* is 3.88 m and the index 31.0, further from the band.
- **Closing it without a new run:**
  - Gordon Selby rewrites the rev B Verification section body.
  - Renata supplies the window, confirms the time-averaging and names the sub-grid model.
  - Marguerite records the three decisions.
- **If she requires both criteria:** that needs a new run with a fire-zone cell of 0.374 to 0.748 m.