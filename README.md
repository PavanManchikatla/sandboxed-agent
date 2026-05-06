# Sandboxed Python Agent

A small agent that takes a natural-language task, writes Python to solve
it, runs the code in a Docker sandbox, reads the structured feedback,
and debugs/retries until the task succeeds — or a turn budget is
exhausted.

The pattern: a non-engineer describes what they want; the agent writes
and runs the code safely; they get a result and a transcript.

## Quickstart

```bash
git clone <this repo>
cd sandboxed-agent

python -m venv .venv
.venv/bin/pip install -e .

bash scripts/build_image.sh        # ~3 min first time
export ANTHROPIC_API_KEY=sk-ant-...

agent "compute the 100th Fibonacci number"
agent --input examples/data/sales.csv \
      "Top 3 customers by revenue. Save bar chart as top3.png."
```

Each run lands in `./agent-output/<timestamp>/`:

```
agent-output/<ts>/
├── artifacts/         # files the agent named in `finish`, copied out
├── task.txt
├── transcript.json    # streamed after every turn
└── workspace/         # the bind-mounted /workspace from inside the container
```

Exit codes: `0` success, `1` agent failure (turn budget, runtime error,
interrupted), `2` infrastructure failure (Docker down, API key missing,
bad input).

## Safety model

Each task runs in a fresh container, destroyed when the task ends.
Constraints applied at `docker run`:

| Flag | Why |
|---|---|
| `--network=none` | No exfil, no C2, no surprise downloads. Opt in with `--network`. |
| `--read-only` root FS | Code can only mutate `/workspace` and `/tmp`. |
| `--cap-drop=ALL`, `--security-opt=no-new-privileges` | No `setuid`, no escalation. |
| Non-root `agent` user (uid 1000) | Even an escape lands as an unprivileged user. |
| `--memory=512m`, `--cpus=1.0`, `--pids-limit=128` | Bounded blast radius. |
| `timeout --kill-after=2 30 python ...` per call | Runaway code dies in ≤32 s. |

The container runs with `HOME=/tmp` (and the XDG cache/config dirs
redirected the same way) so transient library caches — matplotlib,
fontconfig, pip — land on a writable tmpfs that's destroyed at task
end. The bind-mounted `/workspace` is the only place files persist for
the duration of one task. Without this redirect, libraries that lazily
mkdir their config dir produce noisy warnings on every run; with it,
the read-only root FS keeps holding without footnotes.

The host CLI never `eval`s anything the model produces. The LLM is
treated as untrusted code-author; the container is the trust boundary.

The transcript writer excludes the API key from `config` at write
time, and after every live run we audit the produced JSON for any
credential-shaped fields (`key`, `secret`, `token`); in practice the
only matches are the legitimate token-counter fields (`tokens_input`,
`tokens_output`), which are kept.

[`scripts/verify_sandbox.py`](scripts/verify_sandbox.py) is a 16-check
manual sweep that asserts each property above (read-only FS, network
off, uid 1000, etc.) and catches regressions when the image changes.

## What the agent can do

Four tools, defined in [`src/agent/tools.py`](src/agent/tools.py):

- **`run_python(code)`** — executes Python in `/workspace`. Returns
  `exit_code`, `stdout`, `stderr`, `duration`, and any new files
  written. The container persists across calls within one task.
- **`write_file(path, content)`** — write a workspace file without
  executing anything.
- **`read_file(path)`** — read up to 200 KB. Binary files get a note
  rather than a garbled dump.
- **`finish(summary, artifacts)`** — terminal. Names files in the
  workspace the user should look at.

There is no generic shell tool, no network tool, no `pip install` tool.
That's deliberate: the model can do everything within the pre-installed
scientific Python stack (numpy, pandas, matplotlib, scipy, sklearn,
requests, beautifulsoup4, pillow, openpyxl, …).

## Demo: malformed CSV recovery

The CSV in [`examples/data/sales.csv`](examples/data/sales.csv) has a
2-line preamble before the real header:

```
Q3 2025 Sales Export
                                              ← blank line
name,email,phone,revenue
Acme Corp,a@acme.com,555-0100,12450
...
```

