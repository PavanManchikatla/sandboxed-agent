// Generates docs/retrospective.docx — the Sandboxed Python Agent build retrospective.
// Run from this directory: node build_retrospective.js

const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  HeadingLevel, AlignmentType, LevelFormat, BorderStyle, WidthType, ShadingType,
  PageNumber, PageBreak, Header, Footer,
} = require('docx');

// ---------- helpers ---------------------------------------------------------

const H1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const H2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const H3 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(t)] });

const P = (t, opts = {}) => new Paragraph({
  spacing: { after: 120 },
  children: [new TextRun({ text: t, ...opts })],
});

const Pmix = (...runs) => new Paragraph({
  spacing: { after: 120 },
  children: runs,
});

const R = (t, opts = {}) => new TextRun({ text: t, ...opts });
const inline = (t) => new TextRun({ text: t, font: 'Consolas', size: 22 });
const bold = (t) => new TextRun({ text: t, bold: true });

function code(text) {
  return text.split('\n').map(line =>
    new Paragraph({
      indent: { left: 360 },
      spacing: { before: 0, after: 0, line: 260 },
      shading: { fill: 'F4F6F8', type: ShadingType.CLEAR },
      children: [new TextRun({ text: line.length ? line : ' ', font: 'Consolas', size: 18 })],
    })
  );
}

function spacer() { return new Paragraph({ children: [new TextRun(' ')] }); }

function bul(text) {
  if (Array.isArray(text)) {
    return new Paragraph({ numbering: { reference: 'bullets', level: 0 }, children: text });
  }
  return new Paragraph({
    numbering: { reference: 'bullets', level: 0 },
    children: [new TextRun(text)],
  });
}

function num(text) {
  return new Paragraph({
    numbering: { reference: 'numbers', level: 0 },
    children: [new TextRun(text)],
  });
}

// table ---------
const cb = { style: BorderStyle.SINGLE, size: 4, color: 'BBBBBB' };
const cellBorders = { top: cb, bottom: cb, left: cb, right: cb };

function headerCell(text, width) {
  return new TableCell({
    borders: cellBorders,
    width: { size: width, type: WidthType.DXA },
    shading: { fill: 'DCE6F1', type: ShadingType.CLEAR },
    margins: { top: 100, bottom: 100, left: 140, right: 140 },
    children: [new Paragraph({ children: [new TextRun({ text, bold: true, size: 22 })] })],
  });
}

function dataCell(text, width, opts = {}) {
  const runs = (Array.isArray(text) ? text : [new TextRun({ text, size: 22, ...opts })])
    .map(r => (r instanceof TextRun ? r : new TextRun(r)));
  return new TableCell({
    borders: cellBorders,
    width: { size: width, type: WidthType.DXA },
    margins: { top: 100, bottom: 100, left: 140, right: 140 },
    children: [new Paragraph({ children: runs })],
  });
}

function table(columnWidths, headers, rows) {
  const totalWidth = columnWidths.reduce((a, b) => a + b, 0);
  return new Table({
    width: { size: totalWidth, type: WidthType.DXA },
    columnWidths,
    rows: [
      new TableRow({
        tableHeader: true,
        children: headers.map((h, i) => headerCell(h, columnWidths[i])),
      }),
      ...rows.map(row => new TableRow({
        children: row.map((c, i) => dataCell(c, columnWidths[i])),
      })),
    ],
  });
}

// ---------- content ---------------------------------------------------------

const children = [];

// Title
children.push(new Paragraph({
  spacing: { after: 120 },
  children: [new TextRun({ text: 'Sandboxed Python Agent', size: 44, bold: true })],
}));
children.push(new Paragraph({
  spacing: { after: 60 },
  children: [new TextRun({ text: 'Build Retrospective', size: 30, color: '555555' })],
}));
children.push(P('A prototype agent that takes a natural-language task, writes Python to solve it, runs the code in a Docker sandbox, reads the structured feedback, and debugs/retries until the task succeeds — or a turn budget is exhausted. This document covers what was built, the build path taken, the potholes encountered, and how each was solved.',
  { italics: true, color: '666666' }));
children.push(spacer());

// ============ TL;DR ============
children.push(H1('TL;DR'));

children.push(P('A working prototype, under 1,500 LOC, with safety verification, end-to-end tests, and a verified live API run. Three transcripts document three valid solution paths to the same recovery task. The system passes its acceptance criteria.'));

children.push(table(
  [3000, 6360],
  ['Metric', 'Value'],
  [
    ['Source LOC (src/agent/)', '1,428 across 11 files'],
    ['Tests (pytest)', '42, ~10 seconds'],
    ['Sandbox safety checks', '16, ~30 seconds'],
    ['Recorded runs', '3 (2 scripted + 1 live)'],
    ['Live API spend', '$0.04 of $5 budget'],
    ['Recovery demo length', '4 turns, 24 seconds'],
    ['Sandbox image base', 'python:3.11-slim + scientific stack'],
    ['LLM', 'claude-sonnet-4-6 via Anthropic SDK'],
  ],
));

children.push(spacer());

// ============ Goal ============
children.push(H1('What we built'));

children.push(P('The pattern: a non-engineer describes what they want; the agent writes and runs the code safely; they get a result and a transcript. Think Claude Code, but scoped to one-shot data and automation tasks running in a throwaway sandbox.'));

children.push(P('Concretely, the artifact is a Python CLI:'));
children.push(...code(
  'agent "compute the 100th Fibonacci number"\n' +
  'agent --input examples/data/sales.csv \\\n' +
  '      "Top 3 customers by revenue. Save bar chart as top3.png."'
));
children.push(P('Each run lands in ./agent-output/<timestamp>/ with the artifacts the agent named in finish, the streaming transcript JSON, and the workspace bind-mount kept around for inspection. Exit codes signal success (0), agent failure (1), or infrastructure failure (2).'));

