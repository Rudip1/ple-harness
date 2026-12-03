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
