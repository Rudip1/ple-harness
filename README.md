# ple-harness

An agent harness for Physical-Engineering's Last Exam (PLE), the Kaggle competition
"Google - Agent Harness on Physical-Engineering's Last Exam".

Author: Pravin Oli (pravin.oli.08@gmail.com), independent entry.

- `serve.py`: entry point (WebSocket server on `$PORT`, the PLE serve protocol)
- `harness.py`: the agent: model loop, task-container tools, MCP, context compaction, deadline handling
- `taskbridge.py`: the PLE serve protocol (from the PLE kit)
- `submission.yaml`: model, build and start command
- `artifacts/`: dev-set outputs exported by `eval/run.py` (added before submission)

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

**Long silent reasoning.** A model at its highest effort can reason for many minutes without sending a byte (about 19
for Claude Opus 5.5 on a design task). The starter's 15-minute client timeout re-sent such a request, throwing the
reasoning away; model calls now wait up to 29 minutes, just under the egress proxy's 30-minute cut of silent
connections.