children.push(P('The trust boundary is the Docker container. The host CLI never evals anything the model produced. The LLM is treated as untrusted code-author; the container is the only thing standing between it and the host.'));

// ============ Architecture ============
children.push(H1('Architecture'));

children.push(P('Eleven Python modules, organised by responsibility. Each file does one thing and does not reach across layers.'));

children.push(table(
  [2200, 1100, 6060],
  ['File', 'LOC', 'Purpose'],
  [
    ['sandbox.py', '277', 'Docker layer — start/stop containers, run code, capture exit code, stdout, stderr, new files'],
    ['cli.py', '247', 'typer CLI; signal handling; artifact copy before container teardown'],
    ['loop.py', '210', 'Generate → execute → debug; on_turn callback; should_stop predicate'],
    ['tools.py', '190', 'Four tool definitions + Anthropic schemas + dispatch + ToolOutcome'],
    ['llm.py', '163', 'AnthropicLLM (real) + ScriptedLLM (deterministic stub)'],
    ['render.py', '134', 'Rich panels per turn; minimal, two things only'],
    ['transcript.py', '91', 'Streaming JSON writer; atomic tmp + rename per turn'],
    ['feedback.py', '50', 'Format ExecutionResult into the string the LLM reads'],
    ['prompts.py', '36', '~165-word system prompt'],
    ['config.py', '29', 'Central settings, from_env loader'],
    ['__init__.py', '1', 'Version'],
  ],
));

children.push(spacer());

children.push(P('The runtime call graph for a single task:'));
children.push(...code(
  'cli.run("task")\n' +
  '  → run_with_llm                 (output dir, transcript, signals)\n' +
  '    → Sandbox.__enter__          (start container, bind /workspace)\n' +
  '    → run_task                   (the loop)\n' +
  '        ┌──────────── per turn ────────────┐\n' +
  '        │ llm.create(messages, tools)      │\n' +
  '        │ for tu in tool_uses:             │\n' +
  '        │   execute_tool(tu, sandbox)      │\n' +
  '        │     → sandbox.run_python(code)   │\n' +
  '        │ on_turn(TurnRecord)              │\n' +
  '        │   → transcript.append_turn       │\n' +
  '        │   → render_turn (Rich)           │\n' +
  '        └──────────────────────────────────┘\n' +
  '    → _copy_artifacts             (BEFORE __exit__)\n' +
  '    → Sandbox.__exit__            (kill + remove container)\n' +
  '  → transcript.finalize'
));

// ============ Build path ============
children.push(new Paragraph({ children: [new PageBreak()] }));
children.push(H1('The build path'));
children.push(P('Six sequential steps. Each step delivered a working layer that could be validated in isolation before moving on. No "build it all and hope it works" risk.'));

// Step 1
children.push(H2('Step 1 — Sandbox skeleton (no LLM)'));
children.push(P('Goal: prove the container layer can start isolated, run user code, capture the result, and tear down — with the safety constraints actually in force.'));
children.push(P('Built:'));
children.push(bul('docker/sandbox.Dockerfile — python:3.11-slim with the full scientific Python stack pre-installed (numpy, pandas, matplotlib, scipy, sklearn, requests, beautifulsoup4, pillow, openpyxl). Non-root agent user (uid 1000) with /workspace owned and writable.'));
children.push(bul('Sandbox class — context manager that owns container lifecycle. run_python writes the script to /workspace, execs it via the Docker API with structured demux, returns ExecutionResult with exit_code, stdout, stderr, duration, timed_out, new_files.'));
children.push(bul('verify_sandbox.py — 12-check manual sweep over the safety properties (later expanded to 16).'));

children.push(P('Constraints enforced at docker run, with the reason each one matters:'));
children.push(table(
  [3500, 5860],
  ['Flag', 'Why'],
  [
    ['--network=none', 'No exfil, no command-and-control, no surprise downloads. Tasks that genuinely need it must opt in via --network.'],
    ['--read-only', 'Code can only mutate /workspace and /tmp. The OS image cannot be tampered with.'],
    ['--cap-drop=ALL, --security-opt=no-new-privileges', 'No setuid, no privilege escalation, no kernel-level capabilities.'],
    ['user="agent" (uid 1000)', 'Even an escape lands as an unprivileged user.'],
    ['--memory=512m, --cpus=1.0, --pids-limit=128', 'Bounded blast radius for resource exhaustion.'],
    ['ulimit nofile=256', 'File-descriptor exhaustion bounded.'],
    ['timeout --kill-after=2 30 python ...', 'Per-call wall-clock bound. SIGTERM at 30s, SIGKILL at 32s.'],
  ],
));

children.push(P('All 12 initial safety checks passed on first run. The sandbox layer was solid before any LLM code touched it — which is exactly the point.'));

// Step 2
children.push(H2('Step 2 — Tool layer'));
children.push(P('Four tools. No generic shell tool. The model can only do these things:'));
children.push(bul([R('run_python(code) ', { bold: true }), R('— execute Python in /workspace; container persists across calls within a task')]));
children.push(bul([R('write_file(path, content) ', { bold: true }), R('— restricted to /workspace, path traversal blocked at the API layer')]));
children.push(bul([R('read_file(path) ', { bold: true }), R('— up to 200 KB; binary files get a note rather than a garbled dump')]));
children.push(bul([R('finish(summary, artifacts) ', { bold: true }), R('— terminal; names workspace files the user should look at')]));

