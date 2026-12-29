**Corwyn PTO memo: Permission to Operate cannot issue on 08/04/2025, and work package #47 is confirmed live**

I read work package #47 live from OpenProject just now. Its last update time is unchanged (07:22:02.171Z), and its text matches `/tmp/ple-gate/wp47_snapshot.txt`, which the check script reads. That line passes with all 12 required items present. The check script itself still cannot reach OpenProject, so the engineer may want to open #47 once before signing. Version 3 is final, and all 19 check lines pass.

**Answer for Lena Kovalchuk:** hold Permission to Operate for Corwyn Office Complex PV (PXA-2023-0629) and enter the hold on the SOC PTO-Hold Log.

**Why:** the Company's RTU on the POI pole is powered from the Facility itself, and that supply is dead while the recloser is open.
- Equipment Schedule E-101 Rev C feeds the RTU from the PV switchboard SWBD-PV, through transformer TX-1, panel PP-1 circuit 1 and a 1.5 kVA UPS rated 5.5 h.
- SWBD-PV is energized only through the POI recloser.
- ISA §6.1 keeps the recloser open before Permission to Operate except for the witness test. It was opened at 15:35 on 07/08/2025.
- TCS-02 Rev 1 §5 requires live telemetry at the moment of issue and has no interim provision. ISA §6.2 and §7.2 also make live telemetry a condition.
- The only SOC confirmation on file, dated 07/08/2025, was taken while the recloser was closed for the witness test. It cannot stand for 08/04/2025.

**What has to be done, and by whom:**
1. **Corwyn Realty Partners** asks in writing for a change order (ISA §8.7, §12, §13), which DER Program Office — Contracts signs for the Company.
2. **Corwyn Realty Partners, through Brantley Electric Company,** re-feeds the RTU from a supply that stays live with the recloser open. The UPS must give at least 4 h at the real load (TCS-02 §3.1 and §3.4, ISA §5.2).
3. **Corwyn Realty Partners** gets a City of Wrenford permit and final inspection for the new circuit.
4. **SCADA/EMS Engineering (Marcus Deele)** issues the site-specific RTU installation drawing.
5. **Commissioning (S. Rennick)** updates checklist CX-CW-01.
6. **The SOC Shift Supervisor on shift** confirms live telemetry at the time of issue.

Separately, Finance (Sam Petrakis) should confirm the construction work-order invoice, which the payment ledger does not show. Payment is not a condition of Permission to Operate.

**Can it be done before 08/04/2025?** In the Office's judgement, only if Corwyn and the Company start at once; no schedule is on the record. The hold stands until it is done.

**UPS ride-through:** if the UPS is the Corvane OL-1500R used at the comparable Prairie Corridor site, it gives 4 h only up to about 47.5 W, or about 31.0 W at end of battery life. The Prairie Corridor loads give 3.88 h at 50 W and 2.28 h at 110 W, both short of the 4 h TCS-02 §3.4 requires.

**OpenProject:** work package #47 is in "DER Program Backlog Review" (project id 3), due 2025-08-01.

Files are in /filesystem:
- Corwyn_PTO_Memo.docx