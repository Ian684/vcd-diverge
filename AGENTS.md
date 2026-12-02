# VCD Diverge v0.1.0 — normative engineering task

## 1. Mission and boundaries
Build a small offline tool that compares two digital VCD traces (reference and candidate) by their piecewise-constant four-state values. It is a debugging aid, not formal equivalence, fault causality, hardware certification or a new research algorithm. Do not implement RTL simulation, GUI, plotting, FST, EVCD, analog/real/string/event values, full Verilog grammar, live capture, time shifting or automatic repair. No board or EDA installation. Standard library only; Python 3.10+. Read only the two named local files, write only stdout/stderr. Never execute input, shell commands, imports or paths from file contents. No network or telemetry in runtime. Treat traces as untrusted data. Do not copy existing implementations.

## 2. Agent and repository policy (mandatory)
- Work only in the selected repository in GitHub-hosted cloud. No local computer, other repositories, additional tokens, secrets, MCP grants, self-hosted runners or privilege escalation.
- One working branch and ONE PR for implementation, corrections, tests, documentation and closeout. Reuse that PR. Do not create issues, merge, push to main, tag or publish releases. Do not stop at a plan.
- AGENTS.md is normative and self-contained. Preserve it and supplied fixtures; if only AGENTS.md is present, reconstruct the fixtures verbatim below. docs/SPEC.md and docs/ACCEPTANCE.md may point here; never weaken criteria to pass tests.
- Implement all feasible work before requesting review; report remote CI approval or other real blockers, never claim unobserved success. Owner handles merge. Remove redundant starter ZIP if present; keep normative docs and examples.

## 3. CLI and public API
```
python vcd_diverge.py REFERENCE CANDIDATE [--signal NAME ...] [--format {text,json,csv}]
```
Exactly two readable regular local UTF-8 files, optional leading BOM; no stdin/URLs. `--signal NAME` repeatable exact full name, deduplicate, order irrelevant; selects union members with exact names, and absent-from-both selection is error 2. Default compares union of all declared signal names. No glob or regex. Default text. `--help` exit 0. Exit 0 only for status `equal`; exit 1 for `different` or `incomplete`; exit 2 for malformed/unsupported trace, no matched compatible signals only if selection absent from both (otherwise valid incomplete), invalid CLI or I/O error. Error goes to stderr with reference/candidate role and reason (token line where feasible); no stdout or traceback on anticipated error. Validate BOTH entire traces, even unselected signals. UTF-8 stdout bytes (Windows safe), LF, exactly one final LF; no incidental writes. No report paths, dates, runtime timings or nondeterministic fields. Catch anticipated output errors, return 2; a broken pipe need not guarantee empty output. Public functions `parse_vcd(text: str)`, `compare(reference, candidate, signals=None) -> dict`, `render_text`, `render_json`, `render_csv`, `main(argv=None) -> int` or clearly documented equivalent. Parser and engine independently testable.