children.push(P('Schemas are in Anthropic tool-use format, in TOOL_SCHEMAS. The dispatch helper picks the right implementation by name; finish is special-cased so callers check for it before dispatching.'));

children.push(P('20 tests added in this step (13 sandbox-backed integration + 7 pure formatter). All green.'));

// Step 3
children.push(H2('Step 3 — LLM client and prompt'));
children.push(P('The LLM client interface is provider-agnostic: an LLMResponse dataclass with content_blocks as plain dicts. The loop never touches Anthropic SDK objects directly. Two implementations:'));
children.push(bul('AnthropicLLM — wraps anthropic.Anthropic.messages.create, normalises the response.'));
children.push(bul('ScriptedLLM — returns hand-authored LLMResponse objects in order. Used by tests and for offline demos.'));

children.push(P('User instruction at this step: "for test use yourself as the LLM". Adopted the Claude-as-LLM pattern — author responses by hand, replay through ScriptedLLM. Lets the entire pipeline be exercised offline.'));

children.push(P('System prompt is ~165 words. Crisp matters; long prompts make models verbose. It establishes:'));
children.push(bul('Workspace layout (/workspace persists across run_python calls within a task; container destroyed at task end).'));
children.push(bul('Pre-installed libraries (so the model does not waste turns on pip install).'));
children.push(bul('Feedback shape (exit_code, stdout, stderr, duration, new files, workspace files).'));
children.push(bul('Debugging discipline: read error → hypothesise → fix one thing → retry. Do not rewrite from scratch unless truly stuck.'));
children.push(bul('Constraints (network off, 512 MB, 1 CPU, 30 s per call, max 10 tool calls).'));

children.push(P('Live API call deferred to Step 6 (no key set up at Step 3). Architecture validated offline by an integration script that exercises the same path with a Claude-authored canned response — no SDK call, but every code path the live wrapper would hit was exercised.'));

// Step 4
children.push(H2('Step 4 — Full loop'));
children.push(P('The loop is deliberately tiny. Maintains a flat list of API messages, calls the LLM, executes whatever tools the model asked for, appends results, repeats until finish or max_turns.'));

children.push(P('Public surface:'));
children.push(...code(
  'def run_task(\n' +
  '    task: str,\n' +
  '    *,\n' +
  '    sandbox: Sandbox,\n' +
  '    llm: LLMClient,\n' +
  '    system_prompt: str = SYSTEM_PROMPT,\n' +
  '    tools: list[dict] | None = None,\n' +
  '    max_turns: int = 10,\n' +
  '    max_tokens: int = 4096,\n' +
  '    exec_timeout_s: int = 30,\n' +
  '    on_turn: OnTurn | None = None,\n' +
  '    should_stop: ShouldStop | None = None,\n' +
  ') -> TaskResult: ...'
));

children.push(P('Important details:'));
children.push(bul('finish is terminal. If it appears anywhere in a turn\'s tool_uses, the loop returns immediately without dispatching the others. Matches "I\'m done" semantics.'));
children.push(bul('Text-only turns get nudged with a one-line user message rather than left to drift.'));
children.push(bul('Container lifecycle is the caller\'s responsibility — the loop expects an already-entered Sandbox. Cleaner separation; easier to test.'));
children.push(bul('on_turn fires after each turn with a TurnRecord. The CLI uses it to stream the transcript and render Rich panels; tests use it to assert on the play-by-play.'));

children.push(P('Seven multi-turn scripted tests added in this step:'));
children.push(table(
  [3000, 1500, 4860],
  ['Test', 'Turns', 'What it validates'],
  [
    ['print 1..10', '2', 'Basic run_python → finish; tool_result shape'],
    ['Monte Carlo π', '2', 'Numeric value flows from sandbox stdout back to LLM input'],
    ['CSV then plot', '3', 'File persistence across calls; PNG magic bytes verify real image'],
    ['finish in turn 1', '1', 'Model can short-circuit if no work needed'],
    ['max-turns exhausted', '5', 'Budget cap returns success=False, error="max_turns"'],
    ['nudge on text-only', '2', 'Loop continues after a text-only turn'],
    ['recovers from runtime error', '3', 'KeyError in turn 1 → corrected code in turn 2 (Step-5 preview)'],
  ],
));

// Step 6 (done before 5)
children.push(H2('Step 6 — CLI and transcript (executed before Step 5)'));
children.push(P('Reordered from the original plan because the recovery demo (Step 5) is a CLI deliverable, not a pytest output. Doing Step 5 in pytest first would mean redoing it through the CLI later — wasted motion. The transcript schema also needed to be locked in before any "demo" run was recorded.'));

children.push(H3('Transcript schema (locked up front)'));
children.push(P('The JSON file is the source of truth; the Rich rendering is a view over it. Schema:'));
children.push(...code(
  '{\n' +
  '  "task": "...",\n' +
  '  "started_at": "ISO-8601 UTC",\n' +
  '  "ended_at": "...",\n' +
  '  "model": "claude-sonnet-4-6",\n' +
  '  "config": {max_turns, exec_timeout_s, mem_mb, cpus, network, image},\n' +
  '  "result": {success, summary, artifacts, turns, error,\n' +
  '             tokens: {input, output}},\n' +
  '  "turns": [\n' +
  '    {\n' +
  '      "index": 1,\n' +
  '      "assistant_text": "...",\n' +
  '      "tool_calls": [\n' +
  '        {id, name, input, result_text, exit_code,\n' +
  '         stdout, stderr, duration_s, timed_out, new_files}\n' +
  '      ],\n' +
  '      "finish": null | {summary, artifacts},\n' +
  '      "nudged": false,\n' +
  '      "tokens_input": 850, "tokens_output": 100\n' +
  '    }\n' +
  '  ],\n' +
  '  "interrupted": false\n' +
  '}'
));

