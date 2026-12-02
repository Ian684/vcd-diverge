# Implementation report

## Delivered scope

Implemented the strict digital VCD subset, exact integer-femtosecond time
normalization, shared per-identifier event timelines, per-signal two-pointer
sweep, deterministic divergence ranking, and text/JSON/CSV CLI reports.
Documented supported behavior and limitations, added an MIT license, v0.1.0
development changelog, six-environment GitHub Actions matrix, and 50 named
acceptance methods. The starter ZIP and obsolete `START_HERE.md` were removed.

The normative `AGENTS.md`, `.github/copilot-instructions.md`, `docs/SPEC.md`,
`docs/ACCEPTANCE.md`, and example fixtures are retained. The four golden
example files were compared byte-for-byte against their copies in the supplied
archive before that archive was removed.

## Changed files

- `vcd_diverge.py` — parser, comparison engine, renderers, and CLI.
- `tests/test_acceptance.py` — all 50 acceptance methods, including the dense
  oracle and sparse huge-time case.
- `README.md`, `LICENSE`, `CHANGELOG.md` — product and project documentation.
- `.github/workflows/ci.yml` — six-job OS/Python matrix.
- `.gitattributes`, `.gitignore` — stable LF text checkout and Python artifact
  exclusions.
- `docs/IMPLEMENTATION_REPORT.md` — this verification and closeout record.
- `AGENTS.md`, `.github/copilot-instructions.md`, `docs/SPEC.md`,
  `docs/ACCEPTANCE.md`, and the four `examples/*` files — extracted from the
  supplied starter archive and retained unchanged.
- `vcd-diverge-copilot-task.zip` — deleted as redundant. Its
  `START_HERE.md` was not retained because the completed README supersedes the
  starter instructions.

## Acceptance mapping

Every normative ID maps to an actual method in `tests/test_acceptance.py`:

| ID | unittest method |
| --- | --- |
| A01 | `test_A01_golden_parse` |
| A02 | `test_A02_golden_cli_json` |
| A03 | `test_A03_golden_csv` |
| A04 | `test_A04_identical` |
| A05 | `test_A05_text_format` |
| A06 | `test_A06_separate_compact_timescale` |
| A07 | `test_A07_multiline_header` |
| A08 | `test_A08_timescale_units` |
| A09 | `test_A09_different_id_codes` |
| A10 | `test_A10_hierarchy` |
| A11 | `test_A11_range_normalization` |
| A12 | `test_A12_aliases` |
| A13 | `test_A13_scalar_states` |
| A14 | `test_A14_vector_states` |
| A15 | `test_A15_vector_padding` |
| A16 | `test_A16_vector_width_one` |
| A17 | `test_A17_punctuation_identifiers` |
| A18 | `test_A18_dump_blocks` |
| A19 | `test_A19_pre_first_event` |
| A20 | `test_A20_equal_timestamp` |
| A21 | `test_A21_simultaneous_events` |
| A22 | `test_A22_repeated_unchanged` |
| A23 | `test_A23_multiple_intervals` |
| A24 | `test_A24_adjacent_mismatch` |
| A25 | `test_A25_endpoint_only` |
| A26 | `test_A26_endpoint_already_unequal` |
| A27 | `test_A27_zero_horizon` |
| A28 | `test_A28_unequal_ends` |
| A29 | `test_A29_missing_names` |
| A30 | `test_A30_width_mismatch` |
| A31 | `test_A31_no_matched_names` |
| A32 | `test_A32_exact_selection` |
| A33 | `test_A33_missing_selected_name` |
| A34 | `test_A34_selection_horizon` |
| A35 | `test_A35_ranking` |
| A36 | `test_A36_determinism` |
| A37 | `test_A37_huge_sparse_time` |
| A38 | `test_A38_dense_oracle` |
| A39 | `test_A39_bad_timescale` |
| A40 | `test_A40_malformed_scopes` |
| A41 | `test_A41_bad_declarations` |
| A42 | `test_A42_invalid_events` |
| A43 | `test_A43_malformed_timestamps` |
| A44 | `test_A44_unsupported_dump_gaps` |
| A45 | `test_A45_unsupported_types_commands` |
| A46 | `test_A46_truncated_input` |
| A47 | `test_A47_io_errors` |
| A48 | `test_A48_argument_errors` |
| A49 | `test_A49_untrusted_input` |
| A50 | `test_A50_cross_platform_output` |

`test_A38_dense_oracle` compares 120 fixed-seed timelines against a separate
per-tick oracle. `test_A37_huge_sparse_time` verifies exact duration and first
divergence for a sparse timeline ending at `10^18` ticks.

## Verification performed

Environment: Linux, Python 3.12.3.

| Command/check | Result |
| --- | --- |
| `python3 -m unittest discover -s tests -v` | 50 tests passed |
| `python3 -m compileall -q vcd_diverge.py tests` | Passed |
| `git diff --check` | Passed |
| Golden example in text, JSON, and CSV formats | Each exited 1 with empty stderr and one final LF |
| Golden JSON comparison | Exact JSON data match |
| Golden CSV comparison | Exact UTF-8 bytes match |
| Golden fixture comparison to archive originals | All four files byte-identical |

Fixture SHA-256:

| File | SHA-256 |
| --- | --- |
| `examples/golden.vcd` | `46be1e0caf377dcbaf8cd22d375dba4e85ce37cd1dc1839f2e52f91c854710b8` |
| `examples/faulty.vcd` | `b55f4d39f1a352777ecd3d1cf2e983474cf78fb2c77eacc2b8a55039d163a18d` |
| `examples/expected.json` | `b2c8ae4c28d4fb726bc6fd4f3f7c4e7219aefb68bf637eb66b6d2a2f0eef3f45` |
| `examples/expected.csv` | `6253208f81ee148a8d5152dc4d877415b02e0a369373a1ae48811bd4f5c09dc2` |

## CI, metadata, and limitations

`.github/workflows/ci.yml` defines six jobs: Ubuntu, Windows, and macOS with
Python 3.10 and 3.13, on both push and pull request. **Remote CI has not yet
been triggered or observed at the time this report was prepared**; local
Linux/Python results do not substitute for those platform runs. This report
must be updated with actual run IDs and conclusions if GitHub runs are
observable; approval-required runs must be reported as blocked, not passed.

The repository description and all ten recommended topics were already
present and match the requested metadata. No runtime network access,
additional dependencies, release workflow, tag, or published release was
added. Remaining product limitations are the intentionally narrow VCD subset,
in-memory parsing, and the fact that comparison is a debugging aid rather than
formal equivalence or hardware validation.
