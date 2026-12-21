# Copyright 2026 Google LLC
# Modifications Copyright 2026 Pravin Oli <pravin.oli.08@gmail.com>
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tool-calling harness for any OpenAI-compatible model endpoint.

Connects to `MODEL_BASE_URL` using `MODEL_API_KEY` and `MODEL_NAME`. The model
works in the task container through four built-in tools (`bash`, `read_file`,
`write_file`, `edit_file`) plus the task's own MCP tools, and finishes when it
provides a complete answer without calling a tool. That answer becomes the final
message. Calls go to the Chat Completions API, or to the Responses API for
OpenAI's GPT-6 models (`RESPONSES_MODELS`).

Optional environment variables: `MAX_OUTPUT_TOKENS` (default `32000`),
`COMPACT_AT_TOKENS` (default `150000`), and `REASONING_EFFORT` (default `max`
for Claude, GLM, GPT-6 and DeepSeek-V4, `high` for other models).
"""

from __future__ import annotations

import asyncio
import json
import os
import posixpath
import re
import shlex
import sys
import time
import types
from typing import Any

import openai
import taskbridge

MODEL = os.environ.get("MODEL_NAME", "")
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
# OpenAI's GPT-6 models only support function tools combined with
# reasoning_effort on the Responses API. Other models also switch to
# /v1/responses if /v1/chat/completions returns a 400 directing them there.
RESPONSES_MODELS = ("gpt-6",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
# Claude reuses a cached prompt prefix only where a request marks one
# (marked()); other models cache on their own.
CACHE_MARK = "claude" in MODEL.lower()
COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "150000"))
TOOL_RESULT_CHARS = 30_000
# MCP tools are offered as functions up to this many characters of JSON in all
DIRECT_MCP_CHARS = 40_000
# functions one request may offer (OpenAI's limit), the built-in four included
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = 12
FINISH_MARGIN_SEC = 180
RETRY_WAITS = (5, 15, 30, 60, 120)
# A timed task waits out an outage longer than RETRY_WAITS at its last
# interval, for at most this many seconds in a row.
MAX_OUTAGE_SEC = 1800
# Constraint register and independent check (CONSTRAINT_REGISTER=1): the model
# records the task's hard constraints, deliverables and objective with
# record_constraints; before it finishes, a checker in a fresh conversation
# (task, register and summary only, read-only tools) reviews the deliverables,
# and the model fixes what it finds, for at most MAX_CHECK_ROUNDS rounds.
CONSTRAINT_REGISTER = os.environ.get("CONSTRAINT_REGISTER", "") == "1"
MAX_CHECK_ROUNDS = 2
CHECK_STEPS = 16  # model calls one check may make
# A check starts only with this share of the task's time left, and at least
# CHECK_MIN_SEC; it stops FIX_RESERVE_SEC before the summary margin, leaving
# time to fix what it found.
CHECK_SHARE = 0.15
CHECK_MIN_SEC = 480
FIX_RESERVE_SEC = 240
CHECK_RESULT_CHARS = 12_000
VERDICT_RE = re.compile(r"VERDICT:\s*(PASS|FAIL)", re.IGNORECASE)
# Secure G (SECURE_G=1, with CONSTRAINT_REGISTER=1). G is the grader's factor
# that is 1 only when every hard constraint holds; it multiplies the whole
# optimisation share of a task's score. The register also takes the inputs the
# design rests on (value, unit, source, revision: projects carry superseded
# revisions and conflicting documents) and a baseline: a deliberately simple,
# conservative design that meets every hard constraint, saved early, the floor
# to fall back to and the reference an optimised design must beat. The checker
# checks the governing inputs against their sources and recomputes the
# governing margins by a route of its own (closed form, bound, estimate, units)
# instead of rerunning the engineer's scripts, which would repeat their
# mistakes; a problem is CONFIRMED (and the verdict FAIL) only when shown
# against the deliverable, otherwise UNVERIFIED.
SECURE_G = os.environ.get("SECURE_G", "") == "1"
# Formulate then solve (FORMULATE_SOLVE=1). With every hard constraint met, the
# rest of an item's score (O') measures how close the design comes to the
# certified optimum, against a naive compliant design: a design chosen by
# judgement leaves points behind. For a best-design or selection task the model
# formulates the problem in one script (inputs, every option, constraints as
# margins, the task's objective), searches all options (enumeration by default:
# not every task container has scipy), validates the choice and generates the
# deliverables from the results. The harness adds no engineering of its own.
FORMULATE_SOLVE = os.environ.get("FORMULATE_SOLVE", "") == "1"
# G first (G_FIRST=1, with CONSTRAINT_REGISTER=1 and DELIVERABLE_CHECK=1). A
# design that breaks one hard constraint in one case loses most of that case's
# score, however well it is optimised, and a check that comes only when the
# model has finished leaves little time to fix what it finds. So the checker
# also runs once in mid-task, on the first complete deliverables (once a
# baseline is recorded, or half the time has passed), and the model fixes what
# it confirms before optimising further; a verdict given without opening any
# file is asked for again, once; and the model and the checker check every hard
# constraint in every case the task defines, not only the governing one.
G_FIRST = os.environ.get("G_FIRST", "") == "1"
EARLY_CHECK_SHARE = 0.5  # without a baseline, the mid-task check waits for this share of the time
EARLY_CHECK_POLL_SEC = 180  # how often, at most, a model-free look at the deliverables decides it
EARLY_CHECK_FIX_SEC = 900  # time it leaves for fixing, beyond what the final check needs
# Anytime versions (ANYTIME_VERSIONS=1, with DELIVERABLE_CHECK=1). The graded
# files must always be one complete design: a change cut off by the deadline,
# or one the checker confirms broken, must not replace the last good one. The
# model saves its deliverables as numbered versions (save_version) whenever a
# better design is complete and checked; a checker PASS saves one too. Before
# the summary is accepted, and when time is up, deliverables that are not the
# last good version (saved, and failed by no check) are put back to it. A model
# that answers with much time left is asked once to keep improving. In the last
# part of the time (FINALIZE_SHARE, and at least what the final check needs
# plus WRAP_UP_SEC) it is told to stop optimising and finish; a little before
# the final check would no longer fit, the harness asks for the summary itself.
ANYTIME_VERSIONS = os.environ.get("ANYTIME_VERSIONS", "") == "1"
VERSIONS_DIR = "/tmp/ple-versions"  # in the task container, outside the deliverables
MAX_VERSION_BYTES = 200 * 2**20  # deliverables larger than this are not copied
FINALIZE_SHARE = 0.2
WRAP_UP_SEC = 900  # to save or put back and to summarise, before the final check (at most 5 % of the task)
FINISH_PHASE_MIN_TASK_SEC = 3600  # shorter tasks keep their versions but get no finish phase
FORCE_MARGIN_SEC = 120  # the summary is asked for this long before the final check no longer fits
IMPROVE_MIN_SEC = 1800  # an early answer gets "keep improving" with this much time before the finish phase
# the label of each point the checker lists (the first on a line), counted for
# the log
POINT_RE = re.compile(r"^.*?\b(CONFIRMED|UNVERIFIED)\b", re.M)
# Hard gate (HARD_GATE=1, with CONSTRAINT_REGISTER=1 and DELIVERABLE_CHECK=1;
# experiment e010). A hard constraint that the model and the checker both
# believe met is no evidence that it is. So the harness (1) sweeps the task's
# files once for sentences that may state requirements (no model call) and
# gives them to the model to record or leave out; (2) has the model write a
# check script that recomputes every recorded hard constraint in every case from
# the deliverables themselves and prints a PASS or FAIL line for each, which the
# harness runs itself at every saved version and before the model may finish;
# (3) counts a version as good only when that script passes it in full (with
# ANYTIME_VERSIONS; if none ever does, the one with the fewest problems); (4)
# sends the summary back while a hard constraint fails, is unchecked or has no
# line and more than GATE_STOP_SHARE of the time is left; (5) takes a checker's
# PASS that rests on unverified points, or that it was made to give, as no
# proof: the points go back to the model to settle by computation.
HARD_GATE = os.environ.get("HARD_GATE", "") == "1"
GATE_DIR = "/tmp/ple-gate"  # in the task container, outside the deliverables
GATE_STOP_SHARE = 0.15
MAX_GATE_ROUNDS = 8  # summaries the gate sends back, at most
MAX_UNVERIFIED_ROUNDS = 2  # checker passes sent back for their unverified points
GATE_RUN_SEC = 300  # the check script's time limit
SWEEP_SEC = 180  # at most, and at most SWEEP_SHARE of the task's time
SWEEP_SHARE = 0.05
GATE_MIN_RUN_SEC = 10  # with less time for the check script, it is not run
SWEEP_SHOW_CHARS = 8000  # of the sweep, in the conversation; all of it in its file
GATE_PROBLEMS = 40  # problem lines sent back, at most
HARD_LINE_RE = re.compile(r"^[ \t]*HARD[ \t]*\|(.+)\|[ \t]*(PASS|FAIL)(?:ED)?\b.*$", re.I | re.M)
UNCHECKED_LINE_RE = re.compile(r"^[ \t]*UNCHECKED[ \t]*\|.*$", re.I | re.M)
# e011 hard first (HARD_FIRST=1, inside HARD_GATE): the task's own grading text
# sets the target (how many hard families it checks); the model maps every
# family to its HARD lines and register rows in FAMILIES_FILE; the harness lints
# the model's requirement register (LINT_SCRIPT, no model call: clauses found in
# the documents cited, no superseded revision);
# and the objective waits until all of it passes. All of it read from the task and its files, nothing else.
HARD_FIRST = os.environ.get("HARD_FIRST", "") == "1"
# Pravin's design decision (2026-12-06), its own flag so that it can be measured
# apart: every source of a requirement registered, the standards library
# included, per-row limits counted literally
REGISTER_SOURCES = os.environ.get("REGISTER_SOURCES", "") == "1"
SOURCES_RULE = """ register every document a requirement or an input value comes \
from, each in its own row next to the rule that requires it: the rule's clause, and the model file, survey or scan \
report, drawing note, schedule or catalogue the value was taken from. The standards library the task provides is part \
of the document set: register the clauses of it that govern. Obey any per-row limits the task states, counted \
literally over the whole row, every cell and the prose included."""
FAMILIES_FILE = GATE_DIR + "/families.txt"
LINT_OK_FILE = GATE_DIR + "/lint_ok.txt"
# e013 (v5): general rules on agreeing with a reviewer's re-analysis, a complete
# and truthful requirements register, valid deliverables, and the objective
# from the delivered files. Each has its own flag, all inside HARD_FIRST, so
# that each can be measured apart. What the harness checks it reads from the
# model's own files and the task's files, with no model call.
# V1: every conflict between sources and every open convention listed, with
# the readings, the evidence and the choice, in CONVENTIONS_FILE
CONVENTIONS = os.environ.get("CONVENTIONS", "") == "1"
# V2: reported quantities are the computed ones; `agreement:` lines compare
# each reported value with its computation (no margin, AGREE_PCT at most)
REPORT_COMPUTED = os.environ.get("REPORT_COMPUTED", "") == "1"
# V3: physics checks (equilibrium, directions, symmetry, totals) in the
# independent check; a failing one points back to the conventions
PHYSICS_CHECKS = os.environ.get("PHYSICS_CHECKS", "") == "1"
# V4: a generous register: every governing document, every clause applied,
# every input's source; the documents no row cites are named to the model
GENEROUS_REGISTER = os.environ.get("GENEROUS_REGISTER", "") == "1"
# V5: row hygiene in the register lint: one clause per row, words only in the
# requirement, in the value only numbers the cited document prints
ROW_HYGIENE = os.environ.get("ROW_HYGIENE", "") == "1"
# V6: every mapped family names its limit's rows and its inputs' source rows
CHECK_ROW_MAP = os.environ.get("CHECK_ROW_MAP", "") == "1"
# V7: deliverable tables against the task's own templates (sheets, columns, no
# total row the template does not have)
DELIVERABLE_LINT = os.environ.get("DELIVERABLE_LINT", "") == "1"
# V8: every explicit ask of the instruction listed and checked off in ASKS_FILE
EXPLICIT_ASKS = os.environ.get("EXPLICIT_ASKS", "") == "1"
# V9: the objective computed from the delivered files and reconciled with the
# cost schedule (an OBJECTIVE line of the check script)
OBJECTIVE_FROM_FILES = os.environ.get("OBJECTIVE_FROM_FILES", "") == "1"
# v6 (e014): register values as the source prints them (its number, its unit,
# never an empty cell where the source prints one), every table a choice was
# made from and every model property set an input was read from in its own row
REGISTER_VALUES = os.environ.get("REGISTER_VALUES", "") == "1"
# v7 (e015): a findings sheet: the determination and every finding as one
# sentence, each checked by the harness against the text of the delivered
# file it names (its numbers and key words)
FINDINGS_SHEET = os.environ.get("FINDINGS_SHEET", "") == "1"
# v7 (e016): the checker aimed at what it can settle exactly (register values
# against their sources, conventions against the data, findings against the
# deliverables, the delivered numbers re-derived), not hand approximations of
# a numerical model
CHECKER_RETARGET = os.environ.get("CHECKER_RETARGET", "") == "1"
# v8 (design-v8.md): six general rules, each its own flag, inside HARD_FIRST
# like v5-v7, so that each can be measured apart.
# Rule 1: one register: the recorded register and the delivered register file
# are one list, built document by document before the design; the harness
# compares the recorded entries with the delivered register's rows
ONE_REGISTER = os.environ.get("ONE_REGISTER", "") == "1"
REGISTER_COVER_SHARE = 0.8  # recorded entries, at least this share of the delivered rows
REGISTER_COVER_MIN_ROWS = 10  # below it the comparison says nothing
# Rule 2: reported values by the documents' prescribed method, re-derived from
# the deliverables alone, the governing case included
REPORT_BY_METHOD = os.environ.get("REPORT_BY_METHOD", "") == "1"
# Rule 3: a member and input inventory: each member with its source and the
# documents' definition test, each count reconciled across its sources
MEMBER_INVENTORY = os.environ.get("MEMBER_INVENTORY", "") == "1"
INVENTORY_FILE = GATE_DIR + "/inventory.txt"
# Rule 4: where the documents require the optimum, optimality is a hard
# requirement: no voluntary margin; the gate's margin does not apply to the
# constraints that bind it (their lines say `optimum`), the documents'
# tolerance does (Pravin, 2026-12-21: option A)
OPTIMUM_REQUIRED = os.environ.get("OPTIMUM_REQUIRED", "") == "1"
OPTIMUM_RE = re.compile(r"\boptimum\b", re.I)
# Rule 5: one review round when the first summary comes with much of the time
# left: each ask answered explicitly, values quoted, absences and every
# allowed route stated, the register and the reported values reread
ANSWER_REVIEW = os.environ.get("ANSWER_REVIEW", "") == "1"
REVIEW_SHARE = 0.4  # the round is due while more than this share of the time is left
# Rule 6: a complete deliverable set early: the early reminder comes after
# EARLY_PACKAGE_SEC of the task's time at the latest
EARLY_PACKAGE = os.environ.get("EARLY_PACKAGE", "") == "1"
EARLY_PACKAGE_SEC = 3600
FINDINGS_FILE = GATE_DIR + "/findings.txt"
FINDING_WORDS_SHARE = 0.6  # a finding's key words found in its file, at least
CONVENTIONS_FILE = GATE_DIR + "/conventions.txt"
ASKS_FILE = GATE_DIR + "/asks.txt"
# the sweep copies the task's own tables to GATE_DIR/templates before the model writes (V7)
AGREE_PCT = 0.5  # a reported value and its computation, at 3 significant figures
OBJECTIVE_PCT = 0.5  # the objective from the files against the cost schedule
UNCITED_SHOWN = 25  # task documents no register row cites, named at most
AGREEMENT_RE = re.compile(r"^\s*(?:agreement|reported)\s*:", re.I)  # a HARD line's name
AGREEMENT_NA_RE = re.compile(r"^[ \t]*AGREEMENT[ \t]*\|[ \t]*n/?a[ \t]*\|[ \t]*\S", re.I | re.M)
PHYSICS_RE = re.compile(r"^\s*physics\s*:", re.I)  # a HARD line's name
OBJECTIVE_LINE_RE = re.compile(r"^[ \t]*OBJECTIVE[ \t]*\|[^\n]*$", re.I | re.M)
SCHEDULE_RE = re.compile(r"\bschedule\s*=\s*([-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?)", re.I)
V5_ORDER_RULE = """
- Do the reading work first, so that it is done even if time runs short: the conflicts and conventions, the \
requirements register and the family map. Then the design and its checks, then the deliverables; the objective last."""
CONVENTIONS_RULE = """
- Conventions and conflicts, before the analysis: list every place where two sources disagree or a convention is \
left open (sign, orientation, direction, origin of stations, datum, units, which revision governs, which load case). \
Find them also by checking the data tables against the geometry and each load against its cause. Where sources imply \
different conventions, follow the data the analysis consumes for the reported values, state the conflict and your \
choice in the report's basis section, and size the hard capacity checks for the worse reading where that costs \
little. Keep the list in {conventions}, one line each:
  CONFLICT | <what> | readings: <a>; <b> | evidence: <for each> | choice: <which, and why>
or, after looking, `CONFLICT | none | <what you compared>`. The harness reads it at every save_version."""
REPORT_COMPUTED_RULE = """
- Report what you compute: each reported quantity (force, shear, pressure, reaction, flow, voltage drop, ...) is the \
value your analysis computes by the method the documents state, per item, per zone, per scenario: not an envelope, \
not rounded up, at least 3 significant figures. Safety goes into the design choice (capacity at least demand plus \
the margin), never into the reported demands. In {script}, give each reported quantity an agreement line, the value \
read from the deliverable against the value computed from the design:
  HARD | agreement: <quantity> | <case> | value=<reported> | limit=<computed> | PASS
PASS within {pct} %; where nothing is reported, print `AGREEMENT | n/a | <why>`."""
PHYSICS_RULE = """
- Physics checks, inside the independent check, each its own line `HARD | physics: <what> | <case> | ...`: equilibrium \
in each direction (applied load against the sum of reactions, case by case), the direction of each load against its \
cause, symmetric cases giving symmetric results, totals against their parts. A failing physics line means a model \
error or a convention conflict: go back to the conventions before you change the design."""
GENEROUS_REGISTER_RULE = """
- The requirements register, when the task asks for one, is complete before it is short: register every governing \
document, and in each every clause, table, note or property set your work applied: the rule's clause, each method \
clause, and the source of every input value (model property set, drawing note, survey, report, letter, catalogue \
table, standards-library clause), each in its own row. Never drop a genuine row (a clause or an input source you \
applied), and stay under any row cap the task sets. A finding on a row \
is to be fixed, not deleted."""
ROW_HYGIENE_RULE = """
- Register rows: one clause per row; the document as the governing revision's identifier prints it; the requirement \
in words only (no digits), with the clause's own key words; the value only the numbers the cited clause prints, as \
plain decimals (no thousands separators, no currency symbols), with the units in the units cell. An input value from \
another document gets its own row citing that document. The harness checks each value number against the cited \
document's text."""
CHECK_ROW_MAP_RULE = """
- In the family map, each family also names the register rows of its inputs' sources: append \
`| inputs: <document> :: <clause>; ...` to its FAMILY line (or `| inputs: none (<why>)`), beside `register:` for its \
limit's rows. The harness reports every family whose limit or inputs have no row."""
DELIVERABLE_LINT_RULE = """
- Deliverables: copy every code, name and identifier verbatim from its catalogue or template; itemised schedules \
hold item rows only (a total row only where the template has one); quantities reconcile with the drawings and the \
model; geometry respects openings and exclusions; files, names, sheets and columns exactly as the template gives \
them. The harness compares your tables with the task's own templates."""
EXPLICIT_ASKS_RULE = """
- Every explicit ask of the instruction (each file and its exact name, addressee, date, signature block, heading, \
each action in an app or tool), listed and checked off in {asks}, one line each:
  ASK | <ask, in the instruction's words> | DONE | <where it is done>
(OPEN while it is not). In a memo, review or reply, one explicit sentence per finding: what it is, the value, the \
source, the consequence. The harness reads the list at every save_version."""
OBJECTIVE_RULE = """
- The objective, once every hard family passes: compute it from the delivered files as a reviewer would (the task's \
cost clause, every priced item) and reconcile it with your cost schedule; optimise with the verified model by a \
systematic search over the discrete choices, keeping the hard-check margin small. In {script}, print
  OBJECTIVE | <name> | value=<from the delivered files> | schedule=<the schedule's total>
(within {pct} % of each other)."""
REGISTER_VALUES_RULE = """
- Register values: the value cell holds the number exactly as the cited source prints it, in the source's own unit \
(a model that stores millimetres gives millimetres, a coefficient stays a coefficient), never a converted or rounded \
number and never an empty cell where the cited clause, table or property set prints the value you used. Register \
every catalogue, schedule or table a product, section, rating or rate was chosen from, in its own row citing the \
table itself (not only its notes), and every model property set an input was read from, in its own row with the \
value read. A lint finding on a value is fixed by writing the source's own number and unit, never by emptying the \
cell."""
FINDINGS_RULE = """
- Findings sheet, for every written deliverable (a memo, letter or report) (it is read like a reviewer's checklist): \
in {findings}, the bottom line first, then one line per finding:
  DETERMINATION | <the answer to the question asked, in one sentence: yes, no or not yet, on what condition, and the \
controlling reason> | in: <delivered file>
  FINDING | <one self-contained sentence, as it reads in the deliverable> | in: <delivered file>
Cover every fact the answer rests on (the value with its unit as the source prints it, and the source: document and \
place); every place where two documents disagree (both values, both sources); anything the record lacks that matters \
(say plainly that no document provides it); each required action with who does it and by when; the consequence of each \
finding for the question. Write each sentence into the body text of the named file, explicitly, not only in comments, \
notes or another file. The harness checks each line's numbers and key words against that file's text at every \
save_version. With no written deliverable: `FINDING | none | <why>`."""
ONE_REGISTER_RULE = """
- One register: the list you record with record_constraints and the delivered register file are the same rows. Build \
it before the design, document by document: open each governing document in turn and register every clause, table, \
limit and note that binds the work (whether your design meets it easily or not: a requirement met but not \
registered counts as not engineered), then the source of every input. Before you finish, go through the documents \
once more for requirements no row holds. The harness compares your recorded entries with the delivered register's \
rows."""
REPORT_BY_METHOD_RULE = """
- Reported values by the prescribed method: for each reported quantity, find the clause that prescribes how it is \
computed and follow it step by step; a reviewer recomputes it that way from your delivered inputs and compares. No \
envelope of cases, no rounding up, no added margin in a reported value, and no simplification the clause does not \
allow. The governing case you name is the one that governs by that method. Your agreement lines compare the \
delivered value with a re-derivation that reads only the deliverables and follows the clause, not with your design \
model's own output."""
MEMBER_INVENTORY_RULE = """
- Members and counted inputs, before the analysis: in {inventory}, one line per element your analysis counts:
  MEMBER | <id> | in | source: <document and revision> | test: <the definition it meets, document and clause>
with `out` instead of `in` for an element that fails the documents' definition, or a later record removes, or that \
contributes nothing to the analysis, and the reason. Then one line per count:
  COUNT | <what> | <source>: <n>; <source>: <n> | used: <n> | choice: <which source governs, and why>
The latest revision and as-built or field records govern over earlier design documents unless a document says \
otherwise. The harness reads the list at every save_version."""
OPTIMUM_RULE = """
- Required optimum: if a governing document requires the best design (it minimises or maximises an objective, or \
says the design shall be optimised), optimality is a hard requirement checked against the best \
design a reviewer can find: take no voluntary margin; move each variable to its allowable limit where the objective \
improves; search the whole space and report the best found with a bound. On the lines of {script} for the \
constraints that bind that optimum, write `optimum`: the harness then applies the documents' own tolerance, not its \
margin. Everywhere else the margin stays."""
EARLY_PACKAGE_RULE = """
- A complete first package early: within about the first hour, every deliverable at its exact path in its format \
(a simple, conservative design is enough), saved with save_version; improve it afterwards. A run cut short is \
graded on what is saved."""
ANSWER_REVIEW_REQUEST = """[Before you finish, there are {minutes} minutes left: use them for one review pass, then \
save and answer with your updated summary.
1. Reread the instruction: list every question and ask in it, and for each, the one sentence of the deliverable that \
answers it explicitly. Where the answer is only implied, write it out.
2. In written deliverables: quote each decisive value with its unit and source; state plainly what no document \
provides; for each remedy or path, give every route the governing documents allow, who must act, and what must \
hold first; establish each status from a document or \
say it is assumed.
3. Reread the governing documents for requirements your register does not hold; add them, and check the design \
against each.
4. Re-derive the reported values by the method each clause prescribes, from the deliverables alone; fix any that \
differ, and the governing case.]"""
V5_CHECK_NOTE = {
    "conventions": "Check the engineer's conventions and conflicts ({file}) against the data and the geometry: a "
                   "convention that disagrees with the data the analysis consumes changes every reported value.",
    "reported": "Reported quantities must be the computed values (not envelopes, not rounded up): compare a few with "
                "your own computation.",
    "physics": "Check equilibrium in each direction, the direction of each load against its cause, and symmetry.",
    "method": "Pick a few reported values and recompute each from the delivered inputs by the method its clause "
              "prescribes, step by step: a value that differs (an envelope, a rounding up, a margin, a shortcut), or "
              "a governing case that does not govern by that method, is a problem.",
    "inventory": "Check the engineer's member list ({file}) against the latest revision and any as-built or field "
                 "record: a member listed that the documents' definition excludes, or one a later record adds that "
                 "is missing, changes every result.",
    "findings": "Read the engineer's findings sheet ({file}): the bottom line answers the question asked, each finding "
                "is stated in the named deliverable and agrees with the source it cites; a finding the deliverable "
                "states without support in the sources, or a decisive fact of the sources the deliverable leaves out, "
                "is a problem.",
}
CHECK_STEP3 = """3. Governing margins: take the two or three hard constraints closest to their limits (or that the optimisation \
pushed against) and recompute each by a route of your own, different from the engineer's: a closed-form hand \
calculation, a conservative bound, an independent estimate or a units check, as a short python3 snippet. Do not \
rerun the engineer's scripts: they would repeat the same mistakes. Check the other hard constraints more briefly, \
including any the task sets that the register misses."""
CHECK_STEP3_RETARGET = """3. What you can settle exactly, in this order: (a) register values: for about ten rows, the \
governing ones first, open the cited document at the cited clause, table or property set and compare the number and \
its unit with the row (the number as the source prints it, not a result computed from it); (b) conventions against the \
data: the direction of each load or flow against its physical cause, applied totals against the sum of their parts, \
symmetric input giving symmetric output; (c) delivered numbers re-derived from the delivered inputs with a short \
python3 snippet of your own (sums, unit conversions, a closed-form check where one exists). Do not rerun the \
engineer's scripts. A hand approximation of a numerical model that cannot reach the task's tolerance settles nothing: \
do not spend turns on it."""
LINT_SEC = 150
LINT_PROBLEMS = 30  # lint findings sent back, at most
FIRST_MAX_PCT, FIRST_MIN_PCT = 97, 103  # as under HARD_GATE: no margin taken from a grader
GATE_MAX_PCT, GATE_MIN_PCT = 97, 103  # under HARD_GATE alone
FAMILY_LINE_RE = re.compile(r"^[ \t]*FAMILY[ \t]*\|[^\n]*$", re.I | re.M)
INDEPENDENT_RE = re.compile(r"^\s*(?:balance|example|independent)\b", re.I)  # a HARD line's name
INDEPENDENT_NA_RE = re.compile(r"^[ \t]*INDEPENDENT[ \t]*\|[ \t]*n/?a[ \t]*\|[ \t]*\S", re.I | re.M)
VALUE_RE = re.compile(r"\bvalue\s*=\s*([-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?)", re.I)
LIMIT_RE = re.compile(r"\blimit\s*=\s*([-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?)", re.I)
EXACT_RE = re.compile(r"\b(?:exact|tolerance|equal|equals)\b", re.I)
_UNITS = ("one two three four five six seven eight nine ten eleven twelve thirteen"
          " fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
COUNT_WORDS = {w: i + 1 for i, w in enumerate(_UNITS)}
for _i, _t in enumerate(_TENS):
  COUNT_WORDS[_t] = 20 + 10 * _i
  for _j, _u in enumerate(_UNITS[:9]):
    COUNT_WORDS[f"{_t}-{_u}"] = COUNT_WORDS[f"{_t} {_u}"] = 20 + 10 * _i + _j + 1
_COUNT = r"(\d{1,3}|" + "|".join(
    re.escape(w) for w in sorted(COUNT_WORDS, key=len, reverse=True)) + r")"
HARD_COUNT_RE = re.compile(
    r"\b" + _COUNT + r"\s+(?:hard|mandatory)\s+(?:[a-z-]+\s+)?"
    r"(?:families|constraints|requirements|checks|criteria|gates)\b", re.I)
FAMILY_COUNT_RE = re.compile(r"\b" + _COUNT + r"\s+(?:[a-z-]+\s+)?families\b", re.I)
GRADING_HEAD_RE = re.compile(
    r"^(#{1,6})[ \t]+[^\n]*?(grad|scor|assess|evaluat|acceptance)", re.I | re.M)


def count_value(word: str) -> int:
  word = " ".join(word.lower().split())
  return int(word) if word.isdigit() else COUNT_WORDS.get(word, 0)


def grading_targets(text: str) -> dict[str, Any]:
  """What the task's own grading text says about hard families (no model).

  Returns:
    `hard` (the number of hard families or constraints it states, or None),
    `families` (all families, or None), `section` (its grading text,
    clipped) and `matches` (the phrases the count came from).
  """
  text = text or ""
  hard = [count_value(m.group(1)) for m in HARD_COUNT_RE.finditer(text)]
  families = [count_value(m.group(1)) for m in FAMILY_COUNT_RE.finditer(text)]
  matches = [m.group(0) for m in HARD_COUNT_RE.finditer(text)][:10]
  hard = [n for n in hard if 0 < n < 500]
  section = ""
  head = GRADING_HEAD_RE.search(text)
  if head:
    level = len(head.group(1))
    end = len(text)
    for m in re.finditer(r"^(#{1,6})[ \t]+", text[head.end():], re.M):
      if len(m.group(1)) <= level:
        end = head.end() + m.start()
        break
    section = text[head.start():end].strip()
  elif hard:
    at = HARD_COUNT_RE.search(text).start()
    section = text[max(0, at - 1200):at + 1200].strip()
  return {
      "hard": max(hard) if hard else None,
      "families": max([n for n in families if 0 < n < 500], default=None),
      "section": section[:3000],
      "matches": matches,
  }


# Deliverable contract (DELIVERABLE_CHECK=1): the model records each deliverable
# with its path (record_constraints, kind "deliverable"). Without a model call,
# the harness checks that each one exists, is not empty and opens in its
# format; it reminds the model once if none is ready after EARLY_SHARE of the
# time, and before the final answer asks for a repair, for at most
# MAX_REPAIR_ROUNDS rounds, each with REPAIR_MIN_SEC left before the summary.
DELIVERABLE_CHECK = os.environ.get("DELIVERABLE_CHECK", "") == "1"
MAX_REPAIR_ROUNDS = 2
EARLY_SHARE = 0.35
REPAIR_MIN_SEC = 120
# Runs in the task container with its python3 (standard library only). Input:
# JSON {paths, root, since}. Output: one JSON line, each path's problem ("" if
# none) and how many files under root changed since the task started.
DELIVERABLE_SCRIPT = r"""
import csv, json, os, sys, zipfile
OFFICE = (".docx", ".xlsx", ".xlsm", ".pptx")
def problem(path):
    if not os.path.exists(path):
        return "missing"
    if os.path.isdir(path):
        return "" if any(f for _, _, f in os.walk(path)) else "an empty folder"
    if os.path.getsize(path) == 0:
        return "empty"
    ext = os.path.splitext(path)[1].lower()
    with open(path, "rb") as f:
        head = f.read(8)
    try:
        if ext in OFFICE:
            if not zipfile.is_zipfile(path):
                return "not a valid %s file (not a zip package)" % ext[1:]
            with zipfile.ZipFile(path) as z:
                if "[Content_Types].xml" not in z.namelist():
                    return "not a valid %s file (no [Content_Types].xml)" % ext[1:]
        elif ext == ".pdf" and not head.startswith(b"%PDF-"):
            return "not a PDF (no %PDF header)"
        elif ext == ".zip" and not zipfile.is_zipfile(path):
            return "not a zip archive"
        elif ext == ".json":
            with open(path, encoding="utf-8") as f:
                json.load(f)
        elif ext == ".csv":
            with open(path, newline="", encoding="utf-8") as f:
                if not next(csv.reader(f), None):
                    return "a CSV file with no rows"
        elif ext == ".png" and not head.startswith(b"\x89PNG"):
            return "not a PNG image"
        elif ext in (".jpg", ".jpeg") and not head.startswith(b"\xff\xd8"):
            return "not a JPEG image"
    except Exception as exc:
        return "does not open as %s: %s: %s" % (ext[1:] or "a file", type(exc).__name__, str(exc)[:120])
    return ""
args = json.loads(sys.argv[1])
changed = 0
for top, dirs, files in os.walk(args["root"]):
    dirs[:] = [d for d in dirs if not d.startswith(".")]
    for name in files:
        try:
            changed += os.path.getmtime(os.path.join(top, name)) > args["since"]
        except OSError:
            pass
print(json.dumps({"checked": [{"path": p, "problem": problem(p)} for p in args["paths"]], "changed": changed}))
"""
# Runs in the task container with its python3 (standard library only), for the
# saved versions (e009). Input: JSON {mode: save | restore | fingerprint, paths,
# archive, max_bytes}. Output: one JSON line with the deliverables' fingerprint
# (names and contents), and an error when a copy was refused. It refuses the
# root, relative, repeated or nested paths. A restore unpacks into a staging
# folder, moves the files in place aside, moves the version in, and deletes
# the old files only then: on any error the files in place come back.
# e010: runs in the task container with its python3 (standard library only).
# Input: JSON {root, out, show, budget_sec}. Writes every sentence under root
# that may state a requirement to `out` ("file:line: text"); prints one JSON
# line: files read, files it could not read, sentences found, the head to show.
SWEEP_SCRIPT = r"""
import html, json, os, re, shutil, subprocess, sys, time, zipfile
a = json.loads(sys.argv[1])
started = time.time()
KEY = re.compile(
    r"\b(shall|must|required|requirements?|not exceed|exceed|maximum|minimum|max\.|min\.|at least|at most|"
    r"no more than|no less than|not less than|not more than|limits?|limited|allowable|permissible|permitted|"
    r"criteria|criterion|acceptance|accept|tolerance|comply|compliance|governs?|design basis|capacity|rating)\b"
    r"|[≤≥]|<=|>=", re.I)
TEXT = (".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".tex", ".rst", ".html", ".htm",
        ".xml", ".ini", ".cfg", ".log", ".py", ".m")
OFFICE = (".docx", ".xlsx", ".xlsm", ".pptx")
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", "tests", "test", "solution", "solutions",
        "verifier", "verifiers", "grader", "graders", "grading", "reference", "references", "expected", "oracle"}
def xml_text(data):
  data = re.sub(r"<w:tab/>|</c>", " | ", data)
  data = re.sub(r"</w:p>|</a:p>|<w:br/>|</si>|</row>", "\n", data)
  return html.unescape(re.sub(r"<[^>]+>", "", data))
def office(path):
  with zipfile.ZipFile(path) as z:
    names = z.namelist()
    if path.endswith(".docx"):
      parts = [n for n in names if re.match(r"word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$", n)]
    elif path.endswith(".pptx"):
      parts = sorted(n for n in names if re.match(r"ppt/(slides/slide|notesSlides/notesSlide)\d+\.xml$", n))
    else:
      parts = [n for n in names if n == "xl/sharedStrings.xml" or re.match(r"xl/(comments\d*|worksheets/sheet\d+)\.xml$", n)]
    return "\n".join(xml_text(z.read(n).decode("utf-8", "replace")) for n in parts)
def remaining():
  return a["budget_sec"] - (time.time() - started)
def pdf(path):
  tool = shutil.which("pdftotext")
  if not tool:
    return None
  wait = max(1, min(60, remaining()))
  return subprocess.run([tool, "-layout", path, "-"], capture_output=True, timeout=wait).stdout.decode("utf-8", "replace")
if a.get("corpus"):  # the task's own files, before the model writes any (e011's lint reads only these)
  listed = []
  for folder, dirs, names in os.walk(a["root"]):
    dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP and not d.startswith("."))
    listed += [os.path.join(folder, n) for n in sorted(names)]
    if len(listed) > 200000:
      break
  os.makedirs(os.path.dirname(a["corpus"]), exist_ok=True)
  with open(a["corpus"], "w", encoding="utf-8") as f:
    json.dump(listed, f)
  if a.get("templates"):  # e013 V7: the task's own tables, as given, for the deliverable lint
    copied, total = 0, 0
    for path in listed:
      if copied >= 300 or total > 150 * 2**20 or remaining() <= 0:
        break
      if not path.lower().endswith((".xlsx", ".xlsm", ".csv", ".tsv")):
        continue
      try:
        if os.path.getsize(path) > 5 * 2**20:
          continue
        dest = os.path.join(a["templates"], os.path.relpath(path, a["root"]))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(path, dest)
        copied += 1
        total += os.path.getsize(dest)
      except OSError:
        continue
seen, hits, read, unread, spent = set(), [], 0, [], False
for folder, dirs, names in os.walk(a["root"]):
  dirs[:] = [] if spent else sorted(d for d in dirs if d.lower() not in SKIP and not d.startswith("."))
  for name in sorted(names):
    if spent or remaining() <= 0:
      if not spent:
        unread.append("(the sweep's time budget was spent: the rest of the files)")
      spent, dirs[:] = True, []
      break
    path = os.path.join(folder, name)
    low = name.lower()
    try:
      size = os.path.getsize(path)
      if low.endswith(TEXT) and size <= 5 * 2**20:
        text = open(path, encoding="utf-8", errors="replace").read()
      elif low.endswith(OFFICE) and size <= 50 * 2**20:
        text = office(path)
      elif low.endswith(".pdf") and size <= 50 * 2**20:
        text = pdf(path)
        if text is None:
          unread.append(os.path.relpath(path, a["root"]) + " (no pdftotext)")
          continue
      else:
        continue
    except Exception as exc:
      unread.append(f"{os.path.relpath(path, a['root'])} ({type(exc).__name__})")
      continue
    read += 1
    rel = os.path.relpath(path, a["root"])
    for n, line in enumerate(text.splitlines(), 1):
      for part in re.split(r"(?<=[.;])\s+(?=[A-Z(])", line):
        part = " ".join(part.split())
        if not 12 <= len(part) <= 400 or not KEY.search(part):
          continue
        key = part.lower()
        if key in seen:
          continue
        seen.add(key)
        hits.append(f"{rel}:{n}: {part}")
os.makedirs(os.path.dirname(a["out"]), exist_ok=True)
with open(a["out"], "w", encoding="utf-8") as f:
  f.write("\n".join(hits) + "\n")
head, size = [], 0
for h in hits:
  if size + len(h) + 1 > a["show"]:
    break
  head.append(h)
  size += len(h) + 1
print(json.dumps({"read": read, "unread": unread[:20], "found": len(hits), "shown": len(head), "head": "\n".join(head)}))
"""

# e011: lints the model's requirement register against the task's own files
# (stdlib, in the task container; runs no model)
LINT_SCRIPT = r"""
import csv, hashlib, html, io, json, os, re, subprocess, sys, time, zipfile
a = json.loads(sys.argv[1])
T0 = time.time()
ROOT = a["root"]
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", "tests", "test", "solution", "solutions",
        "verifier", "verifiers", "grader", "graders", "grading", "reference", "references", "expected", "oracle"}
TEXT = (".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".toml", ".tex", ".rst", ".html", ".htm", ".xml",
        ".ifc", ".log", ".ini", ".cfg", ".dxf")
OFFICE = (".docx", ".xlsx", ".xlsm", ".pptx")
CACHE = a.get("cache") or "/tmp/ple-gate/lint_cache"
def left():
  return a["budget_sec"] - (time.time() - T0)
def norm(s):
  return re.sub(r"[^a-z0-9]+", "", str(s).lower())
def words(s):
  return set(re.findall(r"[a-z0-9]+", str(s).lower()))
def attrs(tag):
  return dict(re.findall(r'([\w:]+)="([^"]*)"', tag))
def xml_text(x):
  x = re.sub(r"<(?:w:p|a:p|text:p|row)\b[^>]*>", "\n", x)
  return html.unescape(re.sub(r"<[^>]+>", " ", x))
def office_text(data):
  out = []
  with zipfile.ZipFile(io.BytesIO(data)) as z:
    for n in z.namelist():
      if n.endswith(".xml") and (n.startswith(("word/", "ppt/slides/", "xl/worksheets/")) or n == "xl/sharedStrings.xml"):
        out.append(xml_text(z.read(n).decode("utf-8", "replace")))
  return "\n".join(out)
def pdf_text(path):
  try:
    r = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, timeout=max(5, min(60, left())))
    if r.returncode == 0 and r.stdout.strip():
      return r.stdout.decode("utf-8", "replace")
  except Exception:
    pass
  if left() < 20:  # the libraries below have no time limit of their own
    return None
  for mod in ("fitz", "pymupdf"):
    try:
      m = __import__(mod)
      with m.open(path) as d:
        return "\n".join(p.get_text() for p in d)
    except Exception:
      pass
  try:
    import pdfplumber
    with pdfplumber.open(path) as d:
      return "\n".join((p.extract_text() or "") for p in d.pages)
  except Exception:
    return None
def file_text(path):
  try:
    st = os.stat(path)
    key = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()
    cached = os.path.join(CACHE, key)
    if os.path.exists(cached):
      with open(cached, encoding="utf-8", errors="replace") as f:
        return f.read()
    if left() < 10:
      return None
    low = path.lower()
    text = None
    if low.endswith(".pdf"):
      text = pdf_text(path)
    elif low.endswith(OFFICE):
      with open(path, "rb") as f:
        text = office_text(f.read())
    elif low.endswith(TEXT) or "." not in os.path.basename(low):
      with open(path, "rb") as f:
        text = f.read(20_000_000).decode("utf-8", "replace")
    if text is not None:
      os.makedirs(CACHE, exist_ok=True)
      with open(cached + ".part", "w", encoding="utf-8") as f:
        f.write(text)
      os.replace(cached + ".part", cached)
    return text
  except Exception:
    return None
def col_index(ref):
  n = 0
  for ch in re.match(r"[A-Z]*", ref).group(0):
    n = n * 26 + ord(ch) - 64
  return max(n - 1, 0)
def xlsx_tables(data):
  z = zipfile.ZipFile(io.BytesIO(data))
  names = set(z.namelist())
  shared = []
  if "xl/sharedStrings.xml" in names:
    x = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
    for si in re.findall(r"<si\b[^>]*>(.*?)</si>", x, re.S):
      shared.append(html.unescape("".join(re.findall(r"<t\b[^>]*>(.*?)</t>", si, re.S))))
  rels = {}
  if "xl/_rels/workbook.xml.rels" in names:
    for tag in re.findall(r"<Relationship\b[^>]*>", z.read("xl/_rels/workbook.xml.rels").decode("utf-8", "replace")):
      d = attrs(tag)
      rels[d.get("Id")] = d.get("Target", "")
  for tag in re.findall(r"<sheet\b[^>]*>", z.read("xl/workbook.xml").decode("utf-8", "replace")):
    d = attrs(tag)
    target = rels.get(d.get("r:id"), "").lstrip("/")
    target = target if target.startswith("xl/") else "xl/" + target
    if target not in names:
      continue
    x = z.read(target).decode("utf-8", "replace")
    rows = []
    for row in re.findall(r"<row\b[^>]*>(.*?)</row>", x, re.S):
      cells = {}
      for m in re.finditer(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
        c = attrs(m.group(1))
        body = m.group(2) or ""
        v = re.search(r"<v>(.*?)</v>", body, re.S)
        if c.get("t") == "s" and v:
          val = shared[int(v.group(1))]
        elif c.get("t") == "inlineStr":
          val = html.unescape("".join(re.findall(r"<t\b[^>]*>(.*?)</t>", body, re.S)))
        else:
          val = html.unescape(v.group(1)) if v else ""
        cells[col_index(c["r"]) if c.get("r") else len(cells)] = val
      if cells:
        rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    yield html.unescape(d.get("name", "")), rows
def tables(name, data):
  low = name.lower()
  try:
    if low.endswith((".xlsx", ".xlsm")):
      yield from ((f"{name} [{sheet}]", rows) for sheet, rows in xlsx_tables(data))
    elif low.endswith((".csv", ".tsv")):
      text = data.decode("utf-8-sig", "replace")
      yield name, list(csv.reader(io.StringIO(text), delimiter="\t" if low.endswith(".tsv") else ","))
  except Exception:
    return
def deliverable_tables():
  for p in a["paths"]:
    p = p if os.path.isabs(p) else os.path.join(ROOT, p)
    found = []
    if os.path.isdir(p):
      for d, dirs, fs in os.walk(p):
        found += [os.path.join(d, f) for f in fs]
    elif os.path.isfile(p):
      found = [p]
    for f in found:
      low = f.lower()
      try:
        if low.endswith(".zip"):
          with zipfile.ZipFile(f) as z:
            for n in z.namelist():
              if n.lower().endswith((".xlsx", ".xlsm", ".csv", ".tsv")):
                yield from tables(f"{os.path.basename(f)}/{n}", z.read(n))
        elif low.endswith((".xlsx", ".xlsm", ".csv", ".tsv")):
          with open(f, "rb") as h:
            yield from tables(os.path.basename(f), h.read())
      except Exception:
        continue
def register_rows():
  out = []
  for name, rows in deliverable_tables():
    for i, row in enumerate(rows[:5]):
      heads = [norm(c) for c in row]
      doc = next((j for j, h in enumerate(heads) if h.startswith("document") or h in ("doc", "source", "sourcedocument")), None)
      clause = next((j for j, h in enumerate(heads) if "clause" in h or h in ("section", "reference")), None)
      if doc is None or clause is None:
        continue
      taken = {doc, clause}
      def role(test):
        j = next((j for j, h in enumerate(heads) if j not in taken and h and test(h)), None)
        if j is not None:
          taken.add(j)
        return j
      unit = role(lambda h: h.startswith("unit") or h in ("uom", "units"))
      val = role(lambda h: "value" in h or h in ("limit", "limits", "number", "numbers", "statedvalue"))
      req = role(lambda h: h.startswith(("requirement", "description", "text", "criterion", "criteria")))
      for k, r in enumerate(rows[i + 1:], start=i + 2):
        if any(str(c).strip() for c in r):
          r = list(r) + [""] * (len(row) - len(r))
          cell = lambda j: str(r[j]).strip() if j is not None and j < len(r) else None
          out.append({"where": f"{name} row {k}", "cells": [str(c) for c in r], "doc": str(r[doc]).strip(),
                      "clause": str(r[clause]).strip(), "req": cell(req), "val": cell(val), "unit": cell(unit)})
      break
  return out
skip_files = set()
for p in a["paths"]:
  p = os.path.realpath(p if os.path.isabs(p) else os.path.join(ROOT, p))
  skip_files.add(p)
REV = re.compile(r"^(.*?)(?:[\s_.-]*rev(?:ision)?[\s_.-]*([0-9]+|[a-z])|[\s_-]r([0-9]+|[a-z]))$", re.I)
def rev_of(m):
  return (m.group(2) or m.group(3)).lower()
def task_files():
  try:  # the list the sweep took before the model wrote anything
    with open(a.get("corpus") or "", encoding="utf-8") as f:
      return [p for p in json.load(f) if os.path.isfile(p)]
  except (OSError, ValueError, TypeError):
    pass
  out = []
  for d, dirs, fs in os.walk(ROOT):
    dirs[:] = [x for x in dirs if x.lower() not in SKIP and not x.startswith(".")]
    out += [os.path.join(d, f) for f in fs]
    if left() < a["budget_sec"] / 2 or len(out) > 200000:
      break
  return out
def doc_words(stem):
  w = words(stem)
  w |= {re.sub(r"^(?:rev|r)(?=[0-9a-z]$)", "rev", x) for x in w}
  return w
corpus = []
for path in task_files():
  full = os.path.realpath(path)
  if full in skip_files or any(full.startswith(s + os.sep) for s in skip_files):
    continue
  stem = os.path.splitext(os.path.basename(full))[0]
  ident = re.match(r"[A-Za-z0-9]+(?:[-.][A-Za-z0-9]+)*", stem)
  corpus.append({"path": full, "stem": stem, "n": norm(stem), "w": words(stem),
                 "id": norm(ident.group(0)) if ident and re.search(r"\d", ident.group(0)) else "",
                 "rev": (rev_of(REV.match(stem)) if REV.match(stem) else "")})
later = {}
groups = {}
for c in corpus:
  m = REV.match(c["stem"])
  if m and norm(m.group(1)):
    groups.setdefault(norm(m.group(1)), []).append((rev_of(m), c))
for base, items in groups.items():
  digits = all(r.isdigit() for r, _ in items)
  letters = all(r.isalpha() for r, _ in items)
  if len(items) < 2 or not (digits or letters):
    continue
  key = (lambda r: int(r)) if digits else (lambda r: r)
  top = max(items, key=lambda t: key(t[0]))
  for r, c in items:
    if key(r) < key(top[0]):
      later[c["path"]] = os.path.basename(top[1]["path"])
def match_doc(cell):
  n, w = norm(cell), words(cell)
  if len(n) < 3:
    return []
  rev = re.search(r"\b(?:rev(?:ision)?|r)[\s_.-]*([0-9]+|[a-z])\s*$", str(cell), re.I)
  rev = rev.group(1).lower() if rev else ""
  best, found = 0.0, []
  for c in corpus:
    if c["n"] and len(c["n"]) >= 4 and (c["n"] in n or n in c["n"]):
      score = 1.0 + min(len(c["n"]), len(n)) / max(len(c["n"]), len(n))
    elif c["id"] and len(c["id"]) >= 3 and n.startswith(c["id"]) and (not rev or not c["rev"] or rev == c["rev"]):
      score = 0.9 + (0.05 if rev and rev == c["rev"] else 0)  # a document number, and its revision when cited
    elif c["w"] and w:
      score = len(c["w"] & w) / len(c["w"] | w)
    else:
      score = 0.0
    if score > best + 1e-9:
      best, found = score, [c]
    elif abs(score - best) < 1e-9 and score > 0:
      found.append(c)
  return found if best >= 0.5 else []
CLAUSE_PREFIX = re.compile(r"^(?:clause|cl\.?|section|sec\.?|§+|para(?:graph)?\.?|art(?:icle)?\.?)\s*", re.I)
def clause_in(part, text):
  part = CLAUSE_PREFIX.sub("", part.strip()).strip(" .")
  if not part:
    return True
  if re.fullmatch(r"\d+(?:\.\d+)*[a-z]?", part, re.I):
    return re.search(r"(?<![\d.])" + re.escape(part) + r"(?![\d])", text) is not None
  flat = " ".join(text.lower().split())
  return " ".join(part.lower().split()) in flat
V5 = a.get("v5") or {}
THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,])")
NUM = re.compile(r"(?<![\w.])[-+\u2212]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?", re.I)
def numbers(text):
  text = THOUSANDS.sub(lambda m: m.group(0).replace(",", ""), str(text))
  out = []
  for x in NUM.findall(text):
    try:
      out.append(abs(float(x.replace("\u2212", "-"))))
    except ValueError:
      pass
  return out
def numkey(v):
  return f"{v:.10g}"
numsets = {}
def printed(v, paths):
  for p in paths:
    if p not in numsets:
      numsets[p] = {numkey(x) for x in numbers(file_text(p) or "")}
    if any(numkey(x) in numsets[p] for x in (v, v * 100, v / 100)):  # a percent written as a fraction, or back
      return True
  return False
def hygiene(r, docs):
  found = []
  parts = [x for x in re.split(r"[;,&]|\band\b", r["clause"]) if x.strip()]
  if len(parts) > 1:
    found.append(f"one clause per row: split '{r['clause'][:80]}' into {len(parts)} rows")
  if r.get("req") and re.search(r"\d", r["req"]):
    found.append(f"requirement '{r['req'][:80]}' has digits: words only, with the clause's own key words (numbers go "
                 "in the value cell, identifiers in the document or clause cell)")
  val = r.get("val")
  if val:
    sep = THOUSANDS.findall(val)
    if sep:
      found.append(f"value '{val[:60]}': write {sep[0]} as {sep[0].replace(',', '')} (no thousands separators)")
    if re.search(r"[$\u20ac\u00a3\u00a5]", val):
      found.append(f"value '{val[:60]}' has a currency symbol: plain numbers only, the currency in the units cell")
    rest = NUM.sub(" ", THOUSANDS.sub(" ", val)).strip().lower()
    if r.get("unit") is not None and re.search(r"[a-z]", rest) and rest not in ("n/a", "na", "none", "-"):
      found.append(f"value '{val[:60]}' holds words or units: only numbers in the value cell, the units in the units cell")
    paths = [c["path"] for c in docs]
    if paths and all(file_text(p) is not None for p in paths):
      missing = [x for x in numbers(val) if not printed(x, paths)]
      if missing and V5.get("values"):
        found.append(f"value number(s) {', '.join(numkey(x) for x in missing[:5])} not printed in "
                     f"'{os.path.basename(paths[0])}': write the value exactly as this document prints it, in its own "
                     "unit (do not convert or round it), or cite the document that prints it; never empty the cell")
      elif missing:
        found.append(f"value number(s) {', '.join(numkey(x) for x in missing[:5])} not printed in "
                     f"'{os.path.basename(paths[0])}': remove them from this row and keep the row (an input from another "
                     "document gets its own row citing that document)")
  elif V5.get("values") and r.get("clause"):
    nums = clause_numbers(r["clause"], [c["path"] for c in docs])
    if nums:
      found.append(f"value cell empty, but clause '{r['clause'][:40]}' prints {', '.join(nums[:3])}: write the value "
                   "you used, as printed, with its unit")
  return found
def clause_numbers(clause, paths):
  # numbers printed on the line where the clause appears, other than the clause's own number and record ids
  part = CLAUSE_PREFIX.sub("", clause.strip()).strip(" .")
  if not part:
    return []
  numeric = re.fullmatch(r"\d+(?:\.\d+)*[a-z]?", part, re.I)
  pat = re.compile((r"(?<![\d.])" + re.escape(part) + r"(?![\d])") if numeric else re.escape(part), re.I)
  out = []
  for p in paths:
    for line in (file_text(p) or "").splitlines():
      if not pat.search(line):
        continue
      rest = re.sub(r"#\d+", " ", pat.sub(" ", line, count=1))
      for x in NUM.findall(THOUSANDS.sub(lambda m: m.group(0).replace(",", ""), rest)):
        if x not in out:
          out.append(x)
      if out:
        return out
  return out
cited = set()
ok_docs, ok_clauses, ok_target = set(), set(), ""
try:
  with open(a["ok"], encoding="utf-8", errors="replace") as f:
    for line in f:
      parts = [x.strip() for x in line.split("::")]
      if len(parts) == 2 and norm(parts[0]) == "target":
        ok_target = parts[1]
      elif len(parts) == 2 and parts[0]:
        ok_docs.add(norm(parts[0]))
      elif len(parts) >= 3 and parts[0]:
        ok_clauses.add((norm(parts[0]), norm(parts[1])))
except OSError:
  pass
rows = register_rows()
problems, accepted, unread = [], [], []
wrong = wrong_core = 0  # wrong_core: rows with a finding other than e013's hygiene
heads = {}
for r in rows:
  if left() < 5:
    unread.append("time ran out before " + r["where"])
    break
  joined = " | ".join(r["cells"])
  bad = []
  core = 0
  docs = match_doc(r["doc"]) if r["doc"] else []
  dn = norm(r["doc"])
  if not r["doc"]:
    bad.append("no document")
  elif not docs:
    (accepted if dn in ok_docs else bad).append(f"document '{r['doc']}' not found among the task's files")
  else:
    stale = [c for c in docs if c["path"] in later]
    if len(stale) == len(docs):
      (accepted if dn in ok_docs else bad).append(
          f"'{r['doc']}' looks superseded: a later revision exists ({later[stale[0]['path']]})")
    texts = [t for t in (file_text(c["path"]) for c in docs) if t is not None]
    for t in texts:
      if t not in heads:
        heads[t] = re.search(
            r"(?:\bthis\s+(?:document|revision|edition|issue|report|drawing|specification|study)\s+(?:is|has\s+been)\s+"
            r"|^\W*)(superseded|withdrawn)\b", t[:600], re.I | re.M)
    if texts and any(heads[t] for t in texts) and not stale:
      (accepted if dn in ok_docs else bad).append(f"'{r['doc']}' says '{next(heads[t] for t in texts if heads[t]).group(1)}' on its first page")
    if not texts:
      unread.append(f"{r['where']}: '{r['doc']}' could not be read")
    else:
      for part in [x for x in re.split(r"[;,]", r["clause"]) if x.strip()]:
        if not any(clause_in(part, t) for t in texts):
          (accepted if (dn, norm(part)) in ok_clauses else bad).append(
              f"clause '{part.strip()}' not found in '{os.path.basename(docs[0]['path'])}'")
    cited.update(c["path"] for c in docs)
    core = len(bad)
    if V5.get("hygiene"):
      for x in hygiene(r, docs):
        (accepted if (dn, norm(r["clause"])) in ok_clauses else bad).append(x)
  if bad:
    wrong += 1
    wrong_core += bool(core or not docs)
    problems.append(f"{r['where']}: " + "; ".join(bad))
families = []
try:
  with open(a["families"], encoding="utf-8", errors="replace") as f:
    fam_text = f.read()
except OSError:
  fam_text = None
if fam_text is not None:
  for line in fam_text.splitlines():
    if not re.match(r"^\s*FAMILY\s*\|", line, re.I):
      continue
    parts = [x.strip() for x in line.split("|")[1:]]
    name = parts[0] if parts else ""
    lines_part = next((x for x in parts[1:] if x.lower().startswith("lines")), "")
    reg_part = next((x for x in parts[1:] if x.lower().startswith("register")), "")
    names = [x.strip() for x in lines_part.split(":", 1)[-1].split(";") if x.strip()] if lines_part else []
    refs = [x.strip() for x in reg_part.split(":", 1)[-1].split(";") if x.strip()] if reg_part else []
    inp_part = next((x for x in parts[1:] if x.lower().startswith("inputs")), None)
    inputs = [x.strip() for x in inp_part.split(":", 1)[-1].split(";") if x.strip()] if inp_part else []
    gaps = []  # e013 V6: a family with no row for its limit, or none for its inputs' sources
    if V5.get("rowmap") and rows:
      if not refs:
        gaps.append("no register row named for its limit (register: <document> :: <clause>)")
      if inp_part is None:
        gaps.append("its inputs' sources are not named (inputs: <document> :: <clause>; ..., or inputs: none (<why>))")
      elif len(inputs) == 1 and re.match(r"none\b", inputs[0], re.I):
        if not re.search(r"\(\s*\S", inputs[0]):
          gaps.append("inputs: none needs its reason, inputs: none (<why>)")
        inputs = []
      refs = refs + inputs
    missing = []
    for ref in refs:
      d, _, cl = ref.partition("::")
      dn, cn = norm(d), norm(cl)
      hit = any((dn and (dn in norm(r["doc"]) or norm(r["doc"]) in dn) and norm(r["doc"]))
                and (not cn or any(cn == norm(CLAUSE_PREFIX.sub("", x.strip())) or cn in norm(r["clause"])
                                   for x in re.split(r"[;,]", r["clause"])))
                for r in rows)
      if not hit:
        missing.append(ref)
    families.append({"name": name[:120], "lines": [x[:120] for x in names[:20]], "refs": len(refs),
                     "missing": missing[:5], "gaps": gaps})
    if len(families) >= 300:
      break
def own_lines(path, tag):  # e013 V1, V8: the model's own lists, None when the file does not exist
  if not path:
    return None
  try:
    with open(path, encoding="utf-8", errors="replace") as f:
      return [[x.strip() for x in line.split("|")[1:]] for line in f
              if re.match(r"^\s*" + tag + r"\s*\|", line, re.I)][:200]
  except OSError:
    return None
conventions = own_lines(a.get("conventions"), "CONFLICT")
asks = own_lines(a.get("asks"), "ASK")
inventory = None  # v8 rule 3: the member list and the counts
if a.get("inventory"):
  members, counts = own_lines(a["inventory"], "MEMBER"), own_lines(a["inventory"], "COUNT")
  inventory = None if members is None else {"members": members, "counts": counts or []}
findings = None  # e015 (v7): each finding's numbers and key words against the text of the file it names
if a.get("findings"):
  lines = own_lines(a["findings"], "(?:FINDING|DETERMINATION)")
  if lines is not None:
    with open(a["findings"], encoding="utf-8", errors="replace") as f:
      tags = [m.group(1).upper() for m in re.finditer(r"^\s*(FINDING|DETERMINATION)\s*\|", f.read(), re.I | re.M)]
    STOP = set("that this with from have been were which their there these those into than then they will would "
               "shall should could does under over each only also when where what about after before because".split())
    findings = {"lines": len(lines), "determination": "DETERMINATION" in tags, "problems": []}
    for tag, parts in zip(tags, lines):
      text = parts[0] if parts else ""
      where = next((x.split(":", 1)[1].strip() for x in parts[1:] if x.lower().startswith("in:")), "")
      if tag == "FINDING" and text.lower() == "none":
        continue
      if not where:
        findings["problems"].append(f"{tag} '{text[:80]}': no `in: <delivered file>`")
        continue
      path = where if os.path.isabs(where) else os.path.join(ROOT, where)
      body = file_text(path) if os.path.isfile(path) else None
      if body is None:
        findings["problems"].append(f"{tag} '{text[:80]}': {where} is not a readable delivered file")
        continue
      have = {numkey(x) for x in numbers(body)}
      lost = [x for x in numbers(text) if not any(numkey(y) in have for y in (x, x * 100, x / 100))]
      key = {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in STOP}
      words_in = {w for w in key if w in body.lower()}
      share = len(words_in) / len(key) if key else 1.0
      if lost or share < a.get("findings_share", 0.6):
        why = []
        if lost:
          why.append("numbers not in it: " + ", ".join(f"{x:g}" for x in lost[:6]))
        if share < a.get("findings_share", 0.6):
          why.append(f"only {len(words_in)} of {len(key)} key words in it")
        findings["problems"].append(f"{tag} '{text[:100]}' not stated in {where} ({'; '.join(why)})")
      if len(findings["problems"]) >= 40:
        break
uncited = []
if V5.get("uncited") and rows:
  DOCS = (".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml",
          ".html", ".htm", ".xml", ".ifc", ".dxf", ".tex", ".rst")
  for c in corpus:
    low = c["path"].lower()
    if (low.endswith(DOCS) and c["path"] not in cited and c["path"] not in later
        and c["n"] not in ok_docs and norm(os.path.basename(c["path"])) not in ok_docs):
      uncited.append(os.path.relpath(c["path"], ROOT))
deliverable_problems = []
if a.get("templates") and os.path.isdir(a["templates"]):
  TOTAL = re.compile(r"^\s*(?:grand\s+|sub-?\s*)?totals?\b", re.I)
  given = {}
  for d, dirs, fs in os.walk(a["templates"]):
    for f in fs:
      given.setdefault(f.lower(), os.path.join(d, f))
  def header(rows):
    best = max(rows[:10], key=lambda r: sum(1 for c in r if str(c).strip()), default=[])
    return [str(c).strip() for c in best if str(c).strip()]
  def totals(rows):
    return [i + 1 for i, r in enumerate(rows) if any(TOTAL.match(str(c)) for c in r[:3])]
  for name, rows_d in deliverable_tables():
    base = name.split(" [")[0]
    tpl = given.get(os.path.basename(base).lower())
    if not tpl or norm(os.path.basename(base)) in ok_docs:
      continue
    with open(tpl, "rb") as h:
      tsheets = dict((n.split(" [", 1)[-1].rstrip("]") if " [" in n else "", r)
                     for n, r in tables(os.path.basename(tpl), h.read()))
    sheet = name.split(" [", 1)[1].rstrip("]") if " [" in name else ""
    t_rows = tsheets.get(sheet)
    if t_rows is None:
      continue
    have = {norm(c) for r in rows_d[:10] for c in r if str(c).strip()}
    lost = [c for c in header(t_rows) if norm(c) not in have]
    if lost:
      deliverable_problems.append(f"{name}: columns of the task's template missing: {', '.join(lost[:8])}")
    extra = totals(rows_d)
    if extra and not totals(t_rows):
      deliverable_problems.append(f"{name}: total row(s) {extra[:5]} in an itemised table whose template has none: "
                                  "item rows only")
  delivered = {}
  for name, _ in deliverable_tables():
    base, _, sheet = name.partition(" [")
    delivered.setdefault(os.path.basename(base).lower(), set()).add(sheet.rstrip("]"))
  for low, sheets in delivered.items():
    tpl = given.get(low)
    if not tpl or norm(low) in ok_docs or not low.endswith((".xlsx", ".xlsm")):
      continue
    with open(tpl, "rb") as h:
      want = [n.split(" [", 1)[1].rstrip("]") for n, _ in tables(os.path.basename(tpl), h.read()) if " [" in n]
    gone = [w for w in want if w not in sheets]
    if gone:
      deliverable_problems.append(f"{low}: sheets of the task's template missing: {', '.join(gone[:8])}")
print(json.dumps({"conventions": conventions, "asks": asks, "findings": findings, "inventory": inventory, "uncited": uncited[:200], "uncited_n": len(uncited),
                  "deliverables": deliverable_problems[:30],
                  "ok_target": ok_target, "tables": len({r["where"].rsplit(" row ", 1)[0] for r in rows}), "rows": len(rows),
                  "wrong": wrong, "wrong_core": wrong_core, "problems": [p[:300] for p in problems[:60]], "accepted": accepted[:40],
                  "unread": unread[:20],
                  "families": families if fam_text is not None else None}))
"""

VERSION_SCRIPT = r"""
import hashlib, json, os, shutil, sys, tarfile
args = json.loads(sys.argv[1])
paths, mode, archive = args["paths"], args["mode"], args.get("archive", "")
norm = [os.path.normpath(p) for p in paths]
if (any(p == "/" or not p.startswith("/") for p in norm) or len(set(norm)) != len(norm)
        or any(b.startswith(a + "/") for a in norm for b in norm)):
    sys.exit("unsafe deliverable paths: %s" % paths)

def files(path):
    if os.path.isdir(path) and not os.path.islink(path):
        for root, dirs, names in os.walk(path):
            dirs.sort()
            for name in sorted(names):
                yield os.path.join(root, name)
    elif os.path.lexists(path):
        yield path

def fingerprint():
    digest = hashlib.sha256()
    for path in paths:
        digest.update(("%s:%s\0" % (path, os.path.lexists(path))).encode())
        for name in files(path):
            digest.update(name.encode() + b"\0")
            if os.path.islink(name):
                digest.update(os.readlink(name).encode())
                continue
            with open(name, "rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
    return digest.hexdigest()

def unpack(tar, where):
    try:
        tar.extractall(where, filter="data")
    except TypeError:  # a Python without extraction filters
        tar.extractall(where)

def remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.remove(path)

out = {}
if mode == "save":
    size = sum(os.path.getsize(n) for p in paths for n in files(p) if not os.path.islink(n))
    if size > args["max_bytes"]:
        out["error"] = "the deliverables hold %d MB, too much to copy" % (size >> 20)
    else:
        os.makedirs(os.path.dirname(archive), exist_ok=True)
        with tarfile.open(archive, "w") as tar:
            for path in paths:
                if os.path.lexists(path):
                    tar.add(path, arcname=path.lstrip("/"))
        for old in args.get("prune", []):  # copies of versions that can no longer be put back
            if os.path.exists(old):
                os.remove(old)
elif mode == "restore":
    stage = archive + ".stage"
    shutil.rmtree(stage, ignore_errors=True)
    with tarfile.open(archive) as tar:
        unpack(tar, stage)
    aside, placed = [], []
    try:  # the files in place go aside first, and come back if anything fails
        for path in paths:
            if os.path.lexists(path):
                old = path + ".ple-old"
                remove(old)
                os.rename(path, old)
                aside.append((path, old))
        for path in paths:
            staged = os.path.join(stage, path.lstrip("/"))
            if os.path.lexists(staged):
                os.makedirs(os.path.dirname(path) or "/", exist_ok=True)
                shutil.move(staged, path)
                placed.append(path)
    except BaseException:
        for path in placed:
            remove(path)
        for path, old in aside:
            if not os.path.lexists(path):
                os.rename(old, path)
        raise
    for path, old in aside:
        remove(old)
    shutil.rmtree(stage, ignore_errors=True)
out["fingerprint"] = fingerprint()
print(json.dumps(out))
"""
# How long a model call may go without a byte before it is retried. A model
# at its highest effort can reason silently for many minutes (seen: about 19
# for Claude Opus 5.5), so this sits just under the egress proxy's 30-minute
# cut of silent connections rather than at 15 minutes, where the retry would
# throw the reasoning away and start it again.
MODEL_TIMEOUT_SEC = 1740
# Reasoning overflow (THINKING_FALLBACK=1): a turn cut off at the output limit
# before any visible output (the model's reasoning filled the limit) is not an
# empty turn. The next call asks for the next lower effort on EFFORT_LADDER
# (xhigh is skipped: not every endpoint takes it, and a refused level makes the
# harness drop the parameter, which the gateway answers with the model's
# highest), and the model is told to act. After MAX_OVERFLOWS in a row the
# empty-turn rule applies again.
THINKING_FALLBACK = os.environ.get("THINKING_FALLBACK", "") == "1"
EFFORT_LADDER = ("max", "high", "medium", "low")
MAX_OVERFLOWS = 4
# Effort recovery (EFFORT_RECOVER=1, with THINKING_FALLBACK=1): a step down was
# for the rest of the task, so a few hard steps could leave all the later work
# at the lowest effort. After RECOVER_TURNS normal turns in a row (visible text
# or tool calls), the effort steps one level back up, never above the level the
# task started at (EFFORT).
EFFORT_RECOVER = os.environ.get("EFFORT_RECOVER", "") == "1"
RECOVER_TURNS = 3
OVERFLOW_NOTE = (
    "Your reasoning used the whole {limit}-token output limit before you acted."
    " Take one concrete step now: a tool call, or write what you have so far to"
    " a file; you can refine it in later steps."
)
# The final message until the model writes one: graders read it.
NO_SUMMARY = (
    "The task ended before a final summary was written. The deliverables are"
    " the files written under {workdir}."
)
# How endpoints word an error saying the conversation no longer fits (xAI's:
# "maximum prompt length is N but the request contains M tokens"). OpenAI's
# error for too many tools ("'tools': array too long") does not match.
CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# The context window and the prompt's share of it, as vLLM, OpenAI, Anthropic,
# Gemini and xAI word them in such an error.
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
MIN_OUTPUT = 1024  # the fewest output tokens to ask for
# characters an unread tool result keeps, however full the context
UNREAD_KEEP = 600
# tokens left free in the window, since tokenizers count a little differently
CONTEXT_MARGIN = 1024
# How endpoints word an error refusing a parameter or value outright, unlike one
# that names a smaller maximum.
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)"
    r"|extra (inputs|fields)|unexpected",
    re.I,
)
# The standard fields of a streamed tool call, of its function, and of a reply's
# delta. Any other field an endpoint sends goes back with the message: Gemini
# refuses a tool call without its thought signature, which comes in the call's
# extra_content.
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}