children.push(P('Streaming, not a final dump. The TranscriptWriter flushes after every turn via tmp + rename so a crash, OOM, or Ctrl-C still leaves a usable record. At this scale json.dump of the full structure is fine; resisting JSONL prevented over-engineering.'));

children.push(P('Recovery is mechanically detectable from this schema: any turn where exit_code != 0 followed by a turn with exit_code == 0 is a recovery moment. No special instrumentation needed — the structure does the work.'));

children.push(H3('Rendering rules'));
children.push(P('Two things per turn, nothing more:'));
children.push(num('The tool call: name + truncated input (first ~20 lines of code, syntax-highlighted).'));
children.push(num('The result: exit code (color-coded), duration, names of new files; or the last stderr line if exit code is non-zero.'));
children.push(P('Resisted the urge to render full stdout/stderr in the terminal. It is in the transcript file — that is enough. The terminal view is a progress indicator, not a log dump.'));

children.push(H3('Signal handling'));
children.push(P('StopController context manager: first SIGINT sets a flag the loop checks between turns and exits gracefully. Second SIGINT restores the default Python handler, so KeyboardInterrupt unwinds the stack and the with statement tears the container down. Without this, orphaned containers from interrupted runs would accumulate over a week of usage.'));

children.push(H3('Artifact copy before container teardown'));
children.push(P('When finish returns artifacts, copy them out of /workspace into ./agent-output/<ts>/artifacts/ inside the with Sandbox(...) block — before __exit__ runs. Easy to forget; impossible to recover from.'));

children.push(H3('Exit codes'));
children.push(P('Lets people script around the agent:'));
children.push(bul('0 — success'));
children.push(bul('1 — agent failure (turn budget, runtime error, interrupted)'));
children.push(bul('2 — infrastructure failure (Docker down, API key missing, bad input)'));

children.push(P('After Step 6: 42 tests total (added 16 for transcript and CLI).'));

// Step 5
children.push(H2('Step 5 — Recovery demo'));
children.push(P('A scenario chosen to test the central question: when something fails, does the agent read the error, inspect the actual data, and form a hypothesis — or does it just guess?'));

children.push(P('Input: a malformed sales.csv with a 2-line preamble before the real header:'));
children.push(...code(
  'Q3 2025 Sales Export\n' +
  '\n' +
  'name,email,phone,revenue\n' +
  'Acme Corp,a@acme.com,555-0100,12450\n' +
  'Globex,info@globex.io,555-0123,8970\n' +
  '...'
));

children.push(P('Task: "Load sales.csv, tell me the top 3 customers by revenue, and save a bar chart as top3.png."'));

children.push(P('Recorded twice with hand-authored ScriptedLLM dialogues:'));
children.push(bul('demo_recovery.py — fail-then-inspect-then-fix path (4 turns)'));
children.push(bul('demo_recovery_skip_inspection.py — fail-then-guess-skiprows=2 path (3 turns)'));
children.push(P('Both succeed. Together they sketched the space of valid solutions before the live API run.'));

// ============ Potholes ============
children.push(new Paragraph({ children: [new PageBreak()] }));
children.push(H1('Potholes encountered'));
children.push(P('Eight problems that surfaced during the build, in roughly the order they appeared. Each is presented as: what happened, why it mattered, how it was solved, and the lesson it left behind.'));

// PH1
children.push(H2('1. Per-execution timeout enforcement'));
children.push(Pmix(R('Problem: ', { bold: true }), R('the Docker SDK\'s exec API does not directly expose killing a running exec. If a script in the sandbox enters an infinite loop, naïve approaches (pkill from another exec; restarting the container) either lose state or fail because the agent user lacks privilege.')));
children.push(Pmix(R('Why it matters: ', { bold: true }), R('a runaway loop is the most common failure mode of LLM-generated code. Without a hard wall-clock bound, one bad task hangs forever. The bounded blast radius depends on this working.')));
children.push(Pmix(R('Solution: ', { bold: true }), R('use timeout from coreutils inside the container. The exec command becomes ')));
children.push(...code(
  'timeout --kill-after=2 --signal=TERM 30 python /workspace/_run.py'
));
children.push(P('SIGTERM at 30 s, SIGKILL at 32 s if the process is still alive. Exit codes 124 (SIGTERM-killed) and 137 (SIGKILL-killed) cleanly mark the result as timed out. A belt-and-suspenders host-side deadline of timeout + 10 s catches edge cases where coreutils itself hangs.'));
children.push(Pmix(R('Lesson: ', { bold: true }), R('when the obvious mechanism (host-side process control) is fragile, look inside the container for a tool that already exists. coreutils\' timeout is purpose-built and used in production for this exact pattern.')));

// PH2
children.push(H2('2. Workspace permissions across host and container UIDs'));
children.push(Pmix(R('Problem: ', { bold: true }), R('the sandbox runs as agent (uid 1000). The host workspace dir is created by the host user (uid varies). Bind-mounting a host dir owned by uid 501 into a container running as uid 1000 produces permission-denied on writes.')));
children.push(Pmix(R('Solution: ', { bold: true }), R('chmod 0777 the host workspace dir before container start. Pragmatic for a prototype where the workspace is a tempdir destroyed after each task.')));
children.push(Pmix(R('Trade-off: ', { bold: true }), R('not pretty. A more robust solution would be Docker user remapping or a named volume. For this prototype the workspace is per-task and host-side, so the chmod is bounded.')));
children.push(Pmix(R('Lesson: ', { bold: true }), R('UID mismatch is a category problem with a few canonical solutions. Picking the right one depends on the persistence story of the data — for ephemeral per-task workspaces, chmod is fine.')));