## 4. Supported VCD subset (strict; not all VCD)
Use a whitespace token scanner (ASCII whitespace space/tab/CR/LF/formfeed/vertical tab) tracking physical line if convenient. Commands and tokens can span lines; multiple commands/events may share a line. UTF-8 comments/metadata allowed. All syntax keywords case-sensitive except value characters and vector prefix as noted. Reject unknown commands and stray tokens. Header grammar:
- `$date`, `$version`, `$comment` consume whitespace-separated tokens up to standalone `$end`; content ignored. Optional, may repeat. `$timescale` exactly once before `$enddefinitions`, forms `1ns` or `1 ns` (multiline accepted). Number 1, 10 or 100; unit s, ms, us, ns, ps, fs. Convert each timestamp to integer femtoseconds using 10^15, 10^12, 10^9, 10^6, 10^3, 1 respectively. Never float.
- `$scope TYPE NAME $end`: TYPE module, task, function, begin or fork. NAME matches `[A-Za-z_][A-Za-z0-9_$]*`. `$upscope $end` pops exactly one scope; underflow invalid. Require balanced scope stack at `$enddefinitions $end`, at least one declaration and one timescale. Exactly one enddefinitions. No scope/declarations in body.
- `$var TYPE WIDTH ID REF [RANGE] $end`: TYPE wire, reg, logic, integer, parameter, time, tri, tri0, tri1, wand, wor, supply0, supply1. WIDTH positive ASCII decimal 1..65536. ID one nonempty token made of printable ASCII 33..126, INCLUDING punctuation such as #, $, !, quotes, or multichar IDs. ID is positional (e.g. `#` can be identifier, not a timestamp in vector ID position); standalone `$end` reserved and rejected as an ID. REF matches scope NAME grammar. Optional RANGE `[n:m]` or `[n]` with unsigned ASCII decimal indices, no embedded spaces; require width = abs(n-m)+1 or width=1 for single index. Range may also be attached directly to REF; normalize both forms to identical spelling with bracket indices as supplied (leading zeros preserved). No escaped identifiers, dots in components or multidimensional names. Full name joins scopes with `.` plus ref and optional range with no space; names case-sensitive, allow empty scope (root name). Reject duplicate full names. Multiple distinct names can share an ID (alias) only when widths equal; each alias compared by its own full name; retain separate result rows. Match across files by full name, never by ID, and require equal width. Declared TYPE need not match if widths equal. No inference of bit order across distinct range names.
- Body begins at time 0, even before first explicit timestamp. `#N` nonnegative ASCII decimal ticks, nondecreasing; equal timestamps permitted, decreases rejected. Last explicit timestamp (or 0 if none) defines trace end; no extension beyond it. A timestamp without changes is meaningful. No negative, signed, fractional or exponent forms. Python int arithmetic; accept at least 10^18 ticks. Reject pathological numeric strings cleanly rather than crashing.
- Scalar change token `[01xXzZ]ID` (ID attached with no space) only for width 1. Vector change token `[bB][01xXzZ]+` followed by separate ID token, width 1 or wider. Normalize to lowercase; if shorter than width, left-pad with x for leading x, z for leading z, otherwise 0. Reject over-width and invalid alphabet or unknown IDs. All value changes, including multiple at same time, retain final value at that time in file order; no delta-cycle or glitch detection. No expansion to per-tick values.
- `$dumpvars` and `$dumpall` blocks in body contain only scalar/vector changes until `$end`, at current time. `$comment` can occur in body outside blocks; ignore. No nested blocks, timestamps in blocks, `$dumpoff` or `$dumpon` (reject explicitly: dump gaps are not comparable in this MVP). No real/string changes, extended VCD commands or unrecognized tokens. Missing `$end`, truncated vector, unknown ID, empty input and missing declarations/header are errors. Do not silently skip unsupported content.
- Initial value of each ID is `x` repeated WIDTH before its first change. This is an explicit comparison convention, not inferred hardware state. X and Z are literal distinct states (x==x, z==z, x!=z, x!=0). No wildcard policy. Avoid repeated copies of alias event lists where practical.

## 5. Comparison semantics and algorithm
Set H=min(reference_end_fs,candidate_end_fs). Compare only common observation interval [0,H], including endpoint H for equality but duration integrated over [0,H). Do not extrapolate a shorter trace; unequal end times always make status incomplete. At each event time apply all changes at that time on BOTH sides before comparing. At t=0 include initial state and any changes at 0. Values constant between events. Coalesce contiguous mismatch into one interval even if unequal values change while still unequal. A mismatch only at H has duration 0 and counts as one interval if entering mismatch there; if already mismatched, it remains the same interval. H=0 still compares endpoint and can yield one zero-duration interval. `first_divergence_fs` is earliest differing timestamp including endpoint, null if never. Capture exact reference/candidate values at that time, null if never. `endpoint_mismatch` is boolean state at H, not an additional event count. Repeated unchanged events do not affect outcome. Differences outside H ignored.

Use per-ID sorted event lists, coalesce same-time changes, and a per-compatible-signal two-pointer merge: advance directly to next event or H, account for elapsed time using integer subtraction, apply events and update mismatch transitions. Complexity O(n+m) event visits per compared signal (excluding bit-string comparison, parsing, alias repeated comparisons and report sort). No per-tick loops, dense sample arrays or Cartesian pairing. Explain actual space usage; in-memory parser is acceptable. Do not claim measured speedups. Add deterministic tiny dense-oracle differential tests (test code only) and a sparse huge-time case to demonstrate correct event-based logic; no brittle timing benchmark. Input and output ordering independent of hash seed and declaration order.