client = openai.AsyncOpenAI(
    base_url=os.environ.get("MODEL_BASE_URL"),
    api_key=os.environ.get("MODEL_API_KEY") or "none",
    max_retries=0,
    timeout=MODEL_TIMEOUT_SEC,
)

SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file and edit_file. The container has no internet access.{mcp}

How to work:
- Read the whole task, then look at the files you were given before choosing an approach.
- Work in small, verified steps. Compute numbers with code rather than by hand, and check units.
- When the task says how the result is checked (a time limit, a format, a test), check it that way yourself.
- Write each deliverable exactly where, under the name and in the format the task asks for. Write it early, then \
improve it.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, such as python3 and the libraries in the \
container, so they are real files of that format.
- Before you finish, open every deliverable again and check that it is complete and readable.{register}
- You have about {minutes} minutes in total; the time left is shown after the results of your tools.

When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file) \
and the key results. That answer is graded together with your files."""

REGISTER_RULES = """
- Before you design, call record_constraints with every hard constraint the task and its documents set (each shall \
or must, limit, code clause or acceptance criterion, with its value and units), each deliverable and the objective. \
Call it again when you find more.
- Meet every hard constraint first, with a small margin: a design that breaks even one loses most of the task's \
score, however good it is otherwise. Save a compliant version of each deliverable early.
- Then improve the objective (cost, weight, energy, time, ...) while every hard constraint still holds: a better \
compliant design scores higher. Check the constraints again after each change, and go back to the last compliant \
version if a change breaks one.
- When you answer with your summary, an independent checker reviews your deliverables against the constraints."""

SECURE_RULES = """
- Before you design, call record_constraints with every hard constraint the task and its documents set (each shall \
or must, limit, code clause or acceptance criterion, with its value and units), each input the design rests on (a \
load, dimension, rating, price or property: its value, unit, source file and clause, and revision), each deliverable \
and the objective. Where documents disagree or come in several revisions, find out which one governs (usually the \
latest issue, or the one the task names) and record what it supersedes. Call it again when you find more.
- If the task asks for a design or a selection, first make a baseline: a deliberately simple, conservative design \
that meets every hard constraint with a clear margin (oversized rather than clever). Write it to the deliverables, \
keep a copy outside them (for example under /tmp), and record it (kind baseline: the design, its objective value and \
the copy's path). A design that breaks even one hard constraint loses most of the task's score, however good it is \
otherwise.
- Then improve the objective (cost, weight, energy, time, ...) while every hard constraint still holds: a better \
compliant design scores higher. Recheck the constraints after each change, replace the deliverables only with a \
design that passes, and go back to the last compliant version if a change breaks one.
- When you answer with your summary, an independent checker checks the governing inputs against their sources and \
recomputes the governing margins from your deliverables."""

DELIVERABLE_RULES = """
- Record each deliverable with record_constraints (kind deliverable, with its exact path and format), and write a \
first complete version of every deliverable early, then improve it: the files are what is graded, and the harness \
checks that each one exists and opens before you finish."""

FORMULATE_RULES = """
- When the task asks for the best design or selection (least cost, weight, energy, ...), formulate before you \
solve, in one script that you rerun from the start after every change: the inputs (with units and source), the \
options for each choice (every size, rating, product or layout the documents allow), each hard constraint as a \
margin that is positive when it holds, and the objective exactly as the task defines it (every cost term, period and \
rate it names). Then search all the options: enumerate them (itertools.product, vectorised with numpy where the \
container has it beyond about 100,000 combinations) up to about a million, after dropping the options that already \
break a constraint on their own; or use scipy.optimize where the container has it (check with python3 -c \
"import scipy"; with no internet, nothing can be installed): milp for many discrete choices, minimize for continuous \
sizes, then try the buildable values on both sides of each result and recheck every margin.
- Validate before you accept the result: count the options searched; every margin of the chosen design is positive; \
a finer grid or step gives the same choice; it beats your first compliant design, or you find out why not. Change \
each governing input by ±2 %: where a margin turns negative, recheck that calculation against its clause (method, \
units, rounding), and where the clause leaves a choice of method, take the conservative reading or state your choice \
in the report. Note the next-best options and why they lost.
- Generate the deliverables from the script's results by code, with no number typed by hand, then open them again \
and compare their numbers with the results. In a report, state the assumptions, the input revisions used and what \
you did not check."""

G_FIRST_RULES = """
- Check every hard constraint in every case the task defines (each scenario, load case, circuit, zone, member, \
...), not only the governing one: a single case that breaks a limit loses most of that case's score, however good \
the rest is. Keep a script that prints the margin of every hard constraint in every case, and rerun it before you \
replace a deliverable.
- Once your deliverables are complete (after your baseline, or by half the time), an independent checker reviews \
them while you work: fix what it confirms before you optimise further."""

G_FIRST_CHECK_NOTE = """

Check the hard constraints in every case the task defines (each scenario, load case, circuit, zone, member, ...), \
not only the governing one: a single case that breaks a limit loses most of that case's score."""

INSPECT_FIRST = """You gave a verdict without opening anything. Open the deliverables and recompute the governing \
hard constraints by your own route first, then give your verdict."""

EARLY_SUMMARY = "(A check in mid-task: the engineer is still working. Check the deliverables as they are now.)"

EARLY_FIX_NOTE = """[An independent check of your current deliverables found these problems:
{issues}
Fix each CONFIRMED problem now, before you optimise further: every hard constraint must hold in every case. Look \
into each UNVERIFIED point yourself, and change the design only if you confirm it.]"""

EARLY_PASS_NOTE = """[An independent check of your current deliverables confirmed no problem.{points}
Keep every hard constraint holding in every case while you improve the design.]"""

ANYTIME_RULES = """
- Work in versions. As soon as your deliverables form a complete design that meets every hard constraint in every \
case, save them with save_version: version 1. Then improve: whenever a better design is complete and your check \
shows every hard constraint met in every case, write it to the deliverables and save it as the next version. Save \
only versions that beat the last one.
- The graded files are always a saved version: if time runs out in the middle of a change, or a check confirms a \
broken hard constraint in the current design, the harness puts back your last good saved version. You can put one \
back yourself with restore_version.
"""

ANYTIME_FINISH_RULE = """
- Use the time to improve, not to stop early; in the last part of the time the harness tells you to stop optimising \
and finish, so that the final check has time."""

UNSAVED_REQUEST = """Your deliverables have changes after your last saved version (version {n}{objective}). If \
they are complete and your check shows every hard constraint met in every case, save them with save_version; \
otherwise put version {n} back with restore_version. Then answer with your summary."""

PUT_BACK_STATE = "Your deliverables were put back to version {n}{objective}: the later changes {why}. "

PUT_BACK_NOTE = PUT_BACK_STATE + "Answer with your summary of version {n}."

IMPROVE_REQUEST = """About {minutes} minutes are left before the finish phase, and your best saved version is \
version {n}{objective}. If a better design is possible (the objective improved while every hard constraint still \
holds in every case), keep optimising and save each better complete version with save_version. If you are sure it \
cannot be improved, say why and answer with your summary again."""

FINALIZE_NOTE = """[About {minutes} minutes are left: time to finish. Stop optimising. Make sure your deliverables \
are your best complete version that meets every hard constraint in every case: save it with save_version if it is \
not saved yet, or put back your last saved version with restore_version if your current change is unfinished. Then \
answer with your summary; an independent check follows. Saved versions: {versions}.]"""

FORCE_NOTE = """[Time to finish now: the final check needs the rest of the time. {state}Answer now with your \
summary of the deliverables as they are.]"""

SAVE_HINT = " Once the fixed design is complete and your check passes, save it with save_version."

# put at the head of the final message when a version went back with no time left for a new summary
CLOSING_NOTE = "[Note: the deliverables are saved version {n}{objective}; the later changes {why}, so they were \
not kept.]\n\n"

REPAIR_REQUEST = """These deliverables are missing or do not open:

{problems}

Write them now, at exactly these paths and in their formats; then answer with your updated summary."""

EARLY_REMINDER = """[Over a third of the time has passed, and these deliverables are not ready:
{problems}
Write a first complete version of each now, then improve it: the files are what is graded.]"""

HARD_GATE_RULES = """
- The harness has swept the task's files for sentences that may state requirements: you get the first of them \
after the task, and all of them are in {requirements}. Go through them and record every hard constraint they set \
with record_constraints; leave out what does not bind your deliverables. Not every hard constraint says shall or \
must: read the tables, criteria and notes too.
- Write a check script at {script} and keep it current. Run with python3 from {workdir}, it reads your deliverables \
themselves (the graded files, not your notes or working results), recomputes every recorded hard constraint in every \
case the task defines, and prints one line for each constraint and case:
  HARD | <constraint> | <case> | value=<value and unit> | limit=<limit and unit> | PASS
with FAIL instead of PASS when it does not hold. PASS needs a margin: at most {max_pct} % of a maximum and at least {min_pct} % of \
a minimum, unless the task sets an exact value or its own tolerance. A constraint it cannot compute from the \
deliverables prints UNCHECKED | <constraint> | <why>. Use only what python3 in the container has, and write no \
file from it: it only reads and prints.
- The harness runs the script itself, at every save_version and when you answer with your summary. A version is good \
only when every line is PASS and every recorded hard constraint has a line; while one fails, is unchecked or has no \
line and time is left, your summary comes back with the lines to fix."""

HARD_FIRST_RULES = """
- The order of the work: produce, check independently, state explicitly. The objective pays nothing while one hard \
requirement fails, so optimise it only once every hard family is found, recorded, checked and passing.
- Read literally where a machine reads: the file names, sheet names, columns, units, sign conventions and matching \
rules the task defines are a schema, to follow word for word. Read for intent where an engineer reads: a request to \
check something means finding out whether it holds, from the record, not confirming it.
- Find every hard family. {target}Map each area the task's grading text names to the families in it, and keep the map \
in {families}, one line per family:
  FAMILY | <family> | lines: <HARD line name>; <HARD line name> | register: <document> :: <clause>; ...
naming the HARD lines of {script} that check it and, when the task asks for a requirements register, the rows that \
state it. The harness reads the map at every save_version and before your summary.
- Check the work with something other than the method that produced it: a conservation law or balance (what goes \
in against what comes out, computed from the inputs themselves), signs, units, limiting cases, a different method or \
source, a hand calculation of a simple sub-case. Rerunning the same model or rereading your own reasoning does not \
count. Where the documents give an example with a known result, check your implementation against it. Give each \
such check its HARD line, named for what it is: `HARD | balance: <what> | ...` or `HARD | example: <which> | ...`. \
The harness refuses to finish without at least one; where none can apply (a memo, a review), print \
`INDEPENDENT | n/a | <why>` instead.
- Margins from the task's own documents: where they state how closely reported values must agree with a check or a \
re-analysis (a tolerance), find it, record it, and keep each hard check's margin wider than that tolerance, so that a \
re-analysis by another method still finds every limit met.
- State every claim explicitly, traceably and unambiguously: one sentence per finding with its value and its \
source; numbers in their plainest form, in the source's own units, no formulas inside prose. Whoever reads it next, \
code or an engineer, must not have to infer anything.
- A requirements register, when the task asks for one:{sources} The harness checks each row against the task's \
files: the clause must occur in the document cited, and that document must be the governing revision. A finding you have confirmed wrong (a scanned page, the governing document after all): \
write `<document> :: <clause> :: <reason>` or `<document> :: <reason>` to {lint_ok}.
- Memos, reviews and replies: list the findings first (each discrepancy, missing document or breach), decide from \
that list, then state each as above with its disposition and who must do what. Check the addressee, headings and file \
name against the request. Model files you produce (IFC and the like): validate them by a script before submitting."""

COUNT_REMINDER = """Your hard check passes, but:
{notes}
A hard family you have not found is not checked, and one miss is enough to lose the objective's credit. Look again, \
area by area of the task's grading text; record, check and map what you find, save the version, and answer with your \
summary again (or say why the count is met)."""

GRADING_NOTE = """

[Harness: the grading text above states {hard} hard families{of_all}. Find, record and check all {hard} before you \
optimise anything; map them in {families}.]"""

SWEEP_NOTE = """

[Requirement sweep by the harness (no model): {found} sentences in {read} files may state requirements; the first \
{shown} follow, all of them are in {requirements}.{unread} Record the hard constraints among them with \
record_constraints.
{head}]"""

GATE_REQUEST = """The hard-constraint check ({script}) does not pass yet, so the design is not done:
{problems}
Fix the design (or the script, where it reads or computes something wrong; never by loosening a limit) until every \
recorded hard constraint prints PASS with its margin in every case. Save the passing version with save_version, then \
answer with your summary. About {minutes} minutes are left."""

UNVERIFIED_REQUEST = """The independent check confirmed no problem, but it could not verify these points:
{points}
An unverified hard constraint is not shown to hold. Settle each by computation: give it its line in {script} (or \
correct the script), fix the design if a line fails, save the passing version with save_version, and answer with \
your summary again."""

GATE_CHECK_NOTE = """

# The engineer's own hard-constraint check ({script}), as it printed now
{output}
It is the engineer's route: recompute the governing margins by your own, and look for hard constraints it misses."""

CHECKER = """You independently check an engineer's deliverables in a Linux container: bash starts in {workdir} and \
read_file reads files. The container has no internet access. Do not change, create or delete any file: only read and \
compute.

You get the task, the engineer's constraint register and the engineer's summary. Check the deliverables themselves, \
not the summary's claims: open each deliverable, recompute the key numbers with code where you can, and compare \
every hard constraint with its limit, units included. Check that each deliverable is where the task asks, in the \
format it asks for, and opens.

End with your verdict on a line of its own: VERDICT: PASS if every hard constraint holds and every deliverable is in \
place; otherwise VERDICT: FAIL, followed by a numbered list of the problems: the requirement, the value you found \
against its limit, and what to fix. List only problems you verified; mark anything you could not check UNVERIFIED."""

SECURE_CHECKER = """You independently check an engineer's deliverables in a Linux container: bash starts in {workdir} \
and read_file reads files. The container has no internet access. Do not change, create or delete any file: only read \
and compute (run python3 with the code on its command line or in a heredoc).

You get the task, the engineer's constraint register and the engineer's summary. A design that breaks even one hard \
constraint loses most of its score, so find any that is broken; a false alarm costs too, because the engineer will \
then change a design that was right. You have {steps} turns (a turn can run several tools at once): spend about a \
quarter of them on step 1, a quarter on step 2 and half on step 3, and reach step 3 even if steps 1 and 2 are not \
exhaustive. Work in this order:
1. Deliverables: each is where the task asks, in the format it asks for, and opens, and they agree with each other. \
Read the design from the deliverables themselves (the graded files), not from the summary or the engineer's scripts.
2. Inputs: for the inputs the design is most sensitive to, open the source the register gives and check the value, \
its units, and that no later revision, addendum or other document of the task supersedes it.
3. Governing margins: take the two or three hard constraints closest to their limits (or that the optimisation \
pushed against) and recompute each by a route of your own, different from the engineer's: a closed-form hand \
calculation, a conservative bound, an independent estimate or a units check, as a short python3 snippet. Do not \
rerun the engineer's scripts: they would repeat the same mistakes. Check the other hard constraints more briefly, \
including any the task sets that the register misses.

A problem is CONFIRMED only when you read the value in the deliverable and your own route shows that it breaks the \
limit by more than the uncertainty of your method, or when a deliverable is missing, does not open or contradicts \
another. A wrong or superseded input is CONFIRMED only when you cite both places (the value the deliverable uses, and \
the governing source with its file, clause and revision) and show that the deliverable uses the other value; say \
whether it changes a governing margin. Anything else you suspect is UNVERIFIED.

End with your verdict on a line of its own: VERDICT: FAIL if at least one problem is CONFIRMED, otherwise VERDICT: \
PASS. After it, a numbered list of the problems, each starting with CONFIRMED or UNVERIFIED: the requirement, the \
value in the deliverable (file and place) against its limit, how you computed it, and for a confirmed one what to \
fix."""

CHECK_REQUEST = """# Task
{instruction}

# Constraint register
{register}

# The engineer's summary
{summary}

Check the deliverables now."""

NO_REGISTER = "(none recorded: take the hard constraints from the task and its files)"

FIX_REQUEST = """An independent check of your deliverables against the constraints found these problems:

{issues}

Fix them now, hard constraints first and with a margin, without breaking anything that already holds. Then check \
your deliverables again and answer with your updated summary."""

SECURE_FIX_REQUEST = """An independent check of your deliverables found these problems:

{issues}

Fix each CONFIRMED problem now, hard constraints first and with a margin, without breaking anything that already \
holds; if you cannot fix one in the time left, restore your last version that meets every hard constraint (your \
baseline at worst, once you have checked that it does). Look into each UNVERIFIED point yourself and change the \
design only if you confirm it. Then check your deliverables again and answer with your updated summary."""

MCP_DIRECT = """

The task also offers its own tools (the functions named <server>__<tool>)."""

MCP_CATALOG = """

The task also offers its own tools, listed below by server. Call mcp_find to see a tool's parameters, then mcp_call \
to run it.
{catalog}"""

SUMMARY_PROMPT = """The conversation is getting long, so the earlier turns will be removed. Write notes that let you \
continue without them: what the task requires, what you found in the files, every file you created or changed (with \
its path and state), the numbers and decisions so far, and what remains to do. Be specific."""


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    required: List of required parameter names.
    **properties: Parameter JSON Schema definitions keyed by parameter name.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a new shell in the working directory: only"
        " files persist between calls.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": (
                "Stop the command after this many seconds (default 120)."
            ),
        },
    ),
    tool(
        "read_file",
        "Read a text file from the task container.",
        ["path"],
        path={"type": "string"},
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": (
                "Add to the end of the file instead (write a large file in"
                " parts)."
            ),
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must occur exactly once unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]
# e009: the saved versions of the deliverables
SAVE_VERSION_TOOL = tool(
    "save_version",
    "Save your deliverables as they are now as the next version: a complete"
    " design that meets every hard constraint in every case by your own check."
    " The graded files are always a saved version: deliverables that differ"
    " from your last good saved version at the end are put back to it.",
    ["note"],
    note={
        "type": "string",
        "description": (
            "What this version is, and how you checked every hard constraint."
        ),
    },
    objective={
        "type": "string",
        "description": (
            "The objective's value for this version, with its unit (or n/a)."
        ),
    },
)
RESTORE_VERSION_TOOL = tool(
    "restore_version",
    "Put a saved version of your deliverables back in place (the last good one"
    " when no number is given).",
    [],
    version={"type": "integer", "description": "The version's number."},
)