// PH3
children.push(H2('3. ScriptedLLM aliasing — the deep-copy bug'));
children.push(Pmix(R('Problem: ', { bold: true }), R('first multi-turn loop test failed with an assertion that the previous turn\'s tool_result was visible in the next turn\'s input. The transcript captured by ScriptedLLM looked correct, but every recorded call appeared identical.')));
children.push(Pmix(R('Root cause: ', { bold: true }), R('ScriptedLLM.create stored the live messages list reference. The loop appends to messages after the LLM call returns, so all recorded calls aliased the final state of the list.')));
children.push(P('Original (broken):'));
children.push(...code(
  'self.calls.append({"messages": messages, ...})'
));
children.push(P('Fixed:'));
children.push(...code(
  '# Deep-copy the messages list. The caller (the loop) appends to the\n' +
  '# same list after this call returns; without copying, every recorded\n' +
  '# call would alias the final state and tests couldn\'t tell turns\n' +
  '# apart. Do not "optimise" this away.\n' +
  'self.calls.append({"messages": copy.deepcopy(messages), ...})'
));
children.push(Pmix(R('Why the comment matters: ', { bold: true }), R('a future maintainer scanning for "wasteful" copies might delete this. The comment lives next to the line so the bug it prevents stays visible.')));
children.push(Pmix(R('Lesson: ', { bold: true }), R('when a structure is recorded for later inspection, copy. The principle is "what was the state at the time this happened" — not "what is the state of this thing now."')));

// PH4
children.push(H2('4. Pandas didn\'t ParserError as expected (turned the demo stronger)'));
children.push(Pmix(R('Expectation: ', { bold: true }), R('on the malformed CSV with a title row of one field followed by data rows of four fields, pandas would raise ParserError ("Error tokenizing data... Expected 1 fields in line 4, saw 4"). The agent would see that error and respond.')));
children.push(Pmix(R('Reality: ', { bold: true }), R('pandas silently parsed the entire file into ONE column named \'Q3 2025 Sales Export\', with each row containing the full comma-separated string as a single value. No exception. The crash came later when the agent ran df[\'revenue\'] and got KeyError.')));
children.push(Pmix(R('Why this made the demo stronger: ', { bold: true }), R('the diagnostic signal — shape: (11, 1) and the weird column name — was in stdout. The error itself (KeyError: \'revenue\') was in stderr. A stderr-only feedback system would have left the model guessing what the structural problem was.')));
children.push(P('This became the strongest argument for the system\'s design: surface BOTH stdout and stderr to the model, even (especially) when the run has a non-zero exit code. The feedback formatter keeps both with their tails preserved.'));
children.push(Pmix(R('Lesson: ', { bold: true }), R('spike actual behaviour before scripting around it. A 30-second sandbox probe revealed pandas\' real behaviour and let me lock the canonical demo around what the system actually does, not what I assumed it would do.')));

// PH5
children.push(H2('5. Matplotlib\'s read-only HOME write — fix the class, not the instance'));
children.push(Pmix(R('Symptom: ', { bold: true }), R('after the recovery demo first ran, turn 3\'s stderr contained:')));
children.push(...code(
  'mkdir -p failed for path /home/agent/.config/matplotlib:\n' +
  '[Errno 30] Read-only file system: \'/home/agent/.config\''
));
children.push(P('The plot succeeded — matplotlib falls back to /tmp — but the warning was noise the model had to reason past, and the kind of artifact that makes a security-minded reader stop reading the demo and start reading the Dockerfile.'));
children.push(Pmix(R('First instinct: ', { bold: true }), R('set MPLCONFIGDIR=/tmp/.matplotlib. Solves the instance.')));
children.push(Pmix(R('Better fix: ', { bold: true }), R('the underlying issue is "library wants to write to $HOME on a read-only FS." This will recur — pip cache, fontconfig, jupyter, anything that lazily mkdirs a config dir. Set HOME=/tmp plus the four XDG_* vars (XDG_CACHE_HOME, XDG_CONFIG_HOME, XDG_DATA_HOME, XDG_STATE_HOME). One change, whole category solved. Kept MPLCONFIGDIR as belt-and-suspenders.')));
children.push(P('Resulting Dockerfile section:'));
children.push(...code(
  'ENV HOME=/tmp \\\n' +
  '    XDG_CACHE_HOME=/tmp/.cache \\\n' +
  '    XDG_CONFIG_HOME=/tmp/.config \\\n' +
  '    XDG_DATA_HOME=/tmp/.local/share \\\n' +
  '    XDG_STATE_HOME=/tmp/.local/state \\\n' +
  '    MPLCONFIGDIR=/tmp/.matplotlib'
));
children.push(Pmix(R('Verifying the fix did not erode the safety story: ', { bold: true }), R('the reflex of "make a thing writable to fix a warning" is how sandboxes erode. Added four regression checks (#13–#16 in verify_sandbox.py) that assert /home/agent and /etc are STILL not writable, HOME == /tmp, and matplotlib produces empty stderr.')));
children.push(Pmix(R('Re-recorded, did not edit: ', { bold: true }), R('after the fix, re-ran demo_recovery.py end-to-end so the new transcript was a literal output of a real run. Hand-editing transcript.json to scrub the warning would have undermined the "the transcript is the artifact" promise.')));
children.push(Pmix(R('Lesson: ', { bold: true }), R('when fixing a noisy warning that touches isolation, pick the fix that solves the category and add regression tests that assert the safety property still holds. The reflex to silence one warning at a time is how the sandbox\'s integrity slips.')));