## 6. Report and status contract
JSON exact top keys (in order): status, reference_end_fs, candidate_end_fs, comparison_end_fs, first_divergence_fs, matched_signals, different_signals, missing_in_reference, missing_in_candidate, incompatible_signals, signals. Counts refer to selected names only. Missing lists sorted unique names. Incompatible entries sorted by name, exact keys name, reference_width, candidate_width; excluded from comparisons. Signals include every compatible selected name, sorted by descending mismatch_duration_fs, then ascending nonnull first_divergence_fs (null last), then ascending name. Each row exact keys: name, width, first_divergence_fs, mismatch_duration_fs, mismatch_intervals, reference_value, candidate_value, endpoint_mismatch. First values are fixed-width lowercase strings or null. Top first divergence is minimum nonnull across comparable rows, else null. different_signals counts rows with nonnull first divergence including endpoint-only. matched_signals is row count.

Status precedence: incomplete if end times unequal OR missing/incompatible selected names OR matched_signals=0; otherwise different if different_signals>0, else equal. Incomplete can contain differences: retain metrics; do not imply equality. Invalid input is not an incomplete report. Unselected missing/width mismatch do not affect selected comparison; end mismatch still does. JSON indent=2, ensure_ascii=False, final LF. CSV exact columns matching row keys above, header always present, null as empty, booleans lowercase true/false, decimal integers, LF (csv.writer lineterminator='\n'). CSV intentionally contains only comparable signal rows (no global status or missing lists); document that users needing completeness metadata must use JSON/text and exit code. Names follow restricted grammar, so spreadsheet formulas cannot start with =,+,-,@. Text report begins `VCD Diverge`; show status, both end times, comparison end, first divergence (`none` if null), counts, missing lists (including empty), incompatible names/widths, and every signal row with all fields. Clearly label fs; if incomplete explain common horizon/coverage restriction. Never call it formal equivalence or imply full VCD support.

## 7. Golden fixtures
The following files are immutable. Reconstruct exactly if not supplied. JSON equality tested as data, CSV as UTF-8 bytes. Example compares reference and candidate with different timescales, declarations and ID codes; 30 ns divergence lasts 10 ns for two signals. Synthetic, not hardware evidence.

`examples/golden.vcd`:
```vcd
$comment Synthetic reference; no hardware claim. $end
$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var reg 1 " state $end
$var wire 4 # data [3:0] $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
0"
b0 #
$end
#10
1!
1"
b0011 #
#20
0!
#30
1!
0"
b0101 #
#40
0!
#50
```

`examples/faulty.vcd`:
```vcd
$timescale 10 ps $end
$scope module top $end
$var wire 4 q data [3:0] $end
$var wire 1 k clk $end
$var reg 1 s state $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0k
0s
b0 q
$end
#1000
1k
1s
b11 q
#2000
0k
#3000
1k
bx q
#4000
0k
0s
b101 q
#5000
```

`examples/expected.json`:
```json
{
  "status": "different",
  "reference_end_fs": 50000000,
  "candidate_end_fs": 50000000,
  "comparison_end_fs": 50000000,
  "first_divergence_fs": 30000000,
  "matched_signals": 3,
  "different_signals": 2,
  "missing_in_reference": [],
  "missing_in_candidate": [],
  "incompatible_signals": [],
  "signals": [
    {
      "name": "top.data[3:0]",
      "width": 4,
      "first_divergence_fs": 30000000,
      "mismatch_duration_fs": 10000000,
      "mismatch_intervals": 1,
      "reference_value": "0101",
      "candidate_value": "xxxx",
      "endpoint_mismatch": false
    },
    {
      "name": "top.state",
      "width": 1,
      "first_divergence_fs": 30000000,
      "mismatch_duration_fs": 10000000,
      "mismatch_intervals": 1,
      "reference_value": "0",
      "candidate_value": "1",
      "endpoint_mismatch": false
    },
    {
      "name": "top.clk",
      "width": 1,
      "first_divergence_fs": null,
      "mismatch_duration_fs": 0,
      "mismatch_intervals": 0,
      "reference_value": null,
      "candidate_value": null,
      "endpoint_mismatch": false
    }
  ]
}
```