def objective_text(version: dict[str, Any]) -> str:
  """` (objective <value>)` for a version that has one, else `""`."""
  return f" (objective {version['objective']})" if version.get("objective") else ""


def register_tool(secure: bool) -> dict[str, Any]:
  """The record_constraints tool; `secure` adds inputs and a baseline (e005)."""

  def string(description: str) -> dict[str, str]:
    return {"type": "string", "description": description}

  kinds = ["hard", "soft", "deliverable", "objective"]
  entry = {
      "kind": {"type": "string", "enum": kinds},
      "text": string("The requirement, with its value and units."),
      "source": string("Where it comes from: file and clause."),
      "check": string("How to verify it in the deliverables."),
      "path": string("For a deliverable: its file path."),
  }
  about = (
      "every hard constraint, each deliverable (with its path) and the"
      " objective"
  )
  if secure:
    entry["kind"] = {"type": "string", "enum": kinds + ["input", "baseline"]}
    entry.update(
        text=string(
            "The requirement, with its value and units; for an input, what"
            " it is; for the baseline, the design."
        ),
        source=string(
            "Where it comes from: file and clause (page, table, sheet or"
            " drawing)."
        ),
        path=string(
            "For a deliverable: its file path; for the baseline: where its"
            " copy is."
        ),
        value=string(
            "For an input: its value; for the baseline: its objective value."
        ),
        unit=string("The unit of value."),
        revision=string(
            "For an input: its document's revision or date, and what it"
            " supersedes."
        ),
    )
    about = (
        "every hard constraint, the inputs the design rests on, each"
        " deliverable (with its path), the baseline design and the objective"
    )
  return tool(
      "record_constraints",
      f"Record the task's constraint register: {about}. The harness keeps it"
      " for the whole task (it survives context trimming) and checks your"
      " deliverables against it before you finish. Each call replaces the"
      " whole list.",
      ["constraints"],
      constraints={
          "type": "array",
          "items": {
              "type": "object",
              "properties": entry,
              "required": ["kind", "text"],
          },
      },
  )