Task: *"Load sales.csv, tell me the top 3 customers by revenue, and
save a bar chart as `top3.png`."*

### What Sonnet 4.6 actually did — first live run, verbatim

**Before the live run, two paths were scripted: *try-everything-then-debug*
and *fail-then-guess*. The model picked a third, and it was better than
either.** It inspected the file in turn 1 *before* attempting the task, so
no failed attempt was needed. It then loaded with `skiprows=1` (relying
on pandas' `skip_blank_lines=True` default) instead of the
hand-authored `skiprows=2` — fewer assumptions, smaller fix.

This is the part of the run that matters most. The system's behavior
isn't a replay of a path I encoded; it's the model selecting a path I
didn't think of, and one that's measurably cleaner.

Verbatim from
[`agent-output/recovery-demo-live/transcript.json`](agent-output/recovery-demo-live/transcript.json).
4 turns, 24 s, 7,908 input + 1,163 output tokens (~$0.04). First-run
rule: this is what the model did the first time it saw the task. No
re-runs.

#### Turn 1 — inspect first, no attempt to solve

> *"I'd like to start by reading the CSV file to understand its
> structure before doing any analysis."*

```python
import pandas as pd
df = pd.read_csv('sales.csv')
print(df.shape)
print(df.head())
print(df.dtypes)
```

```
(11, 1)
                                          Q3 2025 Sales Export
name        email                phone                 revenue
Acme Corp   a@acme.com           555-0100                12450
...
Q3 2025 Sales Export    str
dtype: object
```

The model didn't try the full pipeline first. It looked at the file.
That's the inspection beat — done in turn 1 instead of turn 2.

#### Turn 2 — diagnose and reload

> *"The CSV has a merged header row. Let me re-load it correctly by
> skipping that first row."*

```python
df = pd.read_csv('sales.csv', skiprows=1)
df.columns = df.columns.str.strip()
df['revenue'] = pd.to_numeric(df['revenue'].astype(str).str.replace(',', ''))
df['name'] = df['name'].str.strip()
```

Two notable choices:

- **`skiprows=1`, not `skiprows=2`**. The model knew pandas'
  `skip_blank_lines=True` default would handle the blank line on its
  own. My scripted dialogue was over-conservative.
- **Defensive coercion** — `.str.strip()` on columns and names,
  `pd.to_numeric` with comma stripping. None of it was needed for *this*
  file, but the model added it anyway. Slightly more code than
  necessary, more robust against variants.

#### Turn 3 — compute + plot

```
Top 3 Customers by Revenue:
             name  revenue
 Stark Industries    33400
          Initech    21500
Wayne Enterprises    17200
Chart saved to top3.png
```

`new_files: top3.png (54.0 KB)`. stderr empty.

#### Turn 4 — finish

> *"Loaded sales.csv (10 customers), computed revenue totals, and
> identified the top 3 customers: Stark Industries ($33,400), Initech
> ($21,500), and Wayne Enterprises ($17,200). Saved a clean, labeled
> bar chart to top3.png."*

`artifacts: ['top3.png']`

### Offline reproductions for CI / no-API-key contexts

Two `ScriptedLLM` versions of the same task, both succeeding on the
same input — together with the live run, they sketch the space of
valid solutions:

- [`scripts/demo_recovery.py`](scripts/demo_recovery.py) — *fail then
  inspect then fix* (4 turns, [transcript](agent-output/recovery-demo/transcript.json))
- [`scripts/demo_recovery_skip_inspection.py`](scripts/demo_recovery_skip_inspection.py) —
  *fail then guess `skiprows=2`* (3 turns, [transcript](agent-output/recovery-demo-skip-inspection/transcript.json))

All three paths succeed. That's not proof of generality, but it's the
right shape of evidence — the system isn't dependent on any single
model behavior to produce a useful result.

## Design decisions

### Surface stdout *and* stderr to the model — not just stderr

The instinct on a debug-loop system is to surface stderr only, on the
theory that errors are where errors live. The recovery demo above is a
counter-example. Look at turn 1:

- **stderr** had `KeyError: 'revenue'`. Useful, but not enough — the
  model could have guessed five different fixes from that alone.
- **stdout** had `shape: (11, 1)` and the column name
  `'Q3 2025 Sales Export'`. *That's* the diagnostic — a strange shape
  and a column header that obviously isn't a column header.

Without stdout in the feedback, the agent in turn 2 would be flying
blind. With it, the next move (`open() and look`) is already half-formed
before any code is written. The feedback formatter in
[`src/agent/feedback.py`](src/agent/feedback.py) preserves both streams
with the tail intact, even when truncating large output.

### Streaming transcript, not a final dump

[`src/agent/transcript.py`](src/agent/transcript.py) writes
`transcript.json` after every turn (atomic via tmp + rename) so a
crash, OOM, or Ctrl-C still leaves a usable record. The schema is fixed
up front and the Rich rendering in
[`src/agent/render.py`](src/agent/render.py) is a view over it — the
JSON is the source of truth.

Recovery is mechanically detectable from the schema: any turn where
`exit_code != 0` followed by a turn with `exit_code == 0` is a recovery
moment. No special instrumentation needed.

### One container per task, not per `run_python`

Spinning up a fresh container per `run_python` would be safer in
isolation but breaks file persistence across turns — which the agent
relies on for any multi-step workflow (write data, then read it back).
The lifecycle is: **one container per task; destroyed when `finish` is
called or the loop exits**. State only persists within a single run;
nothing leaks between runs.

### `finish` is terminal, not just a tool

If the model emits a `finish` block anywhere in a turn — even alongside
other tool calls — the loop returns immediately without dispatching the
others. Matches the "I'm done" semantics and keeps the contract simple
for the model.

### Debugging discipline generalises into defensive habits

In the live run on the malformed CSV, Sonnet wrote `.str.strip()` on
column names and values plus a `pd.to_numeric` coercion that stripped
commas from the revenue column. None of it was required by *this*
file, but a sibling export with stray whitespace or `"$12,450"`-style
values would have broken without it. Without instruction, the model
optimised for robustness over minimalism. The system prompt's
debugging discipline appears to generalise into defensive habits — a
characterisation worth flagging because it's the difference between
"the agent solved my task" and "the agent solved my task in a way
that won't break tomorrow when the input shifts slightly."

## Repository layout

```
sandboxed-agent/
├── docker/sandbox.Dockerfile
├── scripts/
│   ├── build_image.sh
│   ├── verify_sandbox.py             # 16-check manual safety sweep
│   ├── verify_llm.py                 # offline LLM-architecture check
│   ├── demo_recovery.py              # the canonical recovery demo
│   ├── demo_recovery_skip_inspection.py
│   └── smoke_cli.py
├── src/agent/
│   ├── cli.py          # `agent run "..."`
│   ├── loop.py         # generate -> execute -> debug
│   ├── llm.py          # AnthropicLLM + ScriptedLLM
│   ├── prompts.py      # 165-word system prompt
│   ├── sandbox.py      # Docker layer
│   ├── tools.py        # 4 tools, schemas + dispatch
│   ├── feedback.py     # ExecutionResult -> string the LLM reads
│   ├── transcript.py   # streaming JSON writer
│   ├── render.py       # Rich panels per turn
│   └── config.py       # central settings
├── tests/              # 42 tests; pytest -q
├── examples/data/sales.csv  # the malformed-CSV demo input
└── agent-output/<ts>/  # generated per run
```

## Testing

```bash
pytest -q                              # 42 tests, ~8 s (Docker-backed)
python scripts/verify_sandbox.py       # 16 safety checks, ~30 s
python scripts/verify_llm.py           # offline architecture sanity
python scripts/demo_recovery.py        # the recovery demo
```

The pytest suite uses `ScriptedLLM` for end-to-end loop tests. No API
key required to run any of these.

## Out of scope (deliberately)

- Multi-agent orchestration
- Long-running daemonized service
- Authentication / multi-user support
- Anything beyond Python (no Bash, no Node, no R)
- Persistent state across tasks
- A generic shell tool for the model

If a task genuinely needs one of these, this isn't the right tool.

## Status

Prototype. Source under ~1500 LOC. Designed for one-shot data /
automation tasks where the value is the pattern (write code, run
safely, read feedback, retry) rather than any specific feature surface.