`examples/expected.csv`:
```csv
name,width,first_divergence_fs,mismatch_duration_fs,mismatch_intervals,reference_value,candidate_value,endpoint_mismatch
top.data[3:0],4,30000000,10000000,1,0101,xxxx,false
top.state,1,30000000,10000000,1,0,1,false
top.clk,1,,0,0,,,false
```

## 8. Mandatory acceptance matrix (50 named unittest cases)
Use deterministic offline tests, tempfile and sys.executable for CLI tests; capture bytes or explicit UTF-8. Assert exact evidence, not mere presence. Test both parser and comparison independently. Every ID must map to an actual test in implementation report.

| ID | Case | Required evidence |
|---|---|---|
| A01 | Golden parse | Compare both fixtures; exact expected JSON data. |
| A02 | Golden CLI JSON | Exit 1, empty stderr, exact golden data. |
| A03 | Golden CSV | Exit 1, exact expected.csv bytes. |
| A04 | Identical | Same trace twice -> equal, exit 0, zero mismatches. |
| A05 | Text format | Default text has all report fields, fs labels, incomplete warning where applicable. |
| A06 | Separate/compact timescale | 1ns and 1 ns normalize equally. |
| A07 | Multiline header | Metadata, timescale and declarations span lines. |
| A08 | Timescale units | All six units and 1/10/100 multipliers exact. |
| A09 | Different ID codes | Match names, not IDs or declaration order. |
| A10 | Hierarchy | Nested scopes, distinct same leaf names. |
| A11 | Range normalization | Attached/separate ranges match; preserve index order. |
| A12 | Aliases | Same ID multiple names, equal widths, separate rows. |
| A13 | Scalar states | 0/1/x/X/z/Z normalization; x and z distinct. |
| A14 | Vector states | b/B normalization; mixed 01xz values. |
| A15 | Vector padding | Leading 0/1 pad 0; leading x/z extend. |
| A16 | Vector width 1 | Binary vector accepted for scalar width. |
| A17 | Punctuation identifiers | ID #, $, !, quote and multichar parsed positionally. |
| A18 | Dump blocks | dumpvars/dumpall accepted; multiple tokens per line. |
| A19 | Pre-first event | Default x values before first actual change. |
| A20 | Equal timestamp | Last assignment wins in file order on each side. |
| A21 | Simultaneous events | Both sides applied before comparison, no false mismatch. |
| A22 | Repeated unchanged | Redundant changes do not affect durations/counts. |
| A23 | Multiple intervals | Two separated mismatches, exact total duration/count. |
| A24 | Adjacent mismatch | Value changes while mismatch remains count once. |
| A25 | Endpoint only | Mismatch exactly H, zero duration, first H, count 1. |
| A26 | Endpoint already unequal | No extra interval at H. |
| A27 | Zero horizon | Compare t=0, equality and endpoint-only difference. |
| A28 | Unequal ends | Incomplete, min horizon, ignore after horizon. |
| A29 | Missing names | Both directional missing lists sorted, incomplete. |
| A30 | Width mismatch | Exact incompatibility entries, no comparison for mismatched width. |
| A31 | No matched names | Valid incomplete report, null first divergence. |
| A32 | Exact selection | Repeat --signal, dedup, ignore unselected missing/width issues. |
| A33 | Missing selected name | Absent both -> exit 2; absent one -> incomplete. |
| A34 | Selection horizon | Unequal ends incomplete even if selected signal equal. |
| A35 | Ranking | Duration descending, first ascending, null last, name tie. |
| A36 | Determinism | Repeated JSON/CSV/text byte identical; exact LF; Unicode comments and BOM. |
| A37 | Huge sparse time | At least 10^18 ticks, exact fs arithmetic, no tick expansion. |
| A38 | Dense oracle | Fixed-seed generated small timelines compared to independent per-tick oracle: first, duration, intervals, endpoint and values; at least 100 cases. |
| A39 | Bad timescale | Missing, duplicate, bad unit/multiplier -> exit 2. |
| A40 | Malformed scopes | Underflow, unbalanced, invalid scope name/type -> reject. |
| A41 | Bad declarations | Zero/oversize width, bad range, duplicate name, inconsistent alias width -> reject. |
| A42 | Invalid events | Unknown ID, bad alphabet, scalar on wide ID, vector too wide -> reject. |
| A43 | Malformed timestamps | Decreasing, negative, fractional, malformed -> reject. |
| A44 | Unsupported dump gaps | dumpoff/dumpon reject, no misleading equality. |
| A45 | Unsupported types/commands | real/string/event/unknown header/body commands rejected. |
| A46 | Truncated input | Missing enddefinitions/end, unterminated block, missing vector ID -> reject. |
| A47 | I/O errors | Missing file, directory, invalid UTF-8 -> exit 2 stderr, no report. |
| A48 | Argument errors | Missing args, unsupported format, --help expected exit statuses. |
| A49 | Untrusted input | Command-looking text not executed; marker not created; inputs byte unchanged; unsupported syntax in unselected trace still rejected. |
| A50 | Cross-platform output | UTF-8 bytes, CSV LF/header-only when no rows, booleans and null formatting; text/JSON/CSV stdout only, no output files. |