REGISTER_FIELDS = ("kind", "text", "source", "check", "path", "value", "unit",
                   "revision")
MCP_TOOLS = [
    tool(
        "mcp_find",
        "Show the description and parameters of the task's own tools that match"
        " a query.",
        ["query"],
        query={
            "type": "string",
            "description": "A tool name, or words describing what you need.",
        },
    ),
    tool(
        "mcp_call",
        "Run one of the task's own tools.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "The tool's name as listed."},
        arguments={"type": "object"},
    ),
]


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates `text` in the middle if it exceeds `limit` characters.

  Args:
    text: String to clip.
    limit: Maximum character length before truncation.

  Returns:
    The original string if within `limit`, or a middle-truncated string.
  """
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses a tool call's arguments into a dict or returns an error string.

  Rewrites `call["arguments"]` as canonical JSON (`"{}"` when invalid) because
  endpoints reject conversations containing malformed tool-call arguments.

  Args:
    call: Tool-call dictionary with an `arguments` JSON string field.

  Returns:
    The parsed arguments dictionary, or an error string for the model.
  """

  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and appends `_2`, `_3`, ... if in `taken`.

  Args:
    name: Desired function name.
    taken: Collection or mapping of already-used function names.

  Returns:
    A unique function name of at most 64 characters.
  """
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str) -> str:
  """Strips `<think>...</think>` reasoning blocks from `text`.

  Args:
    text: Assistant response content string.

  Returns:
    The trimmed response text with inline `<think>` blocks removed.
  """
  return re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  """Extracts non-null extra fields from a streamed SDK object `part`.

  The OpenAI SDK stores undeclared provider fields in `part.model_extra`.

  Args:
    part: Streamed Pydantic model object (delta, tool call, or function).
    known: Set of standard field names to exclude.

  Returns:
    Dictionary of extra fields not in `known` whose values are not `None`.
  """
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def merged(old: Any, new: Any, key: str = "") -> Any:
  """Merges a single delta's extra field value `new` into `old`.

  Merges dictionaries key-by-key, concatenates lists, and replaces scalars.
  Delegates `thinking_blocks` lists to `thinking_blocks()`.

  Args:
    old: Accumulated field value so far.
    new: Incoming delta field value.
    key: Field name being merged.

  Returns:
    The merged field value.
  """
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  """Accumulates streamed Claude `thinking_blocks` deltas.

  Joins consecutive deltas into the current block until a `signature` closes it;
  redacted blocks (containing `data`) arrive whole and are kept separate.

  Args:
    blocks: Existing list of accumulated thinking blocks.
    new: New list of thinking block deltas from the stream chunk.

  Returns:
    Updated list of thinking block dictionaries.
  """
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def signed(block: Any) -> bool:
  """Returns whether `block` has a `signature` or redacted `data` field.

  Args:
    block: Candidate thinking block dictionary.

  Returns:
    `True` if Claude will accept `block` in a subsequent turn, else `False`.
  """
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  """Filters `thinking_blocks` in `message`, keeping blocks matching `unless`.

  Args:
    message: Assistant message dictionary to modify in place.
    unless: Predicate `unless(block)` returning `True` for blocks to keep.

  Returns:
    The modified `message` dictionary.
  """
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def marked(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Returns the messages a Chat Completions call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control` (2 of Claude's 4 cache breakpoints), so every turn reads the
  conversation so far from the cache instead of paying for all of it again.
  The stored conversation stays as it is.

  Args:
    messages: The conversation so far.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  if not CACHE_MARK:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Converts Chat Completions messages into Responses API input items.

  Assistant turns produced by the Responses API are replayed using their saved
  output items (including encrypted reasoning). Each function call takes its id
  and name from the turn's stored tool call, and its arguments as
  `parse_arguments` rewrote them.

  Args:
    messages: Conversation messages in Chat Completions format.

  Returns:
    The `input` list for a Responses API call.
  """
  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": m["content"],
      })
    elif m["role"] != "assistant":
      items.append({"role": m["role"], "content": m["content"]})
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({"role": "assistant", "content": m["content"]})
      items += [
          {
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  """Returns Responses API `usage` in the shape `record` and `report` read.

  Args:
    usage: A Responses API usage object, or None.

  Returns:
    An object with `prompt_tokens`, `completion_tokens` and
    `prompt_tokens_details.cached_tokens`, as Chat Completions reports them, or
    None.
  """
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a single task MCP server and its discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="custom-harness")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    """Initializes the MCP session and fetches the server's tool list."""
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    """Calls tool `name` on the MCP server and formats the result as text.

    Args:
      name: Unprefixed MCP tool name on this server.
      arguments: Tool input arguments dictionary.

    Returns:
      Formatted text output (prefixed with `error: ` if `isError` is set).
    """
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":  # its uri, name and mimeType
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed chat-completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra = {}  # fields beyond DELTA_FIELDS, sent back with the message
    self._by_index, self._by_id, self._last = {}, {}, None

  def add_call(self, part: Any) -> None:
    """Adds one streamed tool-call delta to the accumulated calls.

    Groups deltas by `index`, or by `id` when an endpoint omits or reuses
    `index`. Deltas with neither continue the most recent call unless
    `_another_call` detects a new call boundary. Preserves provider-specific
    extra fields on both the call and its `function`.

    Args:
      part: Streamed tool-call delta object from a completion chunk.
    """
    index, call_id = (
        getattr(part, "index", None),
        getattr(part, "id", None) or "",
    )
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    """Checks whether a nameless-ID delta for `name` starts a new tool call.

    Returns `True` when `call` already has a function name and either `name`
    differs or `call["arguments"]` is already a complete JSON object.

    Args:
      call: Currently accumulating tool-call dictionary.
      name: Function name on the incoming delta.

    Returns:
      `True` if the delta begins a separate tool call, else `False`.
    """
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    """Builds the assistant message dict for the conversation history.

    Preserves provider-specific fields while stripping unsigned thinking blocks
    that Claude would reject.

    Returns:
      The formatted assistant message dictionary.
    """
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):  # pylint: disable=g-bad-exception-name
  """Raised when retrying a failed model call would exceed the time budget."""


