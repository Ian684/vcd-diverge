<!-- banner:start -->
<p align="center"><img src="docs/images/banner.png" alt="vcd-diverge" width="100%"></p>
<!-- banner:end -->

# VCD Diverge

VCD Diverge is a dependency-free command-line tool for comparing two digital
VCD waveforms and locating signal divergence across simulation traces. It
matches signals by full hierarchical name, not identifier code, and reports
differences over the traces' common observation interval.

This is a debugging aid. It is not formal equivalence, fault causality,
hardware certification, or a full VCD implementation.

<!-- glance:start -->
## At a glance

![vcd-diverge terminal demo](docs/images/demo.gif)

### Quick start

```sh
git clone https://github.com/Ian684/vcd-diverge.git
cd vcd-diverge
python vcd_diverge.py examples/golden.vcd examples/faulty.vcd
python vcd_diverge.py examples/golden.vcd examples/faulty.vcd --format csv
```

### Architecture

![vcd-diverge architecture](docs/images/architecture.svg)

### Example results

![The example traces drawn from the VCD files; the shaded window is the mismatch interval the tool reports.](docs/images/results.svg)

*The example traces drawn from the VCD files; the shaded window is the mismatch interval the tool reports. Generated from the tool's own output on the bundled examples.*

<!-- glance:end -->

## Requirements and usage

Python 3.10 or later; the implementation uses only the Python standard
library.

```text
python vcd_diverge.py REFERENCE CANDIDATE [--signal NAME ...] [--format {text,json,csv}]
```

For example:

```sh
python vcd_diverge.py examples/golden.vcd examples/faulty.vcd --format json
```

The command reads two local, regular UTF-8 files (an optional leading BOM is
accepted) and writes one report to stdout. Diagnostics go to stderr. The
default report is text. Repeat `--signal` to select exact, case-sensitive full
names; duplicates are ignored. Without selection, all declared names in either
trace are considered. A selected name absent from both files is an error.

Exit codes:

| Code | Meaning |
| --- | --- |
| `0` | `equal`: all selected, compatible signals agree and trace end times match |
| `1` | `different` or `incomplete` |
| `2` | Invalid arguments, malformed/unsupported VCD, missing selected name, or I/O/output error |

An incomplete report can still contain useful divergence metrics. It means
the trace ends, missing names, or incompatible widths prevent a complete
comparison; it must not be interpreted as equality.

## Supported VCD subset

The parser accepts `$date`, `$version`, and `$comment` metadata; one
`$timescale`; balanced scopes of type `module`, `task`, `function`, `begin`,
or `fork`; and declarations of type `wire`, `reg`, `logic`, `integer`,
`parameter`, `time`, `tri`, `tri0`, `tri1`, `wand`, `wor`, `supply0`, and
`supply1`. Names use the restricted Verilog-like identifier grammar described
in [the normative specification](AGENTS.md). Ranges may be written attached
to the reference or as the optional separate range token.

The body supports scalar `0`, `1`, `x`, and `z` changes; binary vectors over
those same states; timestamps; `$dumpvars`, `$dumpall`, and body `$comment`.
All six time units (`s`, `ms`, `us`, `ns`, `ps`, `fs`) and multipliers 1, 10,
and 100 are normalized exactly to integer femtoseconds. Vector padding uses
the leading unknown/high-impedance state when present, otherwise zero.
Unchanged initial values are `x` for every bit. `x` and `z` are distinct
literal values.

This deliberately strict MVP rejects unsupported VCD commands, dump gaps
(`$dumpoff`/`$dumpon`), real/string/event changes, escaped identifiers,
multidimensional names, and non-digital values. It does not simulate RTL,
infer bit order between differently named ranges, expand values per tick,
detect delta-cycle glitches, shift traces, or repair input.

## Comparison and reports

Each trace is constant between events. The tool compares from time zero through
the earlier trace end, inclusive for endpoint equality. Mismatch duration is
integrated over the half-open interval before that endpoint. Simultaneous
events on both sides are applied before comparing; contiguous mismatch remains
one interval even if the unequal values change. A mismatch beginning exactly
at the endpoint is reported with zero duration. Unequal trace ends always
produce `incomplete`; data beyond the common horizon is ignored after both
files have been validated.

JSON contains overall status, end times and coverage metadata, missing and
incompatible names, and sorted per-signal results. Text includes the same
summary and every comparable signal row. CSV contains only comparable signal
rows and always emits its header; nulls are empty cells and booleans are
lowercase. Use JSON or text, plus the exit code, when completeness metadata is
needed. CSV alone does not carry global status, missing names, or widths that
were excluded as incompatible.

Signals are ranked by descending mismatch duration, then earliest non-null
first divergence, then name. Reports are deterministic and end with one LF.
No report files, timestamps, timing measurements, or network activity are
produced by the runtime.

## Algorithm and resource use

The parser keeps declarations and per-identifier event timelines in memory.
Aliases share one identifier timeline. For each compatible signal, the
comparison advances two event pointers directly to the next event or common
horizon, integrating elapsed time with integer subtraction. Its sweep takes
O(n + m) event visits per signal, excluding bit-string comparisons, parsing,
alias comparisons, and report sorting; it does not allocate per-tick arrays
or pair every reference event with every candidate event. Peak parser memory
also includes the tokenized input and temporary coalescing data, so it is
linear in input size and event/declaration count.

## Development and verification

Run the deterministic acceptance suite and bytecode compilation from the
repository root:

```sh
python -m unittest discover -s tests -v
python -m compileall -q vcd_diverge.py tests
```

The suite maps all 50 normative criteria to named unittest methods. Its
independent dense reference oracle checks 120 fixed-seed small timelines;
another case checks exact arithmetic at a sparse timestamp of at least
`10^18` ticks. GitHub Actions runs the suite and compilation on Ubuntu,
Windows, and macOS with Python 3.10 and 3.13.

## License

MIT; see [LICENSE](LICENSE). Copyright (c) 2026 Ian684.
