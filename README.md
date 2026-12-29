# ple-harness

An agent harness for Physical-Engineering's Last Exam (PLE), the Kaggle competition
"Google - Agent Harness on Physical-Engineering's Last Exam".

Author: Pravin Oli (pravin.oli.08@gmail.com), independent entry.

- `serve.py`: entry point (WebSocket server on `$PORT`, the PLE serve protocol)
- `harness.py`: the agent: model loop, task-container tools, MCP, context compaction, deadline handling
- `taskbridge.py`: the PLE serve protocol (from the PLE kit)
- `submission.yaml`: model, build and start command
- `artifacts/`: outputs of all 29 dev tasks, exported by `eval/run.py`

Starts from the `custom-openai` sample of [google-research/ple](https://github.com/google-research/ple)
(Apache-2.0, see `docs/BASE_custom-openai.md`). Licence: Apache-2.0 (`LICENSE`); copyright and credits in `NOTICE`.

## Changes from the sample

- Robust endings: every failure path ends the task with `done` and a non-empty final message. Model outages longer
  than the retry schedule are waited out on timed tasks (up to 30 minutes in a row, never past the finishing margin);
  requests the endpoint keeps refusing, and errors inside the context-compaction call, end with a summary attempt
  instead of an error.

**Constraint register and independent check** (`CONSTRAINT_REGISTER: "1"`; off when unset). A task's score
counts the share of constraints met, but breaking any hard constraint caps it at 0.4; only a fully compliant design
earns the rest, by how close it comes to the optimum. So the agent records every hard constraint, deliverable and
objective with a `record_constraints` tool before it designs, meets the hard constraints first with a margin, then
optimises. The harness keeps the register through context compaction. When the agent answers with its summary, a
checker in a fresh conversation (the task, the register and the summary only; read-only tools) reviews the
deliverables and returns `VERDICT: PASS` or a list of problems, which the agent then fixes: at most two rounds,
and only while enough time is left for a fix.

**Deliverable contract** (`DELIVERABLE_CHECK: "1"`; off when unset). Graders read the deliverable files, so a missing
or unreadable file scores nothing however good the work behind it. The agent records each deliverable with its path
(`record_constraints`, kind `deliverable`). Without a model call, the harness runs a short standard-library Python
check in the task container: each file exists, is not empty and opens in its format (Office files are zip packages,
PDFs start with `%PDF`, JSON and CSV parse). If none is ready after a third of the time, the agent is reminded once
to write a first version. When the agent answers with its summary, a missing or broken deliverable gets a repair
turn (at most two) before the independent check. Without recorded paths, the check only asks that some file was
written.

**Reasoning overflow** (`THINKING_FALLBACK: "1"`; off when unset). At its highest effort a model can spend the whole
output limit on reasoning and return no visible output (seen on Claude Opus 5.5 at `max`: 32,000 tokens of reasoning,
no answer). The starter counted such turns as empty, and two in a row ended the task. Now such a turn steps
`reasoning_effort` one level down (`max`, `high`, `medium`, `low`; `xhigh` is skipped because not every endpoint
takes it) and tells the model to take one concrete step; after four in a row the empty-turn rule applies again.

**Secure G** (`SECURE_G: "1"`, with the constraint register; off when unset). G, the grader's factor that is 1 only
when every hard constraint holds, multiplies the whole optimisation share of a task's score, so the register
grows two kinds. Inputs: each load, dimension, rating or price the design rests on, with its value, unit, source and
document revision (project folders carry superseded revisions and documents that disagree). A baseline: for a design
or selection task, a deliberately simple, conservative design that meets every hard constraint with a clear margin,
written to the deliverables and copied before any optimisation: the floor to fall back to and the reference an
optimised design must beat. The harness checks that the copy exists and opens, as it checks deliverables (no model
call). The checker gets a turn budget and a fixed order: the deliverables (present, readable, consistent with each
other), the governing inputs against their sources, then, with half of its turns, the two or three governing margins
recomputed by a route of its own (closed form, bound, estimate, units) rather than by rerunning the engineer's
scripts, which would repeat their mistakes. A problem is CONFIRMED, and the verdict FAIL, only when shown against the
deliverable beyond the uncertainty of the checker's method; an input counts as wrong only with both sources cited.
Anything else is UNVERIFIED, and the agent changes the design for such a point only if it confirms it itself. The
checker's read-only rule is advisory: it has no tool that writes, but its bash is not sandboxed.

**Formulate then solve** (`FORMULATE_SOLVE: "1"`; off when unset). Once every hard constraint holds, the rest of an
item's score measures how close the design comes to the certified optimum, against a naive compliant design, so a
size chosen by judgement leaves points behind. For a task that asks for the best design or selection, the agent
formulates the problem in one script that it reruns from the inputs after every change: the inputs with units and
source, every option the documents allow, each hard constraint as a margin, and the objective exactly as the task
defines it. It searches all the options (enumeration by default, since not every task container has scipy;
`scipy.optimize` where present, followed by the buildable values on both sides of each result), validates the choice
(options counted, margins positive, a finer grid, better than the first compliant design; a margin that turns negative
under a ±2 % input change sends the model back to its clause, and where the clause leaves a choice of method it takes
the conservative reading or states its choice), and generates the deliverables from the results by code, reading them
back to compare the numbers. The register's reply repeats the rule once, when an objective is recorded, worded for
design and selection tasks only. The harness adds no engineering of its own: it sets the process, and the task
container's Python is the engine.

**G first** (`G_FIRST: "1"`, with the constraint register and the deliverable check; off when unset). A design that
breaks one hard constraint in one case loses most of that case's score, however well it is optimised, and a check that
comes only when the model has finished leaves little time to fix what it finds. So the independent checker also runs
once in mid-task, on the first complete deliverables: as soon as the recorded deliverables exist and open (a look at
the files without a model call, every three minutes at most) and a baseline is recorded or half the time has passed,
while time is left for fixing and for the final check. Its points reach the model while it works: fix each confirmed
problem before optimising further; a pass passes on what it could not verify. A checker verdict given without opening
any file is asked for again, once. The model and the checker check every hard constraint in every case the task
defines (each scenario, load case, circuit, zone, member), not only the governing one. The final check is unchanged.

**Effort** (`REASONING_EFFORT: "high"`, `EFFORT_RECOVER: "1"`; when unset, a model starts at its highest level and a
step down lasts). Every model starts at `high`: at its highest level (max for Claude, GLM, GPT-6 and DeepSeek-V4) a
model's reasoning often fills the output limit before it acts. After such an overflow the effort steps down (reasoning
overflow, above); three normal turns later it steps one level back up, never above the starting level, so that a few
hard steps do not leave all the later work at the lowest effort.