class CutOff(asyncio.TimeoutError):  # pylint: disable=g-bad-exception-name
  """Raised when a streamed reply is cut off by its per-call deadline."""


class StreamBadRequest(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream reports a non-retryable bad request error.

  OpenAI streams report errors via `type` and `code` strings (such as
  `invalid_request_error` or `context_length_exceeded`) instead of an HTTP 400
  status. Treating them as 400-equivalent allows `remedy()` to adjust the
  request rather than retrying it unchanged.
  """


# `type` or `code` values of an in-stream error that mark a bad request
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def stream_error(error: Any) -> openai.OpenAIError:
  """Classifies an in-stream error object as a bad request or a truncated stream.

  Args:
    error: Error object or dict reported inside an SSE stream.

  Returns:
    `StreamBadRequest` if the error type, code, or message indicates an invalid
    request or context overflow; otherwise `StreamCut` so the call is retried.
  """
  def field(name: str) -> Any:
    if isinstance(error, dict):
      return error.get(name)
    return getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class StreamCut(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream ends before reporting a finish reason.

  Indicates a dropped connection, proxy timeout, or transient in-stream error.
  The partial response is discarded and the call is retried.
  """


class Agent:
  """Manages the conversation, tool execution, and context compaction loop."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.tools = list(TOOLS)
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.messages: list[dict[str, Any]] = []
    self.prompt_tokens = 0
    # Each call asks for output_limit(): output_ceiling (MAX_OUTPUT_TOKENS,
    # lowered by shrink_output when the endpoint refuses that many), or less
    # when the context window has less room beside the prompt.
    self.output_ceiling = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    self.context_window: int | None = None  # learned from a context-full error
    self.max_output = self.output_ceiling  # the limit the last call asked for
    # max_tokens once an endpoint refuses this one
    self.token_limit = "max_completion_tokens"
    # empty once an endpoint refuses it
    self.effort = {"reasoning_effort": EFFORT}
    self.overflows = 0  # turns in a row whose reasoning filled the output limit
    self.normal_turns = 0  # e008: normal turns in a row since the last step down or up
    # whether calls go to the Responses API rather than Chat Completions
    self.responses = MODEL.lower().startswith(RESPONSES_MODELS)
    self.finish_margin = FINISH_MARGIN_SEC
    self.secure = CONSTRAINT_REGISTER and SECURE_G  # e005, inside e002
    if CONSTRAINT_REGISTER or DELIVERABLE_CHECK:
      self.tools.append(register_tool(self.secure))
    # e009: the saved versions of the deliverables, and the finish phase
    self.anytime = ANYTIME_VERSIONS and DELIVERABLE_CHECK
    if self.anytime:
      self.tools += [SAVE_VERSION_TOOL, RESTORE_VERSION_TOOL]
    self.versions: list[dict[str, Any]] = []
    # the version the deliverables were last set to (saved, or put back)
    self.base: dict[str, Any] | None = None
    self.finalized = False  # the finish phase's note was given
    self.forced = False  # the harness asked for the summary itself
    self.unsaved_asked = False
    self.improve_asked = False
    self.closing_note = ""  # for the final message, when a version went back at the very end
    self.check_seconds = 0.0  # the longest check so far, to size the finish phase
    self.longest_turn = 0.0  # the longest model call plus its tools, to time the forced summary
    self.register: list[dict[str, str]] = []  # from record_constraints
    self.baseline_nudged = False  # "No baseline yet" was said
    self.formulate_nudged = False  # e006: "Objective recorded: formulate" said
    self.check_rounds = 0
    self.total_time: float | None = None  # the task's time at the start
    self.repair_rounds = 0
    self.reminded = False  # the early reminder about deliverables was given
    self.reviewed = False  # v8 rule 5: the review round was asked for
    # e007: the mid-task check (once) and when the deliverables were last looked at for it
    self.g_first = G_FIRST and CONSTRAINT_REGISTER and DELIVERABLE_CHECK
    self.early_checked = False
    self.early_polled = 0.0
    self.started = time.time()
    # e010: the hard gate
    self.gate = HARD_GATE and CONSTRAINT_REGISTER and DELIVERABLE_CHECK
    self.gate_rounds = 0
    self.unverified_rounds = 0
    self.last_gate: dict[str, Any] | None = None
    # e011: hard first, with the task's own grading targets
    self.hard_first = self.gate and HARD_FIRST
    self.first_found: dict[str, Any] = {}
    self.count_reminded = False
    self.targets: dict[str, Any] = {
        "hard": None, "families": None, "section": "",
        "matches": []}

  async def run(self) -> str:
    """Runs the agent tool-calling loop until the task is complete.

    Returns:
      The final summary message produced by the agent.
    """
    if not self.session.final_message:
      self.session.final_message = NO_SUMMARY.format(
          workdir=self.session.workdir
      )
    mcp = await self.connect_mcp()
    if self.hard_first:
      self.targets = grading_targets(self.session.instruction)
      await self.session.log(
          f"hard first: the grading text states {self.targets['hard']} hard"
          f" families of {self.targets['families']}"
          f" (matches: {self.targets['matches']})"
      )
    left = self.total_time = self.session.time_left()
    self.started = time.time()
    # time kept for the final summary: FINISH_MARGIN_SEC, or a quarter of a
    # short task's time
    self.finish_margin = (
        FINISH_MARGIN_SEC
        if left is None
        else min(FINISH_MARGIN_SEC, max(left, 0) / 4)
    )
    self.messages = [
        {
            "role": "system",
            "content": SYSTEM.format(
                workdir=self.session.workdir,
                mcp=mcp,
                minutes=int(left / 60) if left else "unlimited",
                register=(
                    SECURE_RULES
                    if self.secure
                    else REGISTER_RULES if CONSTRAINT_REGISTER else ""
                )
                + (DELIVERABLE_RULES if DELIVERABLE_CHECK else "")
                + (FORMULATE_RULES if FORMULATE_SOLVE else "")
                + (G_FIRST_RULES if self.g_first else "")
                + (ANYTIME_RULES if self.anytime else "")
                + (
                    ANYTIME_FINISH_RULE
                    if self.anytime
                    and (self.total_time or 0) >= FINISH_PHASE_MIN_TASK_SEC
                    else ""
                )
                + (
                    HARD_GATE_RULES.format(
                        requirements=f"{GATE_DIR}/requirements.txt",
                        script=self.gate_script(),
                        workdir=self.session.workdir,
                        max_pct=FIRST_MAX_PCT if self.hard_first else GATE_MAX_PCT,
                        min_pct=FIRST_MIN_PCT if self.hard_first else GATE_MIN_PCT,
                    )
                    if self.gate
                    else ""
                )
                + (self.hard_first_rules() if self.hard_first else "")
                + (self.v5_rules() if self.hard_first else ""),
            ),
        },
        {
            "role": "user",
            "content": self.session.instruction
            + (await self.sweep() if self.gate else "")
            + (
                GRADING_NOTE.format(
                    hard=self.targets["hard"],
                    of_all=(
                        f" (of {self.targets['families']} in all)"
                        if self.targets["families"]
                        else ""
                    ),
                    families=FAMILIES_FILE,
                )
                if self.hard_first and self.targets["hard"]
                else ""
            ),
        },
    ]
    # head: the text of an answer cut off at the output limit
    nudges, head = 0, ""
    while True:
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        return await self.finish("Time is almost up.")
      # e009: a little before the final check would no longer fit, the harness
      # asks for the summary itself
      choice = "none" if self.anytime and await self.force_due(left) else "auto"
      turn_started = time.monotonic()
      try:
        reply = await self.complete(head=head, tool_choice=choice)
      except OutOfTime:
        return await self.finish(
            "Time is almost up, and the model is not answering."
        )
      # what it streamed is the answer if the summary call fails too
      except CutOff:
        return await self.finish("Time is almost up.")
      except openai.OpenAIError as exc:
        # retries spent, or a request the endpoint keeps refusing that remedy()
        # cannot fix: end with a summary rather than an error, because graders
        # read the final message
        await self.session.log(f"model call failed for good: {str(exc)[:300]}")
        return await self.finish("The model endpoint keeps failing.")
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        # A turn with neither (its output went to hidden reasoning, or a content
        # filter stopped it) is not sent back: endpoints refuse an assistant
        # message with null content and no tool calls.
        self.messages.append(reply.message())
      text = visible(head + reply.text)
      if text:
        self.session.final_message = text
        self.closing_note = ""  # e009: a summary written after a put-back
      if visible(reply.text) or reply.calls:
        self.overflows = 0
        self.normal_turns += 1
        if EFFORT_RECOVER and self.normal_turns >= RECOVER_TURNS:
          level = self.raise_effort()
          if level:
            self.normal_turns = 0
            await self.session.log(f"effort back to {level}")
      if (
          THINKING_FALLBACK
          and not reply.calls
          and reply.finish == "length"
          and not visible(reply.text)
          and self.overflows < MAX_OVERFLOWS
      ):
        self.overflows += 1
        self.normal_turns = 0
        level = self.lower_effort()
        await self.session.log(
            f"reasoning filled the {self.max_output}-token output limit"
            f" ({self.overflows} in a row); effort now"
            f" {level or self.effort.get('reasoning_effort', 'default')}"
        )
        self.messages.append({
            "role": "user",
            "content": OVERFLOW_NOTE.format(limit=self.max_output),
        })
        continue
      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          # cut off at the output limit: ask for the rest, and reset the
          # empty-turn count
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        if visible(reply.text) or nudges >= 2:
          if visible(reply.text) and await self.before_finishing():
            nudges, head = 0, ""  # a check found problems: fix them
            continue
          if self.anytime and not visible(reply.text):
            await self.settle()  # e009: ended by empty turns
          return (self.closing_note + text) if text else self.session.final_message
        nudges += 1  # only consecutive empty turns end the run
        self.messages.append({
            "role": "user",
            "content": (
                "Continue the task; when it is done, answer with "
                "your summary of the deliverables."
            ),
        })
        continue
      nudges, head = 0, ""
      for call, args in zip(reply.calls.values(), arguments):
        result = (
            await self.run_tool(call["name"], args)
            if isinstance(args, dict)
            else args
        )
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit; write"
              " large files in parts."
          )
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      self.longest_turn = max(
          self.longest_turn, time.monotonic() - turn_started
      )
      left = self.session.time_left()
      if left is not None:
        self.messages[-1]["content"] += f"\n[{int(left // 60)} minutes left]"
      if (
          DELIVERABLE_CHECK
          and not self.reminded
          and left is not None
          and self.total_time
          and self.total_time - left > self.early_after()
      ):
        self.reminded = True
        problems = await self.deliverable_problems()
        if problems:
          await self.session.log(f"deliverables: early reminder {problems[:200]}")
          self.messages[-1]["content"] += "\n" + EARLY_REMINDER.format(
              problems=problems
          )
      if self.g_first and await self.early_check_due(left):
        await self.early_check()
      if self.anytime and not self.finalized:
        await self.finish_phase()
      if self.prompt_tokens > self.compact_at():
        await self.compact()

  async def finish(self, why: str) -> str:
    """Prompts the model for a final summary without tools when time is up.

    Args:
      why: Reason string prepended to the wrap-up prompt.

    Returns:
      The final summary text, falling back to `self.session.final_message`.
    """
    put_back = await self.settle() if self.anytime else None
    if put_back:  # e009: the summary is of the version in place
      why += " " + PUT_BACK_NOTE.format(**put_back)
    self.messages.append({
        "role": "user",
        "content": (
            f"{why} Stop working now and answer with your final "
            "summary: what you delivered, where, and the key results."
        ),
    })
    left = self.session.time_left()
    # the summary call gets taskbridge.time_share(left, 30) seconds, and at
    # least 5
    reserve = (
        0 if left is None else left - max(5, taskbridge.time_share(left, 30))
    )
    try:
      text = visible(
          (
              await self.complete(tool_choice="none", reserve=reserve, head="")
          ).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime):
      text = ""
    return text or self.session.final_message

  def early_after(self) -> float:
    """The task's time after which the early reminder comes: EARLY_SHARE of
    it, and with v8 rule 6 never later than EARLY_PACKAGE_SEC."""
    after = EARLY_SHARE * (self.total_time or 0)
    return min(after, EARLY_PACKAGE_SEC) if EARLY_PACKAGE else after

  async def answer_review(self) -> bool:
    """v8 rule 5: once, when the summary comes with more than REVIEW_SHARE of
    the task's time left, asks for one review pass.

    Returns:
      `True` if the review was asked for.
    """
    if not ANSWER_REVIEW or self.reviewed or self.forced:
      return False
    left = self.session.time_left()
    if left is None or not self.total_time:
      return False
    if left <= REVIEW_SHARE * self.total_time + self.finish_margin:
      return False
    self.reviewed = True
    self.unsaved_asked = False  # the review's changes are to be saved
    await self.session.log(f"review: asked for, {int(left // 60)} min left")
    self.messages.append({
        "role": "user",
        "content": ANSWER_REVIEW_REQUEST.format(minutes=int(left // 60)),
    })
    return True

  async def before_finishing(self) -> bool:
    """Runs the checks due when the model answers with its summary.

    Returns:
      `True` if one found problems; they are then in the conversation to fix.
    """
    if DELIVERABLE_CHECK and await self.repair_deliverables():
      return True
    if await self.answer_review():
      return True
    if self.gate and await self.gate_before_finishing():
      return True
    if self.anytime and await self.versions_before_finishing():
      return True
    return CONSTRAINT_REGISTER and await self.check()

  # e009: the saved versions of the deliverables, and the finish phase

  def deliverable_paths(self) -> list[str]:
    """The recorded deliverables' container paths for the versions: normalised,
    sorted, each once, none inside another (the folder's copy covers it), and
    never the root, the working directory or a folder above it, nor a path
    that holds the versions' own copies."""
    workdir = posixpath.normpath(self.session.workdir)
    found = set()
    for c in self.register:
      if c.get("kind") != "deliverable" or not c.get("path"):
        continue
      path = posixpath.normpath(self.path(str(c["path"])))
      if (
          path == "/"
          or path == workdir
          or workdir.startswith(path + "/")
          or path == VERSIONS_DIR
          or path.startswith(VERSIONS_DIR + "/")
          or VERSIONS_DIR.startswith(path + "/")
      ):
        continue
      found.add(path)
    ordered = sorted(found)
    return [
        p for p in ordered if not any(p.startswith(q + "/") for q in ordered)
    ]

  def versions_text(self) -> str:
    """The saved versions in one line, for the notes and compaction."""
    marks = {"PASS": ", checked", "FAIL": ", failed the check", "": ""}
    return ", ".join(
        f"v{v['n']}{objective_text(v)}{marks[v['verdict']]}"
        + (
            (", hard check passed" if v["gate"] else ", hard check not passed")
            if "gate" in v
            else ""
        )
        for v in self.versions
    )

  def gate_passed(self, version: dict[str, Any]) -> bool:
    """e010: whether its hard check passed in full, with as many hard
    constraints recorded as now (a register that grew makes it stale)."""
    hard = sum(1 for c in self.register if c.get("kind") in ("hard", ""))
    return bool(version.get("gate")) and version.get("gate_recorded", 0) >= hard

  def good_version(self) -> dict[str, Any] | None:
    """The last saved version that no check failed; with the hard gate (e010),
    the last one its hard check passes in full; while none does, the one with
    the fewest problems among those its script ran on (the later on a tie);
    while the script has run on none, the last one."""
    usable = [
        v for v in self.versions if v["verdict"] != "FAIL" and v["archive"]
    ]
    if not usable:
      return None
    if self.gate:
      passing = [v for v in usable if self.gate_passed(v)]
      if passing:
        return passing[-1]
      ranked = [v for v in usable if v.get("gate_ranked")]
      if ranked:
        return min(reversed(ranked), key=lambda v: v.get("gate_problems", 0))
    return usable[-1]

  def target(self) -> dict[str, Any] | None:
    """The version the deliverables are to be: the one they were last set to
    (the model may go back to an earlier one on purpose), unless a check
    failed it, or (e010) the hard gate prefers another; then the last good
    one."""
    good = self.good_version()
    base = self.base
    if base and base["verdict"] != "FAIL" and base["archive"]:
      if (
          not self.gate
          or not good
          or self.gate_passed(base)
          or (
              not self.gate_passed(good)
              and (
                  not good.get("gate_ranked")
                  or (
                      base.get("gate_ranked")
                      and base["gate_problems"] <= good["gate_problems"]
                  )
              )
          )
      ):
        return base
    return good

  async def versions_exec(
      self,
      mode: str,
      paths: list[str],
      archive: str = "",
      prune: list[str] | None = None,
  ) -> dict[str, Any] | None:
    """Runs VERSION_SCRIPT in the task container (no model call).

    Returns:
      Its report (`fingerprint`, and `error` when a copy was refused), or
      `None` when it could not run.
    """
    args = {
        "mode": mode, "paths": paths, "archive": archive,
        "max_bytes": MAX_VERSION_BYTES, "prune": prune or [],
    }
    command = (
        f"python3 - {shlex.quote(json.dumps(args))} <<'PLE_VERSIONS'\n"
        f"{VERSION_SCRIPT}\nPLE_VERSIONS"
    )
    try:
      result = await self.session.exec(command, 120)
      report = json.loads(result["output"].strip().splitlines()[-1])
      if not isinstance(report, dict) or "fingerprint" not in report:
        raise ValueError(f"no fingerprint in {str(report)[:100]}")
      return report
    except (taskbridge.TaskError, ValueError, IndexError, KeyError,
            TypeError) as exc:
      await self.session.log(f"versions: {mode} failed ({str(exc)[:200]})")
      return None

  async def fingerprint(self, paths: list[str]) -> str | None:
    """The deliverables' fingerprint now, or `None` when it cannot be taken."""
    report = await self.versions_exec("fingerprint", paths)
    return report["fingerprint"] if report else None

  async def keep_version(
      self, paths: list[str], note: str, objective: str, verdict: str
  ) -> dict[str, Any] | str:
    """Copies the deliverables as the next version.

    Returns:
      The new version, or why none was kept.
    """
    # e010: the version's own hard check, before the copy (the script must not
    # change the deliverables, but if it does, the copy holds what it left)
    gate = await self.hard_check() if self.gate else None
    archive = f"{VERSIONS_DIR}/v{len(self.versions) + 1}.tar"
    # the disk: besides the new copy, keep only the last good and the last
    # checked version's
    keep = [self.good_version()] + [
        next((v for v in reversed(self.versions)
              if v["verdict"] == "PASS" and v["archive"]), None)
    ]
    prune = [
        v for v in self.versions
        if v["archive"] and not any(v is k for k in keep)
    ]
    report = await self.versions_exec(
        "save", paths, archive, [v["archive"] for v in prune]
    )
    if report is None:
      return "the copy could not be made"
    if report.get("error"):
      return str(report["error"])
    for v in prune:
      v["archive"] = ""
    version = {
        "n": len(self.versions) + 1, "paths": paths,
        "fingerprint": report["fingerprint"], "archive": archive,
        "objective": str(objective or "").strip()[:80],
        "note": str(note or "").strip()[:200], "verdict": verdict,
    }
    if gate is not None:
      version.update(
          gate=gate["ok"], gate_ranked=gate["ranked"],
          gate_problems=gate["score"], gate_recorded=gate["recorded"],
      )
      if self.hard_first:
        version["gate_inputs"] = await self.gate_inputs()
    self.versions.append(version)
    self.base = version
    await self.session.log(
        f"versions: v{version['n']} saved{objective_text(version)}"
        + (" (checked)" if verdict == "PASS" else "")
        + (
            f"; gate {'PASS' if version['gate'] else 'not passed'}:"
            f" {self.gate_text(self.last_gate)}"
            if self.gate and self.last_gate
            else ""
        )
    )
    return version

  async def save_version(
      self, note: str = "", objective: str = "", **_: Any
  ) -> str:
    """The save_version tool: the deliverables become the next version."""
    paths = self.deliverable_paths()
    if not paths:
      return (
          "Not saved: no deliverable is recorded yet. Record each with"
          " record_constraints (kind deliverable, with its path): a version is"
          " a copy of them."
      )
    problems = await self.deliverable_problems()
    if problems is None:
      return "Not saved: the deliverables could not be checked."
    if problems:
      return (
          "Not saved: a version must be complete, and these deliverables are"
          f" not:\n{problems}"
      )
    if self.versions:
      current = await self.fingerprint(paths)
      same = next(
          (v for v in reversed(self.versions)
           if v["paths"] == paths and v["fingerprint"] == current),
          None,
      )
      if same:
        self.base = same
        if not self.gate:
          return (
              f"Already saved: your deliverables are version {same['n']}"
              f"{objective_text(same)}."
          )
        # the check script, the family map or the lint exceptions may have
        # changed: then the version's hard check is taken again
        stamp = await self.gate_inputs()
        if stamp is not None and stamp == same.get("gate_inputs"):
          return (
              f"Already saved: your deliverables are version {same['n']}"
              f"{objective_text(same)}, and nothing the hard check reads has"
              " changed since it was checked."
          )
        gate = await self.hard_check()
        same["gate_inputs"] = stamp
        if gate["ok"] or not same.get("gate"):  # a recheck never downgrades
          same.update(
              gate=gate["ok"], gate_ranked=gate["ranked"],
              gate_problems=gate["score"], gate_recorded=gate["recorded"],
          )
        await self.session.log(
            f"versions: v{same['n']} checked again; gate"
            f" {'PASS' if gate['ok'] else 'not passed'}: {self.gate_text(gate)}"
        )
        return (
            f"Already saved: your deliverables are version {same['n']}"
            f"{objective_text(same)}. Hard check ({self.gate_script()}) taken"
            f" again: {self.gate_text(gate)}."
            + (
                " Every hard constraint passes: this is a good version."
                if gate["ok"]
                else " It is not a good version until the check passes in"
                " full:\n" + "\n".join(gate["problems"][:GATE_PROBLEMS])
            )
            + self.notes_text(gate)
        )
    version = await self.keep_version(paths, note, objective, "")
    if isinstance(version, str):
      return f"Not saved: {version}."
    gate = ""
    if self.gate and self.last_gate:
      gate = (
          f" Hard check ({self.gate_script()}): {self.gate_text(self.last_gate)}."
          + (
              " Every hard constraint passes: this is a good version."
              if version.get("gate")
              else " It is not a good version until the check passes in full:"
              "\n" + "\n".join(self.last_gate["problems"][:GATE_PROBLEMS])
          )
          + self.notes_text(self.last_gate)
      )
    return (
        f"Version {version['n']} saved{objective_text(version)}.{gate} The graded"
        " files are always a saved version: deliverables that differ from your"
        " last good saved version at the end are put back to it. Save each"
        " further improvement once it is complete and checked. Saved versions:"
        f" {self.versions_text()}."
    )

  async def restore_version(self, version: Any = None, **_: Any) -> str:
    """The restore_version tool: puts a saved version back in place."""
    if not self.versions:
      return "There is no saved version yet."
    if version in (None, ""):
      target = self.target() or self.versions[-1]
    else:
      try:
        number = int(version)
      except (TypeError, ValueError):
        return f"error: version must be a number, not {version!r}"
      target = next((v for v in self.versions if v["n"] == number), None)
      if target is None:
        return f"There is no version {number}. Saved: {self.versions_text()}."
      if not target["archive"]:
        return (
            f"Version {number}'s copy was deleted to keep the disk free (only"
            " the newest, the last good and the last checked versions are"
            f" kept). Saved: {self.versions_text()}."
        )
    if not await self.put_back(target):
      return "error: the version could not be put back"
    return (
        f"Version {target['n']}{objective_text(target)} is back in place."
        f" Saved versions: {self.versions_text()}."
    )

  async def put_back(self, version: dict[str, Any]) -> bool:
    """Puts `version` back in place of the deliverables."""
    report = await self.versions_exec(
        "restore", version["paths"], version["archive"]
    )
    if not report or report["fingerprint"] != version["fingerprint"]:
      await self.session.log(f"versions: v{version['n']} could not be put back")
      return False
    self.base = version
    await self.session.log(f"versions: v{version['n']} put back")
    return True

  async def note_verdict(self, passed: bool) -> None:
    """Marks the saved version a check just reviewed with its verdict; a PASS
    on deliverables not saved yet saves them as a checked version."""
    if not self.anytime:
      return
    paths = self.deliverable_paths()
    current = await self.fingerprint(paths) if paths else None
    if current is None:
      return
    match = next(
        (v for v in reversed(self.versions)
         if v["paths"] == paths and v["fingerprint"] == current),
        None,
    )
    if match:
      match["verdict"] = "PASS" if passed else "FAIL"
      self.base = match
      await self.session.log(
          f"versions: v{match['n']} {'passed' if passed else 'failed'} the check"
      )
    elif passed and await self.deliverable_problems() == "":
      await self.keep_version(
          paths, "passed the independent check", "", "PASS"
      )

  async def settle(self) -> dict[str, str] | None:
    """Puts the target version back if the deliverables are not it (later
    changes that were not saved, or a version a check failed).

    Returns:
      What the notes say about it (`n`, `objective`, `why`), or `None` when
      nothing was put back.
    """
    good = self.target()
    if good is None:
      return None
    current = await self.fingerprint(good["paths"])
    if current is None or current == good["fingerprint"]:
      return None
    failed = any(
        v["verdict"] == "FAIL" and v["paths"] == good["paths"]
        and v["fingerprint"] == current
        for v in self.versions
    )
    if not await self.put_back(good):
      return None
    put_back = {
        "n": str(good["n"]), "objective": objective_text(good),
        "why": "failed the independent check" if failed else "were not saved",
    }
    # until the model summarises the version in place, the final message says
    # which one it is (it is sent as it stands if the task ends first)
    self.closing_note = CLOSING_NOTE.format(**put_back)
    earlier = re.sub(
        r"^\[Note: the deliverables are saved version .*?\]\n\n", "",
        self.session.final_message, flags=re.S,
    )
    self.session.final_message = self.closing_note + earlier
    return put_back

  async def versions_before_finishing(self) -> bool:
    """At the finish gate: changes after the last saved version are to be
    saved or put back (asked once); still unsaved, or failed by a check, the
    last good version goes back and the model summarises it; and an answer
    with much time left before the finish phase gets one "keep improving".

    Returns:
      `True` if the model has something to do first.
    """
    if not self.versions:
      return False
    left = self.session.time_left()
    if left is not None and left < self.finish_margin + REPAIR_MIN_SEC:
      await self.settle()  # no time to ask: the version goes back all the same
      return False
    last = self.base or self.versions[-1]
    if not self.unsaved_asked and await self.unsaved(last):
      self.unsaved_asked = True
      await self.session.log(
          f"versions: changes after v{last['n']}: asked to save or put back"
      )
      self.messages.append({
          "role": "user",
          "content": UNSAVED_REQUEST.format(
              n=last["n"], objective=objective_text(last)
          ),
      })
      return True
    put_back = await self.settle()
    if put_back:
      self.messages.append(
          {"role": "user", "content": PUT_BACK_NOTE.format(**put_back)}
      )
      return True
    good = self.target()
    if (
        not self.improve_asked
        and good
        and left is not None
        and self.total_time
        and any(c.get("kind") == "objective" for c in self.register)
        and left - self.finalize_at() > IMPROVE_MIN_SEC
    ):
      self.improve_asked = True
      minutes = int((left - self.finalize_at()) // 60)
      await self.session.log(
          f"versions: an answer {minutes} minutes before the finish phase:"
          " asked to keep improving"
      )
      self.messages.append({
          "role": "user",
          "content": IMPROVE_REQUEST.format(
              minutes=minutes, n=good["n"], objective=objective_text(good)
          ),
      })
      return True
    return False

  async def unsaved(self, last: dict[str, Any]) -> bool:
    """Whether the deliverables differ from `last`, the version they were last
    set to (other paths, or other contents)."""
    if self.deliverable_paths() != last["paths"]:
      return True
    current = await self.fingerprint(last["paths"])
    return current is not None and current != last["fingerprint"]

  def check_need(self) -> float:
    """The time the final check needs left to start: CHECK_SHARE of the task,
    CHECK_MIN_SEC, or the longest check so far plus the time to fix."""
    if not CONSTRAINT_REGISTER:
      return 0.0
    return max(
        CHECK_SHARE * (self.total_time or 0),
        CHECK_MIN_SEC,
        self.check_seconds + FIX_RESERVE_SEC,
    )

  def finalize_at(self) -> float:
    """The time left at which the finish phase starts: a share of the task,
    and at least a wrap-up before the forced summary."""
    total = self.total_time or 0
    return max(
        FINALIZE_SHARE * total,
        self.force_at() + min(WRAP_UP_SEC, 0.05 * total),
    )

  def force_at(self) -> float:
    """The time left at which the harness asks for the summary itself: what
    the final check needs, plus the longest turn so far (the request is made
    only between turns)."""
    return self.check_need() + max(FORCE_MARGIN_SEC, self.longest_turn)

  async def finish_phase(self) -> None:
    """Once the time left falls to finalize_at(), tells the model to stop
    optimising and finish (in the last tool result)."""
    left = self.session.time_left()
    if (
        left is None
        or (self.total_time or 0) < FINISH_PHASE_MIN_TASK_SEC
        or left >= self.finalize_at()
    ):
      return
    self.finalized = True
    await self.session.log(
        f"versions: finish phase, {int(left // 60)} minutes left"
    )
    self.messages[-1]["content"] += "\n" + FINALIZE_NOTE.format(
        minutes=int(left // 60), versions=self.versions_text() or "none yet"
    )

  async def force_due(self, left: float | None) -> bool:
    """Whether the harness asks for the summary itself now: once, after the
    finish phase's note and before the final check has run, when the time left
    falls to force_at(). The target version goes back first."""
    if (
        self.forced
        or not self.finalized
        or self.check_rounds
        or left is None
        or left >= self.force_at()
    ):
      return False
    self.forced = True
    put_back = await self.settle()
    good = self.target()
    if put_back:
      state = PUT_BACK_STATE.format(**put_back)
    elif good:
      state = f"Your deliverables are version {good['n']}{objective_text(good)}. "
    else:
      state = ""
    await self.session.log(
        "versions: summary asked for (the final check needs the rest of the"
        " time)"
    )
    note = FORCE_NOTE.format(state=state)
    last = self.messages[-1]
    if last.get("role") in ("tool", "user") and isinstance(
        last.get("content"), str
    ):
      last["content"] += "\n" + note
    else:
      self.messages.append({"role": "user", "content": note})
    return True

  async def repair_deliverables(self) -> bool:
    """Asks for a repair when a deliverable is missing or does not open."""
    if self.repair_rounds >= MAX_REPAIR_ROUNDS:
      return False
    left = self.session.time_left()
    if left is not None and left < self.finish_margin + REPAIR_MIN_SEC:
      return False
    problems = await self.deliverable_problems()
    if not problems:
      return False
    self.repair_rounds += 1
    await self.session.log(
        f"deliverables: repair {self.repair_rounds}: {problems[:300]}"
    )
    self.messages.append(
        {"role": "user", "content": REPAIR_REQUEST.format(problems=problems)}
    )
    return True

  async def deliverable_problems(self) -> str | None:
    """Checks the recorded deliverables in the task container (no model call).

    Returns:
      The problems, one per line; `""` when there are none; `None` when the
      check could not run (no python3 in the container, an error).
    """
    paths = [
        self.path(c["path"])
        for c in self.register
        if c.get("kind") == "deliverable" and c.get("path")
    ]
    report = await self.file_check(paths)
    if report is None:
      return None
    lines = [
        f"- {c['path']}: {c['problem']}"
        for c in report["checked"]
        if c["problem"]
    ]
    if not paths and not report.get("changed"):
      lines.append(
          f"- No file under {self.session.workdir} has been written yet."
      )
    return "\n".join(lines)

  async def file_check(self, paths: list[str]) -> dict[str, Any] | None:
    """Runs DELIVERABLE_SCRIPT on `paths` in the task container (no model call).

    Args:
      paths: Absolute paths of the files or folders to check.

    Returns:
      Its report, `{"checked": [{"path": ..., "problem": ...}], "changed": n}`
      (a problem is `""` when there is none), or `None` when the check could
      not run (no python3 in the container, an error).
    """
    args = {
        "paths": paths,
        "root": self.session.workdir,
        "since": self.started - 5,
    }
    command = (
        f"python3 - {shlex.quote(json.dumps(args))} <<'PLE_DELIVERABLES'\n"
        f"{DELIVERABLE_SCRIPT}\nPLE_DELIVERABLES"
    )
    try:
      result = await self.session.exec(command, 60)
      report = json.loads(result["output"].strip().splitlines()[-1])
      report["checked"] = list(report["checked"])
    except (taskbridge.TaskError, ValueError, IndexError, KeyError,
            TypeError) as exc:
      await self.session.log(f"deliverables: check failed ({exc})")
      return None
    return report

  async def early_check_due(self, left: float | None) -> bool:
    """G first: whether the mid-task check is due now (it runs once).

    Due when the recorded deliverables exist and open, and a baseline is
    recorded or EARLY_CHECK_SHARE of the time has passed, while time is left
    for it, for fixing what it finds and for the final check. The look at the
    files costs no model call and runs at most every EARLY_CHECK_POLL_SEC.
    """
    if self.early_checked or left is None or not self.total_time:
      return False
    if left < self.early_reserve() + CHECK_MIN_SEC:
      self.early_checked = True  # too late for it: the final check remains
      return False
    baseline = any(c.get("kind") == "baseline" for c in self.register)
    if not baseline and left > (1 - EARLY_CHECK_SHARE) * self.total_time:
      return False
    if not any(
        c.get("kind") == "deliverable" and c.get("path") for c in self.register
    ):
      return False
    if time.time() - self.early_polled < EARLY_CHECK_POLL_SEC:
      return False
    self.early_polled = time.time()
    return await self.deliverable_problems() == ""

  def early_reserve(self) -> float:
    """The time the mid-task check leaves: for the final check, and for fixing
    what it finds. It starts only with CHECK_MIN_SEC more than this."""
    return (
        max(CHECK_SHARE * (self.total_time or 0), CHECK_MIN_SEC)
        + EARLY_CHECK_FIX_SEC
    )

  async def early_check(self) -> None:
    """G first: one independent check in mid-task, so that the model fixes
    what it confirms before optimising further. Its points go into the last
    tool result, with the time left after it."""
    self.early_checked = True
    if self.gate:  # e010: the checker sees the engineer's own check as it is now
      gate = await self.hard_check()
      await self.session.log(f"gate: mid-task, {self.gate_text(gate)}")
    started = time.monotonic()
    report, turns, forced = await self.checker_report(
        EARLY_SUMMARY, margin=self.early_reserve()
    )
    self.check_seconds = max(self.check_seconds, time.monotonic() - started)
    issues = None if report is None else self.verdict(report)
    detail = self.check_detail(report, turns, forced)
    if issues is None:
      await self.session.log(f"early check: no verdict{detail}")
      return
    if issues:
      await self.session.log(f"early check: FAIL{detail} {issues[:300]}")
      await self.note_verdict(False)
      note = EARLY_FIX_NOTE.format(issues=issues)
      if self.anytime:
        note = note[:-1] + SAVE_HINT + "]"
    else:
      await self.session.log(f"early check: PASS{detail}")
      if not (self.gate and forced):  # e010: a verdict it was made to give proves nothing
        await self.note_verdict(True)
      after = report[list(VERDICT_RE.finditer(report))[-1].end():].strip()
      note = EARLY_PASS_NOTE.format(
          points=f" What it could not verify:\n{clip(after, 3000)}" if after else ""
      )
      if self.gate and (after or forced):
        note = note[:-1] + (
            " An unverified hard constraint is not shown to hold: settle each"
            f" point by computation, with its line in {self.gate_script()}.]"
        )
    left = self.session.time_left()
    if left is not None:  # the check took time: the note before it is stale
      note += f"\n[{int(left // 60)} minutes left]"
    self.messages[-1]["content"] += "\n" + note

  async def check(self) -> bool:
    """Has an independent checker review the deliverables before finishing.

    Returns:
      `True` if it found problems; they are then in the conversation to fix.
    """
    if self.check_rounds >= MAX_CHECK_ROUNDS:
      return False
    left = self.session.time_left()
    need = max(CHECK_SHARE * (self.total_time or 0), CHECK_MIN_SEC)
    if self.forced:  # e009: the summary was asked for so that this check fits
      need = min(need, CHECK_MIN_SEC + FIX_RESERVE_SEC)
    if left is not None and left < need:
      await self.session.log("check: skipped, too little time left")
      return False
    self.check_rounds += 1
    started = time.monotonic()
    report, turns, forced = await self.checker_report()
    self.check_seconds = max(self.check_seconds, time.monotonic() - started)
    issues = None if report is None else self.verdict(report)
    # e005: the checker's confirmed and unverified points and its turns, for
    # the log
    detail = self.check_detail(report, turns, forced) if self.secure else ""
    if issues is None:
      await self.session.log(f"check: no verdict, the summary stands{detail}")
      return False
    if not issues:
      await self.session.log(f"check {self.check_rounds}: PASS{detail}")
      if not (self.gate and forced):  # e010: a verdict it was made to give proves nothing
        await self.note_verdict(True)
      return self.gate and self.send_unverified(report, forced)
    await self.session.log(
        f"check {self.check_rounds}: FAIL{detail} {issues[:300]}"
    )
    await self.note_verdict(False)
    self.unsaved_asked = False  # e009: the fix is to be saved, asked again
    request = SECURE_FIX_REQUEST if self.secure else FIX_REQUEST
    self.messages.append({
        "role": "user",
        "content": request.format(issues=issues)
        + (SAVE_HINT if self.anytime else ""),
    })
    return True

  async def checker_report(
      self, summary: str | None = None, margin: float = 0.0
  ) -> tuple[str | None, int, bool]:
    """Runs the checker in a fresh conversation with read-only tools.

    Args:
      summary: What the checker gets as the engineer's summary; the final
        message when `None`.
      margin: Time the checker leaves at least (the mid-task check's reserve).

    Returns:
      The checker's final answer, or `None` without one (no time, or the model
      failing); the turns it took; whether it ran out of turns, so that its
      verdict was asked for.
    """
    checker = Agent(self.session)
    readers = ("bash", "read_file")
    checker.tools = [t for t in TOOLS if t["function"]["name"] in readers]
    for setting in (  # what this agent learned about the endpoint
        "effort", "token_limit", "responses", "output_ceiling", "max_output",
        "context_window",
    ):
      setattr(checker, setting, getattr(self, setting))
    checker.finish_margin = max(
        self.finish_margin
        + (FIX_RESERVE_SEC if self.session.time_left() is not None else 0),
        margin,
    )
    checker.messages = [
        {
            "role": "system",
            "content": self.checker_brief().format(
                workdir=self.session.workdir, steps=CHECK_STEPS
            )
            + (G_FIRST_CHECK_NOTE if self.g_first else "")
            + self.v5_check_note(),
        },
        {
            "role": "user",
            "content": CHECK_REQUEST.format(
                instruction=self.session.instruction,
                register=self.register_text() or NO_REGISTER,
                summary=summary or self.session.final_message,
            )
            + (
                GATE_CHECK_NOTE.format(
                    script=self.gate_script(), output=self.last_gate["output"]
                )
                if self.gate and self.last_gate and self.last_gate["output"]
                else ""
            ),
        },
    ]
    inspected = asked = False  # e007: a verdict needs a look at the files
    for step in range(CHECK_STEPS + 1):
      left = self.session.time_left()
      if left is not None and left < checker.finish_margin:
        return None, step, False
      if step == CHECK_STEPS:  # out of steps: ask for the verdict
        checker.messages.append(
            {"role": "user", "content": "Stop checking and give your verdict."}
        )
      try:
        reply = await checker.complete(
            tool_choice="none" if step == CHECK_STEPS else "auto"
        )
      except (CutOff, OutOfTime, openai.OpenAIError) as exc:
        await self.session.log(f"check: model call failed ({str(exc)[:200]})")
        return None, step, False
      if reply.text or reply.calls:
        checker.messages.append(reply.message())
      if not reply.calls:
        if (
            self.g_first
            and not inspected
            and not asked
            and visible(reply.text)
            and step < CHECK_STEPS
        ):
          asked = True
          checker.messages.append({"role": "user", "content": INSPECT_FIRST})
          continue
        return visible(reply.text), step + 1, step == CHECK_STEPS
      inspected = True
      for call in reply.calls.values():
        args = parse_arguments(call)
        if call["name"] not in readers:
          result = "error: the checker can only read files (bash, read_file)"
        elif isinstance(args, dict):
          result = clip(
              await checker.run_tool(call["name"], args), CHECK_RESULT_CHARS
          )
        else:
          result = args
        checker.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
    return None, CHECK_STEPS + 1, True  # it called tools even when asked not to

  @staticmethod
  def verdict(text: str) -> str | None:
    """`""` for VERDICT: PASS, the problems for FAIL, `None` without one."""
    found = list(VERDICT_RE.finditer(text))
    if not found:
      return None
    if found[-1].group(1).upper() == "PASS":
      return ""
    return text[found[-1].end():].strip() or text[: found[-1].start()].strip()

  @staticmethod
  def check_detail(report: str | None, turns: int, forced: bool) -> str:
    """For the log: the points after the verdict marked CONFIRMED or UNVERIFIED,
    the checker's turns, and whether it ran out of them."""
    parts = []
    if report:
      found = list(VERDICT_RE.finditer(report))
      tail = report[found[-1].end():] if found else report
      marks = [m.group(1) for m in POINT_RE.finditer(tail)]
      if marks:
        parts.append(
            f"{marks.count('CONFIRMED')} confirmed,"
            f" {marks.count('UNVERIFIED')} unverified"
        )
    parts.append(
        f"{turns} turn{'' if turns == 1 else 's'}"
        + (", verdict forced" if forced else "")
    )
    return f" ({'; '.join(parts)})"

  # e010: the hard gate

  @staticmethod
  def gate_script() -> str:
    """The model's hard-constraint check script, in the task container."""
    return f"{GATE_DIR}/hard_check.py"

  async def sweep(self) -> str:
    """Sweeps the task's files once for sentences that may state requirements
    (SWEEP_SCRIPT, no model call).

    Returns:
      The note for the end of the task's message, or `""` without one.
    """
    workdir = posixpath.normpath(self.session.workdir)
    if workdir == "/":
      await self.session.log("gate: no sweep (the working directory is /)")
      return ""
    args = {
        "root": workdir, "out": f"{GATE_DIR}/requirements.txt",
        "show": SWEEP_SHOW_CHARS,
    }
    if self.hard_first:
      args["corpus"] = f"{GATE_DIR}/corpus.json"
      if DELIVERABLE_LINT:
        args["templates"] = f"{GATE_DIR}/templates"
    limit = SWEEP_SEC
    if self.total_time:
      limit = min(limit, max(30, int(SWEEP_SHARE * self.total_time)))
    args["budget_sec"] = max(10, limit - 20)  # the rest: writing the file, the reply
    command = (
        f"python3 - {shlex.quote(json.dumps(args))} <<'PLE_SWEEP'\n"
        f"{SWEEP_SCRIPT}\nPLE_SWEEP"
    )
    try:
      result = await self.session.exec(command, limit)
      report = json.loads(result["output"].strip().splitlines()[-1])
      found, head = int(report["found"]), str(report["head"])
    except (taskbridge.TaskError, ValueError, IndexError, KeyError,
            TypeError) as exc:
      await self.session.log(f"gate: sweep failed ({str(exc)[:200]})")
      return ""
    await self.session.log(
        f"gate: sweep, {found} sentences in {report.get('read')} files"
        + (f", not read: {report['unread']}"[:300] if report.get("unread") else "")
    )
    if not found:
      return ""
    unread = report.get("unread") or []
    return SWEEP_NOTE.format(
        found=found, read=report.get("read"), shown=report.get("shown"),
        requirements=args["out"], head=head,
        unread=(
            f" Not read (open them yourself): {', '.join(map(str, unread))}."
            if unread
            else ""
        ),
    )

  async def hard_check(self) -> dict[str, Any]:
    """Runs the model's check script in the task container (no model call).

    Returns:
      `ok` (every line PASS, none unchecked, every recorded hard constraint
      covered), the counts, the `problems` to send back and the `output`; also
      kept as `last_gate`.
    """
    hard = sum(1 for c in self.register if c.get("kind") in ("hard", ""))
    script = shlex.quote(self.gate_script())
    # it must read the deliverables: their names (or their folders') appear
    # in it, or its lines are not taken as a check of them
    names = sorted({
        posixpath.basename(posixpath.normpath(str(c["path"])))
        for c in self.register
        if c.get("kind") == "deliverable" and c.get("path")
    } - {"", ".", "/"})
    reads = (
        "if grep -qF "
        + " ".join(f"-e {shlex.quote(n)}" for n in names)
        + f" {script}; then :; else echo PLE_GATE_UNREAD; fi; "
        if names
        else ""
    )
    command = (
        f"if [ ! -f {script} ]; then echo PLE_GATE_MISSING; exit 3; fi; "
        f"{reads}python3 {script}"
    )
    # ranked: the script ran and printed HARD lines, so that its score (FAIL and
    # UNCHECKED lines, and recorded hard constraints without a line) compares
    # versions; skipped: no time left to run it
    gate = {
        "ok": False, "pass": 0, "fail": 0, "unchecked": 0, "covered": 0,
        "recorded": hard, "problems": [], "output": "", "ranked": False,
        "score": 0, "skipped": False,
    }
    cap = min(
        GATE_RUN_SEC, int(self.session.limits.get("exec_timeout_sec") or 600)
    )
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, int(left - self.finish_margin))
    if cap < GATE_MIN_RUN_SEC:
      gate["skipped"] = True
      gate["problems"].append("- no time left to run the script.")
      self.last_gate = gate
      return gate
    try:
      result = await self.session.exec(command, cap)
    except taskbridge.TaskError as exc:
      gate["problems"].append(f"- the script could not be run: {str(exc)[:300]}")
      self.last_gate = gate
      return gate
    output = result.get("output") or ""
    if "PLE_GATE_MISSING" in output:
      gate["problems"].append(
          f"- {self.gate_script()} does not exist yet: write it (one HARD line"
          " for each hard constraint in each case)."
      )
      self.last_gate = gate
      return gate
    lines = list(HARD_LINE_RE.finditer(output))
    fails = [m.group(0).strip() for m in lines if m.group(2).upper() == "FAIL"]
    unchecked = [m.group(0).strip() for m in UNCHECKED_LINE_RE.finditer(output)]
    names = {
        " ".join(m.group(1).split("|")[0].split()).lower() for m in lines
    }
    gate.update(
        **{"pass": len(lines) - len(fails), "fail": len(fails),
           "unchecked": len(unchecked), "covered": len(names)},
        output=clip(output, 6000),
    )
    problems = [f"- {line}" for line in fails + unchecked]
    unread = "PLE_GATE_UNREAD" in output
    if unread:
      problems.append(
          "- the script names none of the recorded deliverables: it must open"
          " them and compute each value from them, not print fixed lines."
      )
    if result.get("exit_code") or result.get("timed_out"):
      problems.append(
          f"- the script ended with exit code {result.get('exit_code')}"
          + (" (timed out)" if result.get("timed_out") else "")
          + f": {output.strip()[-1500:]}"
      )
    if not lines:
      problems.append("- the script printed no HARD line.")
    elif len(names) < hard:
      problems.append(
          f"- it has lines for {len(names)} constraints, but {hard} hard"
          " constraints are recorded: give each its line."
      )
    extra = 0
    if self.hard_first:
      first = await self.first_problems(names)
      first += self.enforced_problems(
          lines, output,
          optimum=OPTIMUM_REQUIRED
          and any(c.get("kind") == "objective" for c in self.register),
      )
      problems += first
      # e013: v5's findings are sent back but do not rank versions, so that a
      # larger register is never put back to a smaller one for its findings
      extra = max(
          0,
          len(first)
          - int(self.first_found.get("advisory") or 0)
          - len(self.v5_line_problems(lines, output)),
      )
      gate.update(self.first_found)
      if (
          OBJECTIVE_FROM_FILES
          and any(c.get("kind") == "objective" for c in self.register)
          and not OBJECTIVE_LINE_RE.search(output)
      ):
        gate["notes"] = list(gate.get("notes") or []) + [
            f"- {self.gate_script()} prints no OBJECTIVE line: compute the"
            " objective from the delivered files and print `OBJECTIVE | <name>"
            " | value=<from the files> | schedule=<the schedule's total>`."
        ]
    gate["problems"] = problems
    gate["ok"] = not problems
    crashed = bool(result.get("exit_code") or result.get("timed_out"))
    gate["ranked"] = bool(lines) and not crashed and not unread
    gate["score"] = (
        len(fails) + len(unchecked) + max(0, hard - len(names)) + extra
    )
    self.last_gate = gate
    return gate

  @staticmethod
  def gate_text(gate: dict[str, Any]) -> str:
    """One line on a hard check, for the log and the notes."""
    return (
        f"{gate['pass']} PASS, {gate['fail']} FAIL, {gate['unchecked']}"
        f" UNCHECKED, {gate['covered']} of {gate['recorded']} recorded hard"
        " constraints with a line"
        + (
            f"; families {gate['families']}"
            + (f" of {gate['target']}" if gate.get("target") else "")
            + f", register {gate['lint_rows']} rows, {gate['lint_wrong']}"
            " with findings"
            if "families" in gate
            else ""
        )
    )

  @staticmethod
  def enforced_problems(
      lines: list[Any], output: str, optimum: bool = False
  ) -> list[str]:
    """e011, read from the script's own lines (no model): at least one
    independent check (a balance or an example line, or a reasoned n/a), and
    PASS lines whose value is within the margin of their limit.

    Args:
      lines: the HARD_LINE_RE matches.
      output: the script's output.
      optimum: v8 rule 4: lines that say `optimum` keep the documents'
        tolerance, not the margin (only with an objective recorded).

    Returns:
      The problem lines.
    """
    problems = []
    name = lambda m: m.group(1).split("|")[0]  # pylint: disable=unnecessary-lambda-assignment
    physics = lambda m: PHYSICS_CHECKS and PHYSICS_RE.match(name(m))  # pylint: disable=unnecessary-lambda-assignment
    agreement = lambda m: REPORT_COMPUTED and AGREEMENT_RE.match(name(m))  # pylint: disable=unnecessary-lambda-assignment
    if lines and not INDEPENDENT_NA_RE.search(output) and not any(
        INDEPENDENT_RE.match(name(m)) or physics(m) for m in lines
    ):
      problems.append(
          "- no independent check: add a line `HARD | balance: <what> | ...`"
          " (a balance computed from the inputs themselves) or `HARD |"
          " example: <which> | ...` (an example with a known result,"
          " reproduced), or print `INDEPENDENT | n/a | <why none applies>`."
      )
    low, high = GATE_MAX_PCT / 100, GATE_MIN_PCT / 100
    for m in lines:
      if (
          m.group(2).upper() != "PASS"
          or EXACT_RE.search(m.group(0))
          or (optimum and OPTIMUM_RE.search(m.group(0)))  # v8 rule 4
          or INDEPENDENT_RE.match(m.group(1).split("|")[0])
          or physics(m)
          or agreement(m)
      ):
        continue  # a balance, example, physics or agreement line agrees by design
      value, limit = VALUE_RE.search(m.group(0)), LIMIT_RE.search(m.group(0))
      if not value or not limit:
        continue
      v, lim = float(value.group(1)), float(limit.group(1))
      if v <= 0 or lim <= 0:
        continue
      if low < v / lim < high:
        problems.append(
            f"- margin: {m.group(0).strip()[:200]}: the value is within"
            f" {round(100 - GATE_MAX_PCT)} % of its limit, so it is not a PASS"
            f" (at most {GATE_MAX_PCT} % of a maximum, at least"
            f" {GATE_MIN_PCT} % of a minimum; mark an exact value or a stated"
            " tolerance with `exact` or `tolerance` in the line)."
        )
    problems += Agent.v5_line_problems(lines, output)
    return problems[:GATE_PROBLEMS]

  @staticmethod
  def v5_line_problems(lines: list[Any], output: str) -> list[str]:
    """e013 (v5), from the script's own lines: V2's agreement lines (one at
    least, or a reasoned n/a; each within AGREE_PCT), V3's failing physics
    lines pointed back to the conventions, V9's objective against the cost
    schedule."""
    problems = []
    if REPORT_COMPUTED and lines:
      agree = [m for m in lines if AGREEMENT_RE.match(m.group(1).split("|")[0])]
      if not agree and not AGREEMENT_NA_RE.search(output):
        problems.append(
            "- no agreement line: for each reported quantity print `HARD |"
            " agreement: <quantity> | <case> | value=<reported> |"
            " limit=<computed> | PASS`, or `AGREEMENT | n/a | <why>` where"
            " nothing is reported."
        )
      for m in agree:
        value, limit = VALUE_RE.search(m.group(0)), LIMIT_RE.search(m.group(0))
        if not value or not limit:
          continue
        v, lim = float(value.group(1)), float(limit.group(1))
        if abs(v - lim) > AGREE_PCT / 100 * max(abs(lim), 1e-12):
          problems.append(
              f"- agreement: {m.group(0).strip()[:200]}: the reported value"
              f" differs from the computed one by more than {AGREE_PCT} %:"
              " report the computed value (safety goes into the design, not"
              " into the reported value)."
          )
    if PHYSICS_CHECKS:
      for m in lines:
        if m.group(2).upper() == "FAIL" and PHYSICS_RE.match(m.group(1).split("|")[0]):
          problems.append(
              f"- physics: {m.group(0).strip()[:200]}: a model error or a"
              " convention conflict: check the conventions"
              + (f" ({CONVENTIONS_FILE})" if CONVENTIONS else "")
              + " before you change the design."
          )
    if OBJECTIVE_FROM_FILES:
      for m in OBJECTIVE_LINE_RE.finditer(output):
        value, sched = VALUE_RE.search(m.group(0)), SCHEDULE_RE.search(m.group(0))
        if not value or not sched:
          continue
        v, sv = float(value.group(1)), float(sched.group(1))
        if abs(v - sv) > OBJECTIVE_PCT / 100 * max(abs(sv), 1e-12):
          problems.append(
              f"- objective: {m.group(0).strip()[:200]}: the objective from the"
              " delivered files and the cost schedule differ by more than"
              f" {OBJECTIVE_PCT} %: reconcile them (every priced item, the"
              " task's cost clause)."
          )
    return problems

  @staticmethod
  def notes_text(gate: dict[str, Any]) -> str:
    """e011's notes on a hard check (the family count): to act on, not a
    reason the version is refused."""
    notes = gate.get("notes") or []
    return ("\nAlso:\n" + "\n".join(notes)) if notes else ""

  async def gate_inputs(self) -> str | None:
    """When the gate's own inputs (check script, family map, lint
    exceptions) last changed, or None if that could not be read."""
    files = " ".join(
        shlex.quote(f)
        for f in (self.gate_script(), FAMILIES_FILE, LINT_OK_FILE,
                  CONVENTIONS_FILE, ASKS_FILE)
    )
    try:
      result = await self.session.exec(
          f"stat -c '%n %s %Y' {files} 2>/dev/null; true", 30
      )
    except taskbridge.TaskError:
      return None
    return (result.get("output") or "").strip()

  def hard_first_rules(self) -> str:
    """HARD_FIRST_RULES, with the task's own targets."""
    hard = self.targets["hard"]
    return HARD_FIRST_RULES.format(
        target=(
            f"The task's grading text states {hard} hard families: the map"
            f" needs at least {hard} lines, each a family of its own. "
            if hard
            else ""
        ),
        families=FAMILIES_FILE,
        script=self.gate_script(),
        lint_ok=LINT_OK_FILE,
        sources=SOURCES_RULE if REGISTER_SOURCES else "",
    )

  def v5_rules(self) -> str:
    """e013 (v5): the rules whose flags are on, in the order of the work."""
    script = self.gate_script()
    reading = (CONVENTIONS or GENEROUS_REGISTER or ROW_HYGIENE or CHECK_ROW_MAP or REGISTER_VALUES
               or ONE_REGISTER or MEMBER_INVENTORY)
    return (
        (V5_ORDER_RULE if reading else "")
        + (CONVENTIONS_RULE.format(conventions=CONVENTIONS_FILE) if CONVENTIONS else "")
        + (GENEROUS_REGISTER_RULE if GENEROUS_REGISTER else "")
        + (ROW_HYGIENE_RULE if ROW_HYGIENE else "")
        + (CHECK_ROW_MAP_RULE if CHECK_ROW_MAP else "")
        + (REGISTER_VALUES_RULE if REGISTER_VALUES else "")
        + (REPORT_COMPUTED_RULE.format(script=script, pct=AGREE_PCT) if REPORT_COMPUTED else "")
        + (PHYSICS_RULE if PHYSICS_CHECKS else "")
        + (DELIVERABLE_LINT_RULE if DELIVERABLE_LINT else "")
        + (EXPLICIT_ASKS_RULE.format(asks=ASKS_FILE) if EXPLICIT_ASKS else "")
        + (FINDINGS_RULE.format(findings=FINDINGS_FILE) if FINDINGS_SHEET else "")
        + (OBJECTIVE_RULE.format(script=script, pct=OBJECTIVE_PCT) if OBJECTIVE_FROM_FILES else "")
        # v8
        + (ONE_REGISTER_RULE if ONE_REGISTER else "")
        + (REPORT_BY_METHOD_RULE if REPORT_BY_METHOD else "")
        + (MEMBER_INVENTORY_RULE.format(inventory=INVENTORY_FILE) if MEMBER_INVENTORY else "")
        + (OPTIMUM_RULE.format(script=script) if OPTIMUM_REQUIRED else "")
        + (EARLY_PACKAGE_RULE if EARLY_PACKAGE else "")
    )

  def checker_brief(self) -> str:
    """The checker's system text; e016 (v7) swaps its third step for the
    checks it can settle exactly."""
    if not self.secure:
      return CHECKER
    if CHECKER_RETARGET:
      return SECURE_CHECKER.replace(CHECK_STEP3, CHECK_STEP3_RETARGET)
    return SECURE_CHECKER

  def v5_check_note(self) -> str:
    """e013 (v5): what the checker also looks at, for the rules that are on."""
    if not self.hard_first:
      return ""
    points = (
        ([V5_CHECK_NOTE["conventions"].format(file=CONVENTIONS_FILE)] if CONVENTIONS else [])
        + ([V5_CHECK_NOTE["reported"]] if REPORT_COMPUTED else [])
        + ([V5_CHECK_NOTE["physics"]] if PHYSICS_CHECKS else [])
        + ([V5_CHECK_NOTE["findings"].format(file=FINDINGS_FILE)] if FINDINGS_SHEET else [])
        + ([V5_CHECK_NOTE["method"]] if REPORT_BY_METHOD else [])
        + ([V5_CHECK_NOTE["inventory"].format(file=INVENTORY_FILE)] if MEMBER_INVENTORY else [])
    )
    return "\n\n" + "\n".join(f"- {x}" for x in points) if points else ""

  async def first_problems(self, names: set[str]) -> list[str]:
    """e011, beside the check script: the family map against the task's
    target and the HARD lines printed, and the lint of the register (no model
    call). Its numbers go into `last_gate` via the caller.

    Args:
      names: the constraint names of the HARD lines printed, lower case.

    Returns:
      The problem lines to send back.
    """
    paths = sorted({
        str(c["path"]) for c in self.register
        if c.get("kind") == "deliverable" and c.get("path")
    })
    args = {
        "root": posixpath.normpath(self.session.workdir), "paths": paths,
        "families": FAMILIES_FILE, "ok": LINT_OK_FILE,
        "cache": f"{GATE_DIR}/lint_cache",
        "corpus": f"{GATE_DIR}/corpus.json",
        # e013 (v5)
        "v5": {"hygiene": ROW_HYGIENE, "rowmap": CHECK_ROW_MAP,
               "uncited": GENEROUS_REGISTER, "values": REGISTER_VALUES},
        "conventions": CONVENTIONS_FILE if CONVENTIONS else "",
        "asks": ASKS_FILE if EXPLICIT_ASKS else "",
        "inventory": INVENTORY_FILE if MEMBER_INVENTORY else "",
        "findings": FINDINGS_FILE if FINDINGS_SHEET else "",
        "findings_share": FINDING_WORDS_SHARE,
        "templates": f"{GATE_DIR}/templates" if DELIVERABLE_LINT else "",
    }
    cap = min(
        LINT_SEC, int(self.session.limits.get("exec_timeout_sec") or 600)
    )
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, int(left - self.finish_margin))
    args["budget_sec"] = max(5, cap - 20)  # the rest: reading the families, the reply
    problems: list[str] = []
    found: dict[str, Any] = {}
    advisory = 0  # e013 (v5): findings sent to the model, not counted in a version's rank
    if cap >= GATE_MIN_RUN_SEC and args["root"] != "/":
      command = (
          f"python3 - {shlex.quote(json.dumps(args))} <<'PLE_LINT'\n"
          f"{LINT_SCRIPT}\nPLE_LINT"
      )
      try:
        result = await self.session.exec(command, cap)
        found = json.loads((result.get("output") or "").strip().splitlines()[-1])
      except (taskbridge.TaskError, ValueError, IndexError, TypeError) as exc:
        await self.session.log(f"hard first: lint failed ({str(exc)[:200]})")
    if not found:  # the lint did not run: nothing is known about the map or the register
      self.first_found = {"families": "?", "target": self.targets["hard"],
                          "lint_rows": "?", "lint_wrong": "?", "notes": []}
      return []
    families = found.get("families")
    target = self.targets["hard"]
    if target and found.get("ok_target"):
      await self.session.log(
          f"hard first: target {target} set aside by the model:"
          f" {str(found['ok_target'])[:200]}"
      )
      target = None
    notes: list[str] = []  # shown to the model, not a reason to refuse
    if families is None:
      if target:
        notes.append(
            f"- {FAMILIES_FILE} does not exist yet: map the task's {target}"
            " hard families, one FAMILY line each."
        )
      families = []
    else:
      if target and len(families) < target:
        notes.append(
            f"- {FAMILIES_FILE} maps {len(families)} families, and the task"
            f" states {target} hard families: find the missing"
            f" {target - len(families)}, area by area of the grading text,"
            " record them, check them and map them. (If the task's text"
            f" means another count, write `target :: <why>` to {LINT_OK_FILE}.)"
        )
      for fam in families:
        lines = [str(x).lower() for x in fam.get("lines") or []]
        known = [
            x for x in lines
            if any(" ".join(x.split()) in n or n in x for n in names)
        ]
        if not known:
          problems.append(
              f"- family '{fam.get('name')}': no HARD line the script prints"
              " is named for it."
          )
        if fam.get("missing"):
          problems.append(
              f"- family '{fam.get('name')}': no register row with "
              + "; ".join(map(str, fam["missing"][:3]))
          )
        for gap in fam.get("gaps") or []:  # e013 V6
          problems.append(f"- family '{fam.get('name')}': {gap}")
          advisory += 1
    register = [f"- register: {x}" for x in found.get("problems") or []][
        :LINT_PROBLEMS
    ]
    # e013: rows whose only findings are v5's hygiene are sent, not ranked
    core = found.get("wrong_core", found.get("wrong", 0))
    advisory += len(register) - min(len(register), int(core or 0))
    if register and GENEROUS_REGISTER:
      advisory += 1
      register.append(
          "- register: fix each row named above in place; do not delete a"
          " genuine row to clear a finding."
      )
    problems += register
    v5 = self.v5_problems(found, notes)
    problems += v5
    advisory += len(v5)
    v8 = self.v8_problems(found)
    problems += v8
    advisory += len(v8)
    self.first_found = {
        "families": len(families), "target": target,
        "lint_rows": found.get("rows", 0), "lint_wrong": found.get("wrong", 0),
        "notes": notes, "advisory": advisory,
    }
    return problems

  def v8_problems(self, found: dict[str, Any]) -> list[str]:
    """v8, from the lint's answer and the recorded register (no model call):
    rule 1, the recorded entries against the delivered register's rows; rule
    3, the member list and the counts.

    Args:
      found: the lint's answer.

    Returns:
      The problem lines.
    """
    problems = []
    rows = int(found.get("rows") or 0)
    entries = sum(
        1 for c in self.register if c.get("kind") not in ("deliverable", "baseline")
    )
    if (
        ONE_REGISTER
        and rows >= REGISTER_COVER_MIN_ROWS
        and entries < REGISTER_COVER_SHARE * rows
    ):
      problems.append(
          f"- register: you have recorded {entries} entries, the delivered"
          f" register has {rows} rows: they are one list. Record every"
          " delivered row with record_constraints (and deliver every recorded"
          " one), so that the check script and the checker see all of them."
      )
    if MEMBER_INVENTORY:
      inv = found.get("inventory")
      if not inv or not inv.get("members"):
        problems.append(
            f"- inventory: {INVENTORY_FILE} has no MEMBER line yet: list every"
            " member your analysis counts, `MEMBER | <id> | in | source: ... |"
            " test: ...` (`out` with the reason for one the documents'"
            " definition excludes), and each count, `COUNT | <what> |"
            " <source>: <n>; ... | used: <n> | choice: ...`."
        )
      else:
        for parts in inv["members"][:200]:
          state = parts[1].strip().lower() if len(parts) > 1 else ""
          has = lambda key: any(  # pylint: disable=cell-var-from-loop
              x.lower().startswith(key) and x.split(":", 1)[-1].strip()
              for x in parts[2:]
          )
          if state not in ("in", "out"):
            problems.append(
                f"- inventory: '{' | '.join(parts)[:120]}': say `in` or `out`."
            )
          elif state == "in" and not (has("source") and has("test")):
            problems.append(
                f"- inventory: '{parts[0][:80]}' needs `source:` and `test:`."
            )
          elif state == "out" and len(parts) < 3:
            problems.append(
                f"- inventory: '{parts[0][:80]}' is out: give the reason."
            )
        for parts in inv.get("counts") or []:
          what = parts[0] if parts else ""
          numbers = set(re.findall(r":\s*(\d+(?:\.\d+)?)", parts[1])) if len(parts) > 1 else set()
          used = [x for x in parts[2:] if x.lower().startswith("used")]
          choice = [x for x in parts[2:] if x.lower().startswith("choice") and x.split(":", 1)[-1].strip()]
          if not used:
            problems.append(f"- inventory: count '{what[:80]}' has no `used: <n>`.")
          elif len(numbers) > 1 and not choice:
            problems.append(
                f"- inventory: the sources disagree on '{what[:80]}': add"
                " `choice: <which source governs, and why>`."
            )
    return problems[:GATE_PROBLEMS]

  @staticmethod
  def v5_problems(found: dict[str, Any], notes: list[str]) -> list[str]:
    """e013 (v5), from the lint's answer (no model call): the conventions
    list (V1), the asks list (V8) and the deliverable tables against the
    task's templates (V7) as problems; the task documents no register row
    cites (V4) as a note.

    Args:
      found: the lint's answer.
      notes: the notes for the model, appended to.

    Returns:
      The problem lines.
    """
    problems = []
    if CONVENTIONS:
      lines = found.get("conventions")
      if not lines:
        problems.append(
            f"- conventions: {CONVENTIONS_FILE} has no CONFLICT line yet: list"
            " every conflict between sources and every open convention (sign,"
            " orientation, direction, datum, units, governing revision, load"
            " case) with `CONFLICT | <what> | readings: ... | evidence: ... |"
            " choice: ...`, or `CONFLICT | none | <what you compared>`."
        )
      for parts in lines or []:
        what = parts[0] if parts else ""
        if what.lower() in ("none", "n/a"):
          if len(parts) < 2 or not parts[1]:
            problems.append(
                "- conventions: `CONFLICT | none` needs what you compared."
            )
        elif not any(x.lower().startswith("choice") and x.split(":", 1)[-1].strip()
                     for x in parts[1:]):
          problems.append(
              f"- conventions: '{what[:100]}' has no `choice: <which, and"
              " why>`."
          )
    if EXPLICIT_ASKS:
      asks = found.get("asks")
      if not asks:
        problems.append(
            f"- asks: {ASKS_FILE} has no ASK line yet: list every explicit ask"
            " of the instruction, `ASK | <ask> | DONE | <where>`."
        )
      for parts in asks or []:
        if len(parts) < 2 or parts[1].strip().upper() != "DONE":
          problems.append(
              f"- asks: not done: {' | '.join(parts)[:200]}"
          )
    if FINDINGS_SHEET:
      fnd = found.get("findings")
      if not fnd or not fnd.get("lines"):
        problems.append(
            f"- findings: {FINDINGS_FILE} has no DETERMINATION or FINDING line"
            " yet: the bottom line first, then one line per finding, each"
            " `| in: <delivered file>` (or `FINDING | none | <why>`)."
        )
      else:
        if not fnd.get("determination"):
          problems.append(
              f"- findings: {FINDINGS_FILE} has no DETERMINATION line: the"
              " answer to the question asked, in one sentence."
          )
        problems += [f"- findings: {x}" for x in fnd.get("problems") or []]
    problems += [f"- deliverable: {x}" for x in found.get("deliverables") or []]
    if GENEROUS_REGISTER and found.get("uncited"):
      shown = found["uncited"][:UNCITED_SHOWN]
      more = int(found.get("uncited_n") or len(shown)) - len(shown)
      notes.append(
          "- register: no row cites these task documents: "
          + ", ".join(map(str, shown))
          + (f" and {more} more" if more > 0 else "")
          + ". Register what your work applied from each (a rule, a method,"
          " an input's source); one that does not apply: write `<document> ::"
          f" not applied` to {LINT_OK_FILE}."
      )
    return problems[:GATE_PROBLEMS]

  def gate_time(self) -> bool:
    """Whether more than GATE_STOP_SHARE of the task's time is left (always,
    untimed), and the harness has not asked for the summary itself."""
    left = self.session.time_left()
    if self.forced:
      return False
    return left is None or not self.total_time or (
        left > GATE_STOP_SHARE * self.total_time + self.finish_margin
    )

  async def gate_before_finishing(self) -> bool:
    """Sends the summary back while the hard check does not pass, with its
    problems, as long as time is left for fixing them.

    Returns:
      `True` if the model has something to fix first.
    """
    if self.gate_rounds >= MAX_GATE_ROUNDS or not self.gate_time():
      return False
    gate = await self.hard_check()
    await self.session.log(
        f"gate {'PASS' if gate['ok'] else 'not passed'}: {self.gate_text(gate)}"
    )
    if gate["ok"]:
      if gate.get("notes") and not self.count_reminded:
        self.count_reminded = True
        await self.session.log("hard first: the family count, reminded once")
        self.messages.append({
            "role": "user",
            "content": COUNT_REMINDER.format(notes="\n".join(gate["notes"])),
        })
        return True
      return False
    self.gate_rounds += 1
    self.unsaved_asked = False  # the fix is to be saved, asked again
    left = self.session.time_left()
    self.messages.append({
        "role": "user",
        "content": GATE_REQUEST.format(
            script=self.gate_script(),
            problems="\n".join(gate["problems"][:GATE_PROBLEMS]),
            minutes=int(left // 60) if left is not None else "many",
        ),
    })
    return True

  def send_unverified(self, report: str | None, forced: bool) -> bool:
    """After a checker PASS: its unverified points (or a verdict it was made to
    give) go back to the model to settle by computation, while time is left.

    Returns:
      `True` if they were sent.
    """
    if not report or self.unverified_rounds >= MAX_UNVERIFIED_ROUNDS:
      return False
    found = list(VERDICT_RE.finditer(report))
    after = report[found[-1].end():].strip() if found else ""
    if "UNVERIFIED" not in after.upper() and not forced:
      return False
    if not self.gate_time():
      return False
    self.unverified_rounds += 1
    self.unsaved_asked = False
    points = clip(after, 4000) if after else (
        "(the check ran out of turns before it could verify the hard"
        " constraints)"
    )
    self.messages.append({
        "role": "user",
        "content": UNVERIFIED_REQUEST.format(
            points=points, script=self.gate_script()
        ),
    })
    return True

  async def record_constraints(self, constraints: list[Any]) -> str:
    """Keeps the model's constraint register (the record_constraints tool)."""
    if not isinstance(constraints, list):
      raise ValueError("constraints must be a list")
    register = []
    for item in constraints:
      if isinstance(item, str):
        item = {"kind": "hard", "text": item}
      if not isinstance(item, dict) or not str(item.get("text", "")).strip():
        continue
      register.append({  # a value of 0 is kept, a null is not
          key: "" if item.get(key) is None else str(item[key]).strip()
          for key in REGISTER_FIELDS
      })
    self.register = register
    hard = sum(1 for c in register if c["kind"] in ("hard", ""))
    inputs = [c for c in register if c["kind"] == "input"]
    baselines = [c for c in register if c["kind"] == "baseline"]
    await self.session.log(
        f"register: {len(register)} entries, {hard} hard constraints"
        + (
            f", {len(inputs)} inputs, baseline {'yes' if baselines else 'no'}"
            if self.secure
            else ""
        )
    )
    files = sum(1 for c in register if c["kind"] == "deliverable" and c["path"])
    checks = []
    if CONSTRAINT_REGISTER:
      checks.append(
          "Meet every hard constraint with a margin before you optimise."
      )
    if DELIVERABLE_CHECK:
      checks.append(
          f"{files} deliverable paths: write a first version of each early."
      )
    if self.secure:
      unsourced = sum(1 for c in inputs if not c["source"])
      if unsourced:
        checks.append(
            f"{unsourced} of the inputs have no source: add the file and"
            " clause."
        )
      if baselines:
        checks.append(await self.baseline_note(baselines[-1]))
      elif not self.baseline_nudged:
        self.baseline_nudged = True
        checks.append(
            "No baseline yet: if the task asks for a design or a selection,"
            " make a simple, conservative one that meets every hard"
            " constraint and record it (kind baseline) before you optimise."
        )
    if (
        FORMULATE_SOLVE
        and not self.formulate_nudged
        and any(c["kind"] == "objective" for c in register)
    ):
      self.formulate_nudged = True
      checks.append(
          "Objective recorded: if the task asks for the best design or"
          " selection, formulate it in one script and search every option"
          " the documents allow before you choose, then validate the choice."
      )
    if self.gate:
      checks.append(
          f"Give each of the {hard} hard constraints its HARD line, in every"
          f" case, in {self.gate_script()}."
      )
    if self.hard_first and self.targets["hard"]:
      checks.append(
          f"The task states {self.targets['hard']} hard families: map each in"
          f" {FAMILIES_FILE} before you optimise."
      )
    counts = f"{hard} hard constraints" + (
        f", {len(inputs)} inputs" if self.secure else ""
    )
    return (
        f"Recorded {len(register)} entries ({counts}). " + " ".join(checks)
    ).strip()

  async def baseline_note(self, baseline: dict[str, str]) -> str:
    """The reply about a recorded baseline (e005).

    Its copy, the version to restore if an improvement breaks a hard
    constraint, is checked like a deliverable (no model call).

    Args:
      baseline: The register entry of kind baseline.

    Returns:
      A sentence for the record_constraints reply.
    """
    value = " ".join(v for v in (baseline["value"], baseline["unit"]) if v)
    head = f"Baseline recorded{f' ({value})' if value else ''}"
    improve = "improve on it while every hard constraint still holds."
    paths = [
        self.path(p.strip())
        for p in re.split(r"[,;]", baseline["path"])
        if p.strip()
    ]
    if not paths:
      return (
          f"{head}, without the path of its copy: keep a copy of its files"
          " outside the deliverables (for example under /tmp) and record"
          f" where. Then {improve}"
      )
    report = await self.file_check(paths)
    problems = [
        f"{c['path']}: {c['problem']}"
        for c in (report or {}).get("checked", [])
        if c.get("problem")
    ]
    if problems:
      await self.session.log(f"register: baseline copy {problems}"[:300])
      return (
          f"{head}, but its copy is not usable ({'; '.join(problems)}):"
          f" copy the baseline's files there. Then {improve}"
      )
    return f"{head}: {improve[0].upper()}{improve[1:]}"

  def register_text(self) -> str:
    """The register as a numbered list."""
    lines = []
    for n, c in enumerate(self.register, 1):
      line = f"{n}. [{c['kind'] or 'hard'}] {c['text']}"
      if c.get("value"):
        line += f": {c['value']}" + (f" {c['unit']}" if c.get("unit") else "")
      if c.get("source"):
        line += f" (source: {c['source']})"
      if c.get("revision"):
        line += f" (revision: {c['revision']})"
      if c.get("check"):
        line += f"; check: {c['check']}"
      if c.get("path"):
        line += f"; path: {c['path']}"
      lines.append(line)
    return "\n".join(lines)

  async def connect_mcp(self) -> str:
    """Connects to the task's MCP servers and registers their tools.

    Exposes a small set of MCP tools directly as OpenAI functions; for larger
    tool sets, lists their names in the system prompt and exposes `mcp_find`
    and `mcp_call`.

    Returns:
      The system-prompt section describing the available MCP tools.
    """
    for spec in self.session.mcp_servers:
      server = MCPServer(self.session, spec)
      try:
        await server.start()
      except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
        await self.session.log(f"MCP server {server.name} unavailable: {exc}")
        continue
      for t in server.tools:
        name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
        self.mcp[unique_name(name, self.mcp)] = (server, t)
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
    if not self.mcp:
      return ""
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (t.get("description") or t["name"])[:1024],
                "parameters": (
                    {
                        k: v
                        for k, v in (t.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, t) in self.mcp.items()
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.tools) + len(functions) <= MAX_TOOLS
    ):
      self.tools += functions
      return MCP_DIRECT
    self.tools += MCP_TOOLS
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(self, query: str) -> str:
    """Finds MCP tools matching `query` and formats their schemas.

    Returns as many matching tool schemas as fit within `TOOL_RESULT_CHARS`
    (always at least one, without truncating any individual schema).

    Args:
      query: Tool name or search keywords.

    Returns:
      Formatted descriptions and JSON parameter schemas of matching tools.
    """
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; the names are listed in the system"
          " prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> Reply:
    """Streams one model completion with retries and context-limit recovery.

    Stops streaming `reserve` seconds before the task deadline. Automatically
    adapts token limit parameters, shrinks output ceilings, or compacts the
    conversation when the endpoint reports a context-length error.

    Args:
      tool_choice: OpenAI `tool_choice` value (`"auto"` or `"none"`).
      reserve: Seconds before the task deadline at which to cut off the call.
      head: Prefix text from a prior length-truncated reply, if continuing.

    Returns:
      The completed `Reply` object.

    Raises:
      OutOfTime: If a transient error occurs and there is not enough time left
        to wait and retry.
      CutOff: If the response is still streaming when `reserve` is reached.
      openai.APIError: If a non-retryable API error occurs or retries are
        exhausted.
      StreamCut: If every stream, retries included, ends without a finish
        reason.
    """
    reserve = self.finish_margin if reserve is None else reserve
    waits = iter(RETRY_WAITS)
    failing_since = None  # loop time of the first failure in a row
    while True:
      try:
        reply = await self.stream(self.messages, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        await self.record(reply)
        return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 400 and await self.remedy(str(exc)):
          continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if await self.remedy(str(exc)):
          continue
        raise
      # a connection error, a timeout, or a stream that errored or ended early
      except (openai.APIError, StreamCut) as exc:
        failure = exc
      now = asyncio.get_running_loop().time()
      if failing_since is None:
        failing_since = now
      wait = next(waits, None)
      if wait is None:
        # The schedule is spent. A timed task waits out a longer outage at the
        # last interval (the check below still stops in time for the summary);
        # untimed tasks and calls without a margin to protect give up.
        if (
            self.session.time_left() is None
            or reserve <= 0
            or now - failing_since > MAX_OUTAGE_SEC
        ):
          raise failure
        wait = RETRY_WAITS[-1]
      left = self.session.time_left()
      if left is not None and left - wait < reserve:
        await self.session.log(
            f"model call failed ({str(failure)[:300]}); no time left to wait"
            f" {wait}s"
        )
        raise OutOfTime(str(failure)[:300]) from failure
      await self.session.log(
          f"model call failed ({str(failure)[:300]}); again in {wait}s"
      )
      await asyncio.sleep(wait)

  async def remedy(self, error: str) -> bool:
    """Adjusts request parameters for the next call after a bad request.

    Args:
      error: The error message returned by a 400 response or stream failure.

    Returns:
      True if the request parameters were adjusted and the call can be retried.
    """
    if CONTEXT_FULL.search(error):
      # The conversation does not fit. Try in this order:
      # 1. fewer output tokens, when the error shows that alone makes room
      #    (restored as the prompt shrinks);
      # 2. compact() what the model has already read;
      # 3. fewer output tokens anyway, when the error did not give the
      #    prompt's size;
      # 4. cut_unread(), the tool results the model has not read yet.
      sent, measured = self.max_output, self.learn_context(error)
      if (
          measured
          and self.room() >= MIN_OUTPUT
          and self.output_limit() < sent
      ):
        return True
      return bool(
          await self.compact(force=True)
          or (not measured and self.output_limit() < sent)
          or self.cut_unread()
      )
    return (
        self.use_responses(error)
        or self.use_max_tokens(error)
        or self.drop_effort(error)
        or self.shrink_output(error)
    )

  def use_responses(self, error: str) -> bool:
    """Switches to the Responses API if a Chat Completions 400 points there.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if calls now go to the Responses API.
    """
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    """Switches to `max_tokens` if `error` rejects `max_completion_tokens`.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if the token limit parameter was switched to `max_tokens`.
    """
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def lower_effort(self) -> str | None:
    """Steps `reasoning_effort` one level down EFFORT_LADDER.

    Returns:
      The new level, or `None` when there is no lower level to step to (the
      lowest already, a level off the ladder, or no effort sent at all).
    """
    level = self.effort.get("reasoning_effort")
    if level not in EFFORT_LADDER or level == EFFORT_LADDER[-1]:
      return None
    lower = EFFORT_LADDER[EFFORT_LADDER.index(level) + 1]
    self.effort = {**self.effort, "reasoning_effort": lower}
    return lower

  def raise_effort(self) -> str | None:
    """Steps `reasoning_effort` one level up EFFORT_LADDER, not above EFFORT.

    Returns:
      The new level, or `None` when it is at the starting level already (or
      off the ladder, or no effort is sent at all).
    """
    level = self.effort.get("reasoning_effort")
    if level not in EFFORT_LADDER or EFFORT not in EFFORT_LADDER:
      return None
    if EFFORT_LADDER.index(level) <= EFFORT_LADDER.index(EFFORT):
      return None
    higher = EFFORT_LADDER[EFFORT_LADDER.index(level) - 1]
    self.effort = {**self.effort, "reasoning_effort": higher}
    return higher

  def drop_effort(self, error: str) -> bool:
    """Stops sending `reasoning_effort` once an endpoint refuses it.

    A model without reasoning, or a server that does not know the parameter,
    answers `400` naming it (`reasoning.effort` on the Responses API).

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `reasoning_effort` was being sent and is now dropped.
    """
    if not self.effort or not re.search(r"reasoning[._]effort", error):
      return False
    self.effort = {}
    return True

  def shrink_output(self, error: str) -> bool:
    """Lowers `output_ceiling` when `error` indicates a smaller output limit.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `output_ceiling` was reduced, else `False`.
    """
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed"
        r" )?(?:number of )?(?:output|"
        r"completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(
        r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
    ):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str) -> bool:
    """Extracts context window and prompt token counts from `error`.

    Args:
      error: Error message string from a context-length `APIStatusError`.

    Returns:
      `True` if both `context_window` and `prompt_tokens` are now known.
    """
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      self.prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window)

  def room(self) -> int | None:
    """Returns remaining output token capacity in the known context window.

    Returns:
      Available tokens beside the prompt, or `None` if the window size is
      unknown.
    """
    return (
        self.context_window - self.prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self) -> int:
    """Computes the max output tokens to request on the next completion call.

    Returns:
      `output_ceiling`, clamped down to `room()` when known (never below
      `MIN_OUTPUT`).
    """
    room = self.room()
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    """Returns the prompt token threshold at which to trigger compaction.

    Returns:
      `COMPACT_AT_TOKENS`, or a lower threshold when the known context window
      requires more room for output.
    """
    if not self.context_window:
      return COMPACT_AT_TOKENS
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(COMPACT_AT_TOKENS, self.context_window - room - CONTEXT_MARGIN),
    )

  def estimate_prompt_tokens(self) -> int:
    """Estimates prompt token count at four JSON characters per token.

    Skips `output_items`, which repeat a Responses API turn's text and calls
    plus encrypted reasoning whose length does not track its token count.

    Returns:
      Estimated number of tokens in `self.messages`.
    """
    return (
        sum(
            len(json.dumps({k: v for k, v in m.items() if k != "output_items"}))
            for m in self.messages
        )
        // 4
    )

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    """Streams a single chat completion call up to `reserve` seconds before end.

    If `head` is provided and the stream is cut off or cancelled, updates
    `self.session.final_message` with `visible(head + reply.text)`.

    Args:
      messages: Conversation message list to send.
      tool_choice: OpenAI `tool_choice` setting (`"auto"` or `"none"`).
      reserve: Seconds to hold back before the session deadline.
      head: Prefix text from an earlier truncated response, or `None`.

    Returns:
      The accumulated `Reply` instance.

    Raises:
      CutOff: If the stream times out at `left - reserve`.
      asyncio.CancelledError: If the task is cancelled during streaming.
    """
    left = self.session.time_left()
    self.max_output = self.output_limit()
    reply = Reply()

    async def read():
      if self.responses:
        await self.respond(reply, messages, tool_choice)
        return
      stream = await client.chat.completions.create(
          model=MODEL,
          messages=marked(messages),
          tools=self.tools,
          tool_choice=tool_choice,
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          **{self.token_limit: self.max_output},
      )
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(read(), None if left is None else left - reserve)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None:
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      # the SDK raises an error sent inside a chat stream as an APIError
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc
    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(self.messages)}"
      # some open models leak chat-template tokens into it
      call["name"] = call["name"].split("<|")[0].strip()
    return reply

  async def respond(
      self, reply: Reply, messages: list[dict[str, Any]], tool_choice: str
  ) -> None:
    """Streams a single Responses API call into `reply`.

    Keeps the conversation in Chat Completions format and converts it on each
    call via `response_input`. Because `store=False`, each response's output
    items (including encrypted reasoning) are saved and echoed back on
    subsequent turns. If the stream ends before `response.completed` or
    `response.incomplete`, `reply.finish` remains `None` so the call is retried.

    Args:
      reply: The `Reply` to populate as events arrive.
      messages: Conversation message list to send.
      tool_choice: `"auto"` or `"none"`.

    Raises:
      StreamCut: If the stream reports a transient error.
      StreamBadRequest: If the stream reports a non-retryable bad request.
    """
    effort = self.effort.get("reasoning_effort")
    stream = await client.responses.create(
        model=MODEL,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False}
            for t in self.tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )
    async for event in stream:
      kind = getattr(event, "type", "")
      if kind == "response.output_text.delta":
        reply.text += event.delta or ""
      elif kind in ("error", "response.failed"):
        raise stream_error(
            getattr(getattr(event, "response", None), "error", None) or event
        )
      elif kind in ("response.completed", "response.incomplete"):
        done = event.response
        items = [i.model_dump(exclude_none=True) for i in done.output or []]
        reply.extra = {"output_items": items}
        reply.text = "".join(
            part.get("text", "")
            for item in items
            if item.get("type") == "message"
            for part in item.get("content") or []
            if part.get("type") == "output_text"
        )
        for item in items:
          if item.get("type") == "function_call":
            reply.calls[len(reply.calls)] = {
                "id": item.get("call_id") or "",
                "name": item.get("name") or "",
                "arguments": item.get("arguments") or "",
                "extra": {},
                "function_extra": {},
            }
        reply.usage = chat_usage(done.usage)
        reason = getattr(done.incomplete_details, "reason", None)
        if kind == "response.completed":
          reply.finish = "tool_calls" if reply.calls else "stop"
        else:
          reply.finish = reason if reason == "content_filter" else "length"

  async def record(self, reply: Reply) -> None:
    """Updates `prompt_tokens` from `reply` and reports token usage.

    Args:
      reply: Completed `Reply` from `stream()`.
    """
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  async def report(self, reply: Reply) -> None:
    """Reports token usage from `reply` to the evaluator session if present.

    Args:
      reply: Completed `Reply` whose `usage` should be reported.
    """
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        MODEL, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    """Dispatches a tool call by `name` and returns its clipped text output.

    Args:
      name: Tool function name (`bash`, `read_file`, `write_file`, `edit_file`,
        `mcp_find`, `mcp_call`, or a direct MCP tool name).
      args: Parsed tool arguments dictionary.

    Returns:
      The tool output or error string.
    """
    await self.session.log(f"{name} {json.dumps(args)[:400]}")
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if name not in self.mcp:
          return f"error: no tool named {name!r}; use mcp_find"
      if name in self.mcp:
        server, t = self.mcp[name]
        return clip(await server.call(t["name"], args))
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
          "record_constraints": (
              self.record_constraints
              if CONSTRAINT_REGISTER or DELIVERABLE_CHECK
              else None
          ),
          "save_version": self.save_version if self.anytime else None,
          "restore_version": self.restore_version if self.anytime else None,
      }.get(name)
      return (
          clip(await handler(**args))
          if handler
          else f"error: there is no tool named {name}"
      )
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  def path(self, path: str) -> str:
    """Resolves `path` relative to `self.session.workdir` if not absolute.

    Args:
      path: Absolute or workdir-relative file path.

    Returns:
      The resolved container path string.
    """
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Executes `command` with bash in the task container.

    Args:
      command: Shell command string to run.
      timeout_sec: Timeout in seconds, cut to end before the time kept for the
        final summary.

    Returns:
      Formatted exit code and command output string.
    """
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - self.finish_margin)))
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        "exit code"
        f" {result['exit_code']}{note}\n{result['output'] or '(no output)'}"
    )

  async def read_file(self, path: str) -> str:
    """Reads a UTF-8 text file from `path` in the task container.

    Args:
      path: File path inside the task container.

    Returns:
      Decoded file contents, or a notice if the file is binary or empty.
    """
    data = await self.session.read_file(self.path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash"
          " (python3, unzip -l, ...)"
      )
    return data.decode("utf-8", "replace") or "(empty file)"

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    """Writes or appends `content` to `path` in the task container.

    Args:
      path: Destination file path inside the task container.
      content: Text content to write.
      append: Whether to append to the file instead of overwriting.

    Returns:
      Confirmation string with the resulting file size in bytes.
    """
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    """Replaces `old_text` with `new_text` in `path` inside the task container.

    Args:
      path: Target file path inside the task container.
      old_text: Substring to search for.
      new_text: Replacement string.
      replace_all: Whether to replace all occurrences instead of requiring one.

    Returns:
      Confirmation string or an error message if `old_text` is missing or
      ambiguous.
    """
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context to make"
          " it unique, or set replace_all"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  def unread(self) -> list[dict[str, Any]]:
    """Returns tool result messages appended after the last assistant turn.

    Returns:
      List of unread `"tool"` role message dictionaries.
    """
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    """Compacts conversation history without modifying unread tool results.

    First truncates older read tool outputs (keeping `KEEP_RECENT_RESULTS`
    unless `force` is `True`). If that is insufficient, summarizes older turns
    via a model call. Claude's thinking blocks stay on the kept turns: a block's
    signature does not depend on the turns before it, and Claude refuses a tool
    loop whose newest turn lost its block.

    Args:
      force: Whether compaction was triggered by a context-full error.

    Returns:
      `True` if any tool results were truncated or turns were summarized.
    """
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    # with `force`, the endpoint's own count of the prompt wins when it is
    # larger: the estimate can run low
    cuts, size = [], max(
        self.estimate_prompt_tokens(), self.prompt_tokens if force else 0
    )
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if force and self.context_window and size <= self.compact_at():
        break
      if len(m["content"]) > 600 and id(m) not in unread:
        size -= (len(m["content"]) - 400) // 4
        m["content"] = (
            m["content"][:400]
            + "\n[... removed to save context; run the tool again if needed"
            " ...]"
        )
        cuts.append(n)
    if cuts:
      await self.session.log(f"context: cut {len(cuts)} old tool results")
      self.prompt_tokens = self.estimate_prompt_tokens()
      if (
          not force
          or not self.context_window
          or self.prompt_tokens <= self.compact_at()
      ):
        return True
    cut = len(self.messages) - 6
    # the kept turns must not start with tool results whose call was replaced by
    # the notes
    while cut > 3 and self.messages[cut]["role"] == "tool":
      cut -= 1
    if cut < 10:  # too few turns to be worth a notes call
      return bool(cuts)
    try:
      notes = await self.stream(
          self.messages[:cut] + [{"role": "user", "content": SUMMARY_PROMPT}],
          "none",
          self.finish_margin,
      )
    # any model error, a bad request reported inside the stream included
    except (openai.OpenAIError, asyncio.TimeoutError) as exc:
      await self.session.log(
          f"context: notes failed ({str(exc)[:200] or 'out of time'})"
      )
      return bool(cuts)
    await self.report(notes)
    if notes.finish is None:
      await self.session.log(
          "context: the notes were cut short, so the turns are kept"
      )
      return bool(cuts)
    text = visible(notes.text)
    if not text:
      await self.session.log(
          "context: the notes came back empty, so the turns are kept"
      )
      return bool(cuts)
    if notes.finish == "length":
      text += "\n[the notes were cut off at the output limit]"
    if self.register:
      text += (
          "\n\nYour constraint register (kept by the harness):\n"
          + self.register_text()
      )
    if self.versions:
      text += (
          "\n\nYour saved versions (kept by the harness): "
          + self.versions_text()
      )
    self.messages = (
        self.messages[:2]
        + [{
            "role": "user",
            "content": (
                "Your notes on the work so far (earlier "
                "turns were removed to save context):\n"
                + text
            ),
        }]
        + self.messages[cut:]
    )
    await self.session.log(f"context: replaced {cut - 2} messages with notes")
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  def cut_unread(self) -> bool:
    """Truncates unread tool results as a last resort when context is full.

    Clips each unread tool output exceeding `2 * UNREAD_KEEP` to an equal share
    of the remaining context window (or halves it when the window size is
    unknown).

    Returns:
      `True` if at least one unread tool result was shortened, else `False`.
    """
    unread = [m for m in self.unread() if len(m["content"]) > 2 * UNREAD_KEEP]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens()
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      # a share within 100 characters of the size would barely shrink it
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


async def solve(session: taskbridge.Session) -> str:
  """Runs `Agent` on `session` and returns the final answer.

  Args:
    session: Active task session.

  Returns:
    The final summary string returned by the agent.
  """
  print(
      f"task: workdir {session.workdir}, model {MODEL},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
  )
  return await Agent(session).run()


if __name__ == "__main__":
  taskbridge.run(solve)