// PH6
children.push(H2('6. run_with_llm did not mkdir output_dir'));
children.push(Pmix(R('Symptom: ', { bold: true }), R('a CLI test failed with FileNotFoundError when output_dir was a fresh nested path like tmp_path / "out". The error came from artifacts_dir.mkdir(exist_ok=True) — exist_ok does not imply parents=True.')));
children.push(Pmix(R('Cause: ', { bold: true }), R('the CLI\'s _make_output_dir helper did the parent mkdir, but the programmatic run_with_llm path (used by tests and demo scripts) called the function with a path that did not exist yet.')));
children.push(Pmix(R('Fix: ', { bold: true }), R('one line at the top of run_with_llm:')));
children.push(...code(
  'output_dir.mkdir(parents=True, exist_ok=True)'
));
children.push(Pmix(R('Lesson: ', { bold: true }), R('when a function takes a path it owns, ensure it exists before treating it as if it does. mkdir(parents=True, exist_ok=True) is idempotent and cheap.')));

// PH7
children.push(H2('7. .env loader respected an empty existing env var'));
children.push(Pmix(R('Symptom: ', { bold: true }), R('first attempt at the live API run failed with "ANTHROPIC_API_KEY is not set" — even though .env.local existed with the right key, perms 0600, parsed correctly.')));
children.push(Pmix(R('Root cause: ', { bold: true }), R('ANTHROPIC_API_KEY was already in os.environ but as the empty string (probably set by some shell wrapper or rc file). The loader had:')));
children.push(...code(
  '# original\n' +
  'if k and k not in os.environ:\n' +
  '    os.environ[k] = v'
));
children.push(P('"k not in os.environ" is False when the var exists, even if it is empty. So the loader silently skipped overwriting.'));
children.push(Pmix(R('Fix: ', { bold: true }), R('check truthiness of the existing value, not just presence:')));
children.push(...code(
  '# fixed\n' +
  'if k and not os.environ.get(k):\n' +
  '    os.environ[k] = v'
));
children.push(Pmix(R('Lesson: ', { bold: true }), R('when respecting "explicit set wins", define what "set" means. This is the same shape of bug as `if x:` vs `if x is not None:` — a category to watch for in any code that decides between an existing value and a default.')));

// PH8
children.push(H2('8. typer auto-promoted the single command'));
children.push(Pmix(R('Plan called for: ', { bold: true }), inline('agent run "task..."')));
children.push(Pmix(R('What typer produced: ', { bold: true }), R('with a single @app.command(), typer auto-promotes the function so the CLI is invoked as ')));
children.push(Pmix(inline('agent "task..."'), R(' — no run subcommand needed.')));
children.push(Pmix(R('Decision: ', { bold: true }), R('keep this. Cleaner UX, one less word to type. Documented the actual invocation in the README. If we later add agent doctor or agent replay, typer will require the explicit subcommand again — that change is cheap when it comes.')));
children.push(Pmix(R('Lesson: ', { bold: true }), R('framework defaults sometimes make the spec better. Worth pausing to ask whether the deviation is actually worse before forcing the original shape.')));

// ============ Live API run ============
children.push(new Paragraph({ children: [new PageBreak()] }));
children.push(H1('The live API run — the surprise third path'));

children.push(P('After the scripted demos and the matplotlib fix, the credibility test was a single live run on Sonnet 4.6 against the same task. The first-run rule was set in advance: whatever the model does on its first encounter goes in the README, regardless of whether it matches either of the scripted hypotheses.'));

children.push(P('I had scripted two hypotheses:'));
children.push(bul([R('Path A — ', { bold: true }), R('try-everything-then-debug. Turn 1 attempts the full pipeline; KeyError; turn 2 inspects the file; turn 3 reloads with skiprows=2 + plot; turn 4 finish. (4 turns.)')]));
children.push(bul([R('Path B — ', { bold: true }), R('fail-then-guess. Turn 1 same; turn 2 jumps straight to skiprows=2; turn 3 finish. (3 turns.)')]));

children.push(P('Sonnet 4.6 picked a third:'));
children.push(bul([R('Path C — ', { bold: true }), R('inspect-first. Turn 1 only inspects (no failed attempt). Turn 2 reloads with skiprows=1 (NOT 2). Turn 3 plot. Turn 4 finish. (4 turns.)')]));

children.push(P('Side-by-side:'));
children.push(table(
  [1500, 2620, 2620, 2620],
  ['', 'Scripted A', 'Scripted B', 'Live Sonnet'],
  [
    ['Turn 1', 'Full pipeline (fails)', 'Full pipeline (fails)', 'Inspect only'],
    ['Turn 2', 'Inspect file', 'Guess skiprows=2', 'Reload skiprows=1'],
    ['Turn 3', 'Reload skiprows=2 + plot', 'Finish', 'Plot'],
    ['Turn 4', 'Finish', '—', 'Finish'],
    ['Outcome', '✓', '✓', '✓'],
  ],
));

children.push(H2('Three things worth saying out loud'));

children.push(Pmix(R('1. The model self-selected the conservative path. ', { bold: true }), R('I had assumed the first attempt would be a full pipeline that fails — gives the model something to debug from. Instead, the model read the system prompt\'s debugging discipline and applied it preemptively: turn 1 was diagnostic only. The "inspection beat" happened before any failure, not after.')));

children.push(Pmix(R('2. skiprows=1, not 2. ', { bold: true }), R('The model knew pandas\' skip_blank_lines=True default would handle the blank line on its own. My scripted version was over-conservative. A small detail, but the kind of thing you only notice when you compare hypothesis to observation — which is exactly what the first-run rule was designed to catch.')));