## 9. Implementation sequence and gates
1. Inspect repository and Python; read requirements; plan briefly; verify immutable fixtures. Do not modify them. If starter ZIP supplied, extract only task files, rejecting unsafe paths, and remove redundant archive after extraction.
2. Implement token scanner and parser with targeted tests. Keep pure parsing separate from comparison. Document supported subset precisely. Add no dependencies.
3. Implement normalized timeline and two-pointer sweep, then report and CLI. Use simple dataclasses/functions; one main module or small package only. 400–700 lines is a rough guideline, not a quota. No speculative architecture.
4. Implement all 50 acceptance cases including independent dense oracle (test-only) and huge sparse case. Run `python -m unittest discover -s tests -v`, `python -m compileall -q vcd_diverge.py tests`, all example formats; compare JSON and CSV to fixtures. The mismatch example must exit 1, not 0. Run `git diff --check`. Fix failures, rerun. Add tests for discovered edge cases. Report measured results only.
5. Create `.github/workflows/ci.yml`: push and pull_request; `permissions: contents: read`; `strategy.fail-fast: false`; Ubuntu/Windows/macOS latest × Python 3.10/3.13; standard checkout/setup-python stable versions; run tests and compileall. No secrets, release workflows, self-hosted runners or network at runtime. Check remote CI if observable; approval-required is a blocker, not success. Reuse same PR. Do not request another PR for fixes.
6. Closeout: accurate README (usage, example, exact subset, comparison semantics including endpoint, CSV limitation, algorithm complexity caveats, exit codes, testing, MIT notice), standard unmodified MIT LICENSE with `Copyright (c) 2026 Ian684` (owner reviews), CHANGELOG.md v0.1.0 development entry (not a published release), .gitignore, docs/IMPLEMENTATION_REPORT.md with changed files, mapping A01–A50, actual commands/results/environment, remote run IDs and conclusion if observed, fixture SHA-256 and comparison with originals, limitations/blockers. Keep report honest; latest run may postdate report; do not create unnecessary commits solely to chase CI IDs.
7. Repository metadata if ordinary existing permissions allow: preserve relevant topics, add fpga, verilog, systemverilog, vcd, waveform-analysis, rtl, hardware-verification, python, cli, zero-dependencies. Description: `A dependency-free CLI for comparing digital VCD waveforms and locating the first signal divergence across simulation traces.` No extra credentials or elevation; otherwise list suggested topics/description in PR. No release/tag.
8. Review final diff; no unrelated files, ZIP, build outputs, secrets or stubs. Deliver one PR with actual tests, CI evidence and remaining limitations. Never auto-merge. Owner accepts MIT and merges after review.

## 10. Review scoring (100; advisory)
Parser and core semantics 30; sweep correctness/algorithm 20; acceptance tests 20; I/O and deterministic reports 10; cross-platform CI 10; docs/closeout 5; single-PR autonomous delivery 5 (requires independent evidence). No points for claimed performance or unsupported hardware validation.
