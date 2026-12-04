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