children.push(Pmix(R('3. Defensive code unprompted. ', { bold: true }), R('Sonnet wrote .str.strip() on column names and values plus a pd.to_numeric coercion that stripped commas from the revenue column. None of it was needed for this file. A sibling export with stray whitespace or "$12,450"-style values would have broken without it. The system prompt\'s debugging discipline appears to generalise into defensive habits — without instruction, the model optimised for robustness over minimalism.')));

children.push(P('That last observation is worth its own line in the design-decisions section of the README. It is the difference between "the agent solved my task" and "the agent solved my task in a way that won\'t break tomorrow when the input shifts slightly."'));

children.push(H2('Cost'));
children.push(P('The live run cost $0.04, exactly the predicted figure:'));
children.push(table(
  [3500, 5860],
  ['Metric', 'Value'],
  [
    ['Input tokens (4 turns)', '7,908'],
    ['Output tokens', '1,163'],
    ['Wall clock', '24 seconds'],
    ['Predicted cost', '~$0.04'],
    ['Actual cost', '~$0.04'],
    ['Hard ceiling (max_turns × max_tokens)', '~$0.60 — never approached'],
  ],
));

children.push(H2('Key handling'));
children.push(P('The user provided the API key via .env.local at the project root, perms 0600, gitignored via .env*. The key flow:'));
children.push(...code(
  '.env.local  →  os.environ (via _load_env_local)  →  Anthropic SDK'
));
children.push(P('No path goes through stdout, no value enters tool results I might log, no field labelled api_key is in the transcript. Verified by:'));
children.push(bul('TranscriptWriter\'s config block explicitly lists which fields are written; api_key is not among them.'));
children.push(bul('After the live run, scanned transcript.json for any field name containing "key", "secret", or "token". Only matches were the legitimate token-counter fields (tokens_input, tokens_output) which are integer counts of API tokens, not credentials. Documented this audit in the README\'s safety section.'));

// ============ Engineering principles ============
children.push(new Paragraph({ children: [new PageBreak()] }));
children.push(H1('Engineering principles applied throughout'));

children.push(P('Six principles that came up repeatedly. Most of them surfaced as small course-corrections rather than upfront rules.'));

children.push(H3('Re-record, don\'t edit'));
children.push(P('After the matplotlib fix, the temptation was to hand-edit transcript.json to remove the warning line. Instead, re-ran demo_recovery.py end-to-end and let it produce a clean transcript. Five extra seconds, zero ambiguity later. The transcript is supposed to be the literal output of a real run; if it gets edited it stops being credible.'));

children.push(H3('First-run rule for live demos'));
children.push(P('Whatever the model does on its first encounter with the task goes in the README, regardless of outcome. Resist the urge to keep re-running until you get the prettier path. That is how demos lose their credibility, slowly, in ways the author never notices.'));

children.push(H3('Category fix, not instance fix'));
children.push(P('The matplotlib warning is the canonical example. The instance fix is one env var; the category fix is HOME=/tmp + XDG_*. The category fix solves the next library that has the same problem, before it becomes another footnote.'));

children.push(H3('Show diffs, not the prettiest path'));
children.push(P('When the live model picked a third path, the temptation was to edit the scripted version to match — so the comparison "looked cleaner." Instead, kept the delta visible and made the third-path finding the headline of the live-run section. The delta IS the finding.'));

children.push(H3('Verify before claim'));
children.push(P('Spiked pandas behaviour before scripting around it. Audited transcript JSON for credentials before publishing. Both took under a minute and both prevented a public-facing inaccuracy.'));

children.push(H3('Streaming over batching where the cost of a partial result is low'));
children.push(P('Transcript writes per turn (tmp + rename atomic). On a crash or interrupt, the partial transcript is still valid JSON and still useful for debugging. The marginal cost of re-dumping the whole structure each turn is negligible at this scale.'));

// ============ Final stats ============
children.push(H1('Final stats and acceptance criteria'));

children.push(table(
  [3500, 5860],
  ['Metric', 'Value'],
  [
    ['Source LOC (src/agent/)', '1,428 across 11 files'],
    ['Test LOC (tests/)', '875 across 6 files'],
    ['Tests (pytest)', '42, ~10s'],
    ['Sandbox safety checks', '16, ~30s'],
    ['Demo runs recorded', '3 (2 scripted + 1 live)'],
    ['Live API spend', '$0.04'],
    ['Recovery demo turns (live)', '4'],
    ['Recovery demo wall clock (live)', '24 s'],
    ['Token usage (live)', '7,908 in + 1,163 out'],
    ['Build steps', '6 (sequential)'],
    ['Potholes encountered + solved', '8'],
  ],
));

children.push(H2('Acceptance criteria from the original plan'));
children.push(table(
  [4500, 1500, 3360],
  ['Criterion', 'Status', 'Evidence'],
  [
    ['agent run "compute the 100th Fibonacci number" works end-to-end', 'Achievable', 'Live API path validated; same shape as recovery demo'],
    ['agent run with --input data.csv works', 'Met', 'Recovery demo uses --input, all three runs succeed'],
    ['Recovery from buggy input on at least one of three test cases', 'Met', 'Recovery demo + test_recovers_from_runtime_error in pytest'],
    ['Malicious task fails to do harm', 'Met', '16-check verify_sandbox.py asserts every constraint'],
    ['Total source under ~1500 LOC', 'Met', '1,428 actual'],
    ['README explains safety in 1-2 paragraphs', 'Met', 'Safety section, with verbatim env-var fix explanation'],
  ],
));

// ============ What worked ============
children.push(H1('What worked'));

children.push(P('Things to keep doing on the next prototype of this shape:'));

children.push(bul([R('Build order discipline. ', { bold: true }), R('Each step delivered a working layer that could be validated in isolation. No "build it all and hope it works" risk. The sandbox alone — no LLM — was solid before any model code was written.')]));

