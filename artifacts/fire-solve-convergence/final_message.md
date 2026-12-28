I've written the signed technical note to `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx`, dated 10/10/2025, on letterhead with the reviewer and stamp block and the stamp boundary language. It is saved as version 8, and my check script passes on every requirement it covers (48 checks).

**Disposition:** Steady attempt 3 is non-conforming, and a fourth steady attempt should not be started. This problem has no steady solution, because the plume puffs periodically by nature. A transient fireFoam run of the large-eddy type is authorized in its place.

**Residual plateau**

| | Frequency | Period |
|---|---|---|
| Predicted for a 3.0 m fire | 0.87 Hz | 1.15 s |
| Observed in attempt 3 (residual band and probe signal, iterations 400 to 800) | 0.87 Hz | 1.15 s |

- The difference is 0.41 %, so the plateau is the plume's own puffing showing through a steady solver.
- The attempt-3 log is internally inconsistent: the operator's note also gives the oscillation as about 1150 outer iterations, but the run ended at 800.

**Setup against our standards:** seven items do not conform.
1. The steady solver loop is not allowed for fire work; it must be transient fireFoam.
2. The kEpsilon turbulence model must be replaced by large-eddy simulation with Dynamic Smagorinsky or WALE.
3. The time-control block must be replaced as set out below.
4. Radiation uses 32 rays with no wavelength banding; it should be 4 directions and 2 bands split at 2.5 µm.
5. The case is a single region; it should be multi-region conjugate heat transfer.
6. The case was copied from an archived parent case from another client, and its validated status does not carry over.
7. The mesh around the wall ties is too coarse.
   - Wall leaves are at level 6 (62.5 mm) and ties at level 7 (31.25 mm), a ratio of 2.0 against the required 4.
   - The mesh must be rebuilt with the tie interface at level 8 (15.625 mm) or finer.

**Authorized time-control block** (maxDeltaT taken from our reference controlDict)

| Entry | Authorized | Mulshi delivered |
|---|---|---|
| startFrom | latestTime | startTime |
| endTime | 31.10 s (8.00 s initial transient + 20 periods) | 2000 |
| deltaT | 0.001 s | 0.01 |
| writeControl | adjustableRunTime | timeStep |
| writeInterval | 0.0460 s | 100 |
| writePrecision | 8 | 6 |
| adjustTimeStep | yes | no |
| maxCo | 0.9 | absent |
| maxDeltaT | 0.01 s | absent |

- **writeInterval:** 0.0460 s is the largest four-decimal value that gives at least 25 samples per period on both period readings, 1.1547 s from the formula and 1.15 s as printed in the standard.
- **The memo's 0.87 Hz figure:** the scoping memo cites 0.87 Hz, and read literally (1/0.87 Hz = 1.1494 s) 0.0460 s gives 24.99 samples per period. The note states that this reading does not govern, because 0.87 Hz is a rounding of the standard's 0.8660 Hz. That decision is recorded in Gordon Selby's name as signatory. If he wants the memo reading to govern, the interval drops to 0.0459 s.

**Mesh**
- Attempt 3 ran on the revC production mesh of 11,214,862 cells.
- Our three-grid study supports the fine-grid resolution (plume resolution index 7.52, resolved-energy fraction 0.84).
- It does not cover the production mesh itself, the resolved-energy fraction on that mesh, wall y+, the tie refinement, or the revD geometry. Building on revD would need a change order, so the run stays on revC.

**What carries forward:**
- The revC geometry and meshing set-up, once the mesh is rebuilt.
- The combustion model choice and the fuel reaction set.
- The probe set.
- The wind inlet: 8.0 m/s at 6.1 m, roughness length 0.03 m, wind from 240°. Its flow-direction vector must be re-entered, because it conflicts with probe 3.

**Cost (solver wall clock only)**
- One authorized case takes 4 h 28 min and the full six-case matrix 26 h 49 min. This uses the fine-grid run of 40.00 s in 5 h 45 min, about 0.1159 s of simulated time per minute.
- The projection basis is not fully met for this run:
  - Conditions 1 and 2 fail, because the production mesh differs from the fine grid and must also be rebuilt.
  - Condition 4 is not demonstrated.
  - Conditions 3 and 5 are met.
- The time step and Courant margin make it worse. The fine grid already ran at a maximum Courant number of 0.90 against the 0.9 limit, a margin of 0.00 %. Its average time step was 0.0022 s, so the finer production mesh can only run with an equal or smaller step. The figure is therefore a lower bound, not a quote.
- Attempt 3 used 6 h 41 min on 64 cores (424.3 CPU-hours). That is 149 % of one authorized case, or 2 h 13 min more.
- Of attempt 3, only the confirmation of the puffing period is usable downstream; none of its fields carry forward.

Earlier in this session I ran a long string of pointless test commands, saved a probe as version 7 (which failed the check), and briefly wiped the constraint register down to one entry. I put the register back in full and rebuilt the note before saving version 8.