**Anytime versions** (`ANYTIME_VERSIONS: "1"`, with the deliverable check; off when unset). The graded files must
always be one complete design: a change cut off by the deadline, or one the checker confirms broken, must not replace
the last good one. The model saves its deliverables as numbered versions (`save_version`) whenever a better design is
complete and its own check passes, and can put one back (`restore_version`); a checker pass saves the deliverables
as a checked version, and a checker fail marks the version it reviewed. A version is a copy of every recorded
deliverable with a fingerprint of its files, kept in the task container outside the deliverables (only the newest,
the last good and the last checked copies are kept). Deliverable paths are normalised, a path inside another recorded
folder is covered by that folder's copy, and the root, the working directory and its parents are never versioned. A
restore unpacks the copy into a staging folder, moves the files in place aside, moves the version in and only then
deletes the old files, so a failed restore leaves the files as they were; a folder deliverable comes back exactly. At the finish gate, changes after the version the deliverables were last set to are to be saved or put back
(asked once); if they are still unsaved, or a check failed that version, the harness puts back the version the model
last chose (or the last good one) and asks for a summary of it, and when no time is left for that, a note at the head
of the final message says which version the files are. An answer given with much time left in a task with an
objective is asked once to keep improving. In tasks of an hour or more, a finish phase starts when the time left falls
to a fifth of the task (and at least a short wrap-up before the forced summary): the model is told to stop optimising
and finish; if it is still working when only the final check's need plus its longest turn so far is left, the harness
asks for the summary itself, and the final check may then start with as little as its minimum. When time is up, the version goes back before the closing summary.

**Long silent reasoning.** A model at its highest effort can reason for many minutes without sending a byte (about 19
for Claude Opus 5.5 on a design task). The starter's 15-minute client timeout re-sent such a request, throwing the
reasoning away; model calls now wait up to 29 minutes, just under the egress proxy's 30-minute cut of silent
connections.

**Later rules (v4 to v8).** Each has its own flag in `submission.yaml`, with a comment that says what it does. In short:
a hard gate runs the agent's own check script at every saved version (`HARD_GATE`); the register lists every requirement
with its source document and is compared with the delivered files (`HARD_FIRST`, `REGISTER_SOURCES`, `ONE_REGISTER`);
reported values follow the method the documents prescribe (`REPORT_BY_METHOD`); a findings sheet is checked against the
delivered text (`FINDINGS_SHEET`); and a complete first package is due early (`EARLY_PACKAGE`).