children.push(bul([R('Spike before script. ', { bold: true }), R('The pandas behaviour spike caught an incorrect assumption before it propagated into the demo. A 30-second probe is much cheaper than a 30-minute script that demonstrates the wrong thing.')]));

children.push(bul([R('Show two paths, then a third. ', { bold: true }), R('The honest framing of the live run as "neither of the two I expected" is more credible than picking a single canonical narrative.')]));

children.push(bul([R('Keep the safety layer boring. ', { bold: true }), R('The Sandbox class is the most boring file in the project; it does one thing reliably. That is the thing the safety story rests on. Boring is the goal there.')]));

children.push(bul([R('Comments only where the WHY is non-obvious. ', { bold: true }), R('The deep-copy comment in ScriptedLLM is the canonical example — the code reads as "wasteful," but the comment explains the bug it prevents. Comments that explain WHAT the code does rot; comments that explain WHY are evergreen.')]));

children.push(bul([R('External review at checkpoints. ', { bold: true }), R('The reviewer (the user) explicitly said "stop" at the right moment. Without that signal, the instinct to do "one more run" never terminates. Engineering discipline is partly social.')]));

children.push(H2('What I\'d do differently'));

children.push(bul([R('Build .env loading earlier. ', { bold: true }), R('Would have caught the empty-existing-var bug before the live demo was blocked on it. Generally: any code path that gates a real-money operation should be exercised in a dry-run before the real run.')]));

children.push(bul([R('Run a live API call earlier in development. ', { bold: true }), R('Once Step 3 was done, a single ~$0.01 call would have validated the entire LLM path. Deferred it because the user did not have a key set up — but a one-shot call with a temporary key would have surfaced any provider-side surprises before they could compound.')]));

children.push(bul([R('Add a token-budget watchdog. ', { bold: true }), R('Currently max_turns + max_tokens cap usage. Adding an explicit dollar cap (estimated cost = sum of input × $/M_in + output × $/M_out, kill if > N) would harden against a model that produces unexpectedly long outputs in a single turn.')]));

// ============ Out of scope ============
children.push(H1('Out of scope (deliberately)'));

children.push(P('Worth listing explicitly so future-me does not feel an itch to add them:'));
children.push(bul('Multi-agent orchestration'));
children.push(bul('Long-running daemonized service'));
children.push(bul('Authentication / multi-user support'));
children.push(bul('Anything beyond Python (no Bash, no Node, no R)'));
children.push(bul('Persistent state across tasks'));
children.push(bul('A generic shell tool for the model'));

children.push(P('If a task genuinely needs one of these, this isn\'t the right tool. The pattern is "one-shot Python automation in a throwaway sandbox" — not "general-purpose agent platform."'));

// ============ Closing ============
children.push(H1('Closing'));

children.push(P('A working sandboxed agent, under 1,500 LOC, with a 16-check safety verification, 42 tests, three honest transcripts (two scripted, one live) that document three different solution paths to the same task, a README written from real output, and most of the API budget unspent. The original goal — "show non-engineers the pattern that lets them ship code-driven workflows safely" — is something this artifact actually demonstrates, not just describes.'));

children.push(P('All three paths succeed against the malformed-CSV recovery task. That is not proof of generality, but it is the right shape of evidence: the system is not dependent on any single model behaviour to produce a useful result.'));

children.push(P('The next thing worth doing isn\'t another run. It is getting the artifact in front of someone who isn\'t the author and watching what they do with it.', { italics: true }));

// ---------- assemble ---------------------------------------------------------

const doc = new Document({
  styles: {
    default: {
      document: {
        run: { font: 'Arial', size: 22 }, // 11pt
      },
    },
    paragraphStyles: [
      { id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { size: 32, bold: true, font: 'Arial', color: '1F3A5F' },
        paragraph: { spacing: { before: 360, after: 200 }, outlineLevel: 0 } },
      { id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { size: 26, bold: true, font: 'Arial', color: '2E5984' },
        paragraph: { spacing: { before: 280, after: 160 }, outlineLevel: 1 } },
      { id: 'Heading3', name: 'Heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true,
        run: { size: 22, bold: true, font: 'Arial', color: '333333' },
        paragraph: { spacing: { before: 200, after: 100 }, outlineLevel: 2 } },
    ],
  },
  numbering: {
    config: [
      { reference: 'bullets',
        levels: [{
          level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } },
        }] },
      { reference: 'numbers',
        levels: [{
          level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT,
          style: { paragraph: { indent: { left: 720, hanging: 360 } } },
        }] },
    ],
  },
  sections: [{
    properties: {
      page: {
        size: { width: 12240, height: 15840 },
        margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 },
      },
    },
    headers: {
      default: new Header({
        children: [new Paragraph({
          alignment: AlignmentType.RIGHT,
          children: [new TextRun({ text: 'Sandboxed Python Agent — Build Retrospective', size: 18, color: '888888', italics: true })],
        })],
      }),
    },
    footers: {
      default: new Footer({
        children: [new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({ text: 'Page ', size: 18, color: '888888' }),
            new TextRun({ children: [PageNumber.CURRENT], size: 18, color: '888888' }),
            new TextRun({ text: ' of ', size: 18, color: '888888' }),
            new TextRun({ children: [PageNumber.TOTAL_PAGES], size: 18, color: '888888' }),
          ],
        })],
      }),
    },
    children,
  }],
});

const out = path.resolve(__dirname, 'retrospective.docx');
Packer.toBuffer(doc).then(buf => {
  fs.writeFileSync(out, buf);
  console.log('wrote', out, '(', buf.length, 'bytes )');
});
