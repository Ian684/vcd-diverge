from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from vcd_diverge import (
    VCDParseError,
    compare,
    parse_vcd,
    render_text,
)


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "vcd_diverge.py"
GOLDEN_JSON = ROOT / "examples" / "expected.json"
GOLDEN_CSV = ROOT / "examples" / "expected.csv"
GOLDEN_REF = ROOT / "examples" / "golden.vcd"
GOLDEN_CANDIDATE = ROOT / "examples" / "faulty.vcd"
CSV_HEADER = (
    b"name,width,first_divergence_fs,mismatch_duration_fs,mismatch_intervals,"
    b"reference_value,candidate_value,endpoint_mismatch\n"
)


def build(
    declarations: list[str],
    body: str,
    timescale: str = "1 ns",
    *,
    scope: bool = True,
    metadata: str = "",
) -> str:
    scope_start = "$scope module top $end\n" if scope else ""
    scope_end = "$upscope $end\n" if scope else ""
    return (
        metadata
        + f"$timescale {timescale} $end\n"
        + scope_start
        + "\n".join(declarations)
        + "\n"
        + scope_end
        + "$enddefinitions $end\n"
        + body
    )


def scalar_decl(identifier: str = "a", name: str = "sig", width: int = 1,
                kind: str = "wire", range_text: str = "") -> str:
    suffix = f" {range_text}" if range_text else ""
    return f"$var {kind} {width} {identifier} {name}{suffix} $end"


def cli_bytes(
    reference: bytes,
    candidate: bytes,
    *options: str,
    cwd: str | None = None,
) -> subprocess.CompletedProcess[bytes]:
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        ref_path, cand_path = directory / "ref.vcd", directory / "cand.vcd"
        ref_path.write_bytes(reference)
        cand_path.write_bytes(candidate)
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(ref_path), str(cand_path), *options],
            cwd=cwd or temporary,
            capture_output=True,
            check=False,
        )


def simple_trace(body: str, *, end: int = 10, value: str = "0") -> str:
    return build(
        [scalar_decl()],
        f"#0\n{value}a\n#{end}\n{body}",
        "1 fs",
    )


class AcceptanceTests(unittest.TestCase):
    def test_A01_golden_parse(self) -> None:
        actual = compare(parse_vcd(GOLDEN_REF.read_text()), parse_vcd(GOLDEN_CANDIDATE.read_text()))
        self.assertEqual(actual, json.loads(GOLDEN_JSON.read_text(encoding="utf-8")))

    def test_A02_golden_cli_json(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(GOLDEN_REF), str(GOLDEN_CANDIDATE), "--format", "json"],
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(json.loads(result.stdout), json.loads(GOLDEN_JSON.read_text(encoding="utf-8")))

    def test_A03_golden_csv(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), str(GOLDEN_REF), str(GOLDEN_CANDIDATE), "--format", "csv"],
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout, GOLDEN_CSV.read_bytes())

    def test_A04_identical(self) -> None:
        source = simple_trace("#10\n")
        report = compare(parse_vcd(source), parse_vcd(source))
        result = cli_bytes(source.encode(), source.encode(), "--format", "json")
        self.assertEqual(report["status"], "equal")
        self.assertEqual(report["different_signals"], 0)
        self.assertEqual(report["signals"][0]["mismatch_intervals"], 0)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["status"], "equal")

    def test_A05_text_format(self) -> None:
        reference = build([scalar_decl(), scalar_decl("b", "extra")], "#0\n0a\n#10\n", "1 fs")
        candidate = build([scalar_decl("q"), scalar_decl("r", "other")], "#0\n1q\n#10\n", "1 fs")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        text = render_text(report)
        for field in (
            "VCD Diverge", "Status:", "Reference end:", "Candidate end:",
            "Comparison end:", "First divergence:", "Matched signals:",
            "Different signals:", "Missing in reference:", "Missing in candidate:",
            "Incompatible signals:", "Mismatch duration:", "Mismatch intervals:",
            "Reference value:", "Candidate value:", "Endpoint mismatch:",
            "fs", "Incomplete:",
        ):
            self.assertIn(field, text)

    def test_A06_separate_compact_timescale(self) -> None:
        one = build([scalar_decl()], "#10\n", "1ns")
        two = build([scalar_decl()], "#10\n", "1 ns")
        self.assertEqual(parse_vcd(one).end_fs, 10_000_000)
        self.assertEqual(parse_vcd(two).end_fs, 10_000_000)
        self.assertEqual(compare(parse_vcd(one), parse_vcd(two))["status"], "equal")

    def test_A07_multiline_header(self) -> None:
        source = (
            "$date\nToday is Unicode 測試\n$end\n$version v1\n$end\n"
            "$timescale\n10\nps\n$end\n$scope\nmodule\n top\n$end\n"
            "$var\nwire\n1\na\nsig\n$end\n$upscope\n$end\n"
            "$enddefinitions\n$end\n#2\n"
        )
        trace = parse_vcd(source)
        self.assertEqual(trace.end_fs, 20_000)
        self.assertEqual(list(trace.signals), ["top.sig"])

    def test_A08_timescale_units(self) -> None:
        units = {"s": 10**15, "ms": 10**12, "us": 10**9,
                 "ns": 10**6, "ps": 10**3, "fs": 1}
        for unit, femtoseconds in units.items():
            for multiplier in (1, 10, 100):
                with self.subTest(unit=unit, multiplier=multiplier):
                    source = build([scalar_decl()], "#1\n", f"{multiplier} {unit}")
                    self.assertEqual(parse_vcd(source).end_fs, multiplier * femtoseconds)

    def test_A09_different_id_codes(self) -> None:
        reference = build([scalar_decl("!", "a"), scalar_decl('"', "b")],
                          "#0\n0!\n1\"\n#10\n")
        candidate = build([scalar_decl("q", "b"), scalar_decl("z", "a")],
                          "#0\n1q\n0z\n#10\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual([row["name"] for row in report["signals"]], ["top.a", "top.b"])
        self.assertEqual(report["different_signals"], 0)

    def test_A10_hierarchy(self) -> None:
        reference = (
            "$timescale 1 fs $end\n$scope module top $end\n"
            "$scope module left $end\n$var wire 1 a leaf $end\n$upscope $end\n"
            "$scope module right $end\n$var wire 1 b leaf $end\n$upscope $end\n"
            "$upscope $end\n$enddefinitions $end\n#2\n"
        )
        trace = parse_vcd(reference)
        self.assertEqual(set(trace.signals), {"top.left.leaf", "top.right.leaf"})

    def test_A11_range_normalization(self) -> None:
        reference = build(["$var wire 4 a bus[03:0] $end"], "#2\n")
        candidate = build(["$var wire 4 q bus [03:0] $end"], "#2\n")
        reversed_range = build(["$var wire 4 q bus [0:03] $end"], "#2\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["matched_signals"], 1)
        self.assertEqual(report["signals"][0]["name"], "top.bus[03:0]")
        self.assertEqual(compare(parse_vcd(reference), parse_vcd(reversed_range))["matched_signals"], 0)

    def test_A12_aliases(self) -> None:
        reference = build([scalar_decl("a", "first"), scalar_decl("a", "second")],
                          "$dumpvars 1a $end\n#5\n")
        candidate = build([scalar_decl("q", "second"), scalar_decl("q", "first")],
                          "$dumpvars 1q $end\n#5\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["matched_signals"], 2)
        self.assertEqual({row["name"] for row in report["signals"]},
                         {"top.first", "top.second"})

    def test_A13_scalar_states(self) -> None:
        values = [("0", "0"), ("1", "1"), ("x", "X"), ("X", "x"), ("z", "Z"), ("Z", "z")]
        for left, right in values:
            with self.subTest(left=left, right=right):
                parsed = parse_vcd(build([scalar_decl()], f"#0\n{left}a\n#1\n"))
                self.assertEqual(parsed.events["a"][0][1], left.lower())
        x_trace = parse_vcd(build([scalar_decl()], "#0\nxa\n#1\n"))
        z_trace = parse_vcd(build([scalar_decl()], "#0\nza\n#1\n"))
        self.assertEqual(compare(x_trace, x_trace)["different_signals"], 0)
        self.assertEqual(compare(x_trace, z_trace)["signals"][0]["reference_value"], "x")

    def test_A14_vector_states(self) -> None:
        trace = parse_vcd(build(["$var logic 4 a bus [3:0] $end"],
                                "$dumpvars B01XZ a $end\n#1\n"))
        self.assertEqual(trace.events["a"], ((0, "01xz"),))

    def test_A15_vector_padding(self) -> None:
        expected = {"0": "0000", "1": "0001", "x": "xxxx", "z": "zzzz"}
        for prefix, padded in expected.items():
            with self.subTest(prefix=prefix):
                source = build(["$var wire 4 a bus [3:0] $end"], f"#0\nb{prefix} a\n#1\n")
                self.assertEqual(parse_vcd(source).events["a"][0][1], padded)

    def test_A16_vector_width_one(self) -> None:
        trace = parse_vcd(build([scalar_decl()], "#0\nb1 a\n#1\n"))
        self.assertEqual(trace.events["a"], ((0, "1"),))

    def test_A17_punctuation_identifiers(self) -> None:
        ids = ["#", "$", "!", '"', "multi"]
        declarations = [scalar_decl(code, f"sig{i}") for i, code in enumerate(ids)]
        body = "#0\n0#\n0$\n0!\n0\"\n0multi\n#1\n"
        trace = parse_vcd(build(declarations, body))
        self.assertEqual(len(trace.events), 5)
        vector = parse_vcd(build(["$var wire 1 # sig $end"], "#0\nb1 #\n#1\n"))
        self.assertEqual(vector.events["#"], ((0, "1"),))

    def test_A18_dump_blocks(self) -> None:
        source = build([scalar_decl(), scalar_decl("b", "other")],
                       "$dumpvars 0a 1b $end $dumpall 1a 0b $end #2\n")
        trace = parse_vcd(source)
        self.assertEqual(trace.events["a"], ((0, "1"),))
        self.assertEqual(trace.events["b"], ((0, "0"),))

    def test_A19_pre_first_event(self) -> None:
        reference = build([scalar_decl()], "#0\n#10\n")
        candidate = build([scalar_decl()], "#0\n1a\n#10\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        row = report["signals"][0]
        self.assertEqual(row["first_divergence_fs"], 0)
        self.assertEqual(row["reference_value"], "x")
        self.assertEqual(row["candidate_value"], "1")
        self.assertEqual(row["mismatch_duration_fs"], 10_000_000)

    def test_A20_equal_timestamp(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#5\n1a\n0a\n#10\n")
        candidate = build([scalar_decl("q")], "#0\n0q\n#5\n0q\n#10\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["signals"][0]["first_divergence_fs"], None)
        self.assertEqual(parse_vcd(reference).events["a"], ((0, "0"), (5_000_000, "0")))

    def test_A21_simultaneous_events(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#5\n1a\n#10\n")
        candidate = build([scalar_decl("q")], "#0\n0q\n#5\n1q\n#10\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["status"], "equal")
        self.assertEqual(report["different_signals"], 0)

    def test_A22_repeated_unchanged(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#2\n0a\n#7\n0a\n#10\n")
        candidate = build([scalar_decl("q")], "#0\n1q\n#10\n")
        row = compare(parse_vcd(reference), parse_vcd(candidate))["signals"][0]
        self.assertEqual(row["mismatch_duration_fs"], 10_000_000)
        self.assertEqual(row["mismatch_intervals"], 1)

    def test_A23_multiple_intervals(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#3\n1a\n#5\n0a\n#7\n1a\n#9\n0a\n#10\n", "1 fs")
        candidate = build([scalar_decl("q")], "#0\n0q\n#10\n", "1 fs")
        row = compare(parse_vcd(reference), parse_vcd(candidate))["signals"][0]
        self.assertEqual(row["mismatch_duration_fs"], 4)
        self.assertEqual(row["mismatch_intervals"], 2)
        self.assertEqual(row["first_divergence_fs"], 3)

    def test_A24_adjacent_mismatch(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#3\n1a\n#10\n", "1 fs")
        candidate = build([scalar_decl("q")], "#0\n1q\n#3\n0q\n#10\n", "1 fs")
        row = compare(parse_vcd(reference), parse_vcd(candidate))["signals"][0]
        self.assertEqual(row["mismatch_duration_fs"], 10)
        self.assertEqual(row["mismatch_intervals"], 1)

    def test_A25_endpoint_only(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#10\n", "1 fs")
        candidate = build([scalar_decl("q")], "#0\n0q\n#10\n1q\n", "1 fs")
        row = compare(parse_vcd(reference), parse_vcd(candidate))["signals"][0]
        self.assertEqual(row["first_divergence_fs"], 10)
        self.assertEqual(row["mismatch_duration_fs"], 0)
        self.assertEqual(row["mismatch_intervals"], 1)
        self.assertTrue(row["endpoint_mismatch"])

    def test_A26_endpoint_already_unequal(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#5\n1a\n#10\n", "1 fs")
        candidate = build([scalar_decl("q")], "#0\n1q\n#5\n0q\n#10\n", "1 fs")
        row = compare(parse_vcd(reference), parse_vcd(candidate))["signals"][0]
        self.assertEqual(row["mismatch_intervals"], 1)
        self.assertTrue(row["endpoint_mismatch"])

    def test_A27_zero_horizon(self) -> None:
        equal = build([scalar_decl()], "")
        different = build([scalar_decl("q")], "#0\n1q\n")
        report = compare(parse_vcd(equal), parse_vcd(equal))
        endpoint = compare(parse_vcd(equal), parse_vcd(different))["signals"][0]
        self.assertEqual(report["comparison_end_fs"], 0)
        self.assertEqual(report["status"], "equal")
        self.assertEqual(endpoint["first_divergence_fs"], 0)
        self.assertEqual(endpoint["mismatch_duration_fs"], 0)
        self.assertEqual(endpoint["mismatch_intervals"], 1)

    def test_A28_unequal_ends(self) -> None:
        reference = build([scalar_decl()], "#0\n0a\n#10\n")
        candidate = build([scalar_decl("q")], "#0\n0q\n#12\n1q\n#20\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["comparison_end_fs"], 10_000_000)
        self.assertEqual(report["different_signals"], 0)

    def test_A29_missing_names(self) -> None:
        reference = build([scalar_decl("a", "z"), scalar_decl("b", "a"),
                           scalar_decl("c", "b")], "#0\n")
        candidate = build([scalar_decl("q", "m"), scalar_decl("r", "b")], "#0\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["missing_in_reference"], ["top.m"])
        self.assertEqual(report["missing_in_candidate"], ["top.a", "top.z"])
        self.assertEqual(report["status"], "incomplete")

    def test_A30_width_mismatch(self) -> None:
        reference = build(["$var wire 1 a sig $end"], "#0\n")
        candidate = build(["$var wire 2 q sig $end"], "#0\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["incompatible_signals"], [{
            "name": "top.sig", "reference_width": 1, "candidate_width": 2,
        }])
        self.assertEqual(report["matched_signals"], 0)

    def test_A31_no_matched_names(self) -> None:
        reference = build([scalar_decl("a", "left")], "#0\n")
        candidate = build([scalar_decl("q", "right")], "#0\n")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["matched_signals"], 0)
        self.assertIsNone(report["first_divergence_fs"])

    def test_A32_exact_selection(self) -> None:
        reference = build([scalar_decl("a", "selected"),
                           "$var wire 1 b other $end"], "#0\n0a\n")
        candidate = build([scalar_decl("q", "selected"),
                           "$var wire 2 r other [1:0] $end"], "#0\n0q\n")
        result = cli_bytes(reference.encode(), candidate.encode(), "--format", "json",
                           "--signal", "top.selected", "--signal", "top.selected")
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["matched_signals"], 1)
        self.assertEqual(report["missing_in_reference"], [])
        self.assertEqual(report["incompatible_signals"], [])

    def test_A33_missing_selected_name(self) -> None:
        source = build([scalar_decl()], "#0\n")
        absent = cli_bytes(source.encode(), source.encode(), "--signal", "top.absent")
        one_side = build([scalar_decl("q", "other")], "#0\n")
        report = compare(parse_vcd(source), parse_vcd(one_side), ["top.sig"])
        self.assertEqual(absent.returncode, 2)
        self.assertEqual(absent.stdout, b"")
        self.assertIn(b"absent from both", absent.stderr)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["missing_in_candidate"], ["top.sig"])

    def test_A34_selection_horizon(self) -> None:
        short = build([scalar_decl()], "#0\n0a\n#5\n")
        long = build([scalar_decl("q")], "#0\n0q\n#10\n")
        report = compare(parse_vcd(short), parse_vcd(long), ["top.sig"])
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["comparison_end_fs"], 5_000_000)

    def test_A35_ranking(self) -> None:
        declarations = [scalar_decl(chr(97 + i), name) for i, name in enumerate("abcde")]
        reference = build(declarations, (
            "#0\n0a\n0b\n0c\n0d\n0e\n"
            "#2\n1a\n1b\n1c\n1e\n"
            "#3\n0e\n"
            "#4\n0a\n"
            "#6\n0b\n0c\n"
            "#10\n"
        ), "1 fs")
        candidate_decls = [scalar_decl(f"q{i}", name) for i, name in enumerate("abcde")]
        candidate = build(candidate_decls, "#0\n0q0\n0q1\n0q2\n0q3\n0q4\n#10\n", "1 fs")
        rows = compare(parse_vcd(reference), parse_vcd(candidate))["signals"]
        self.assertEqual([row["name"] for row in rows],
                         ["top.b", "top.c", "top.a", "top.e", "top.d"])

    def test_A36_determinism(self) -> None:
        bom = b"\xef\xbb\xbf"
        reference = bom + build([scalar_decl()], "#0\n0a\n#5\n", metadata="$comment Unicode 測試 $end\n").encode()
        candidate = build([scalar_decl("q")], "#0\n1q\n#5\n").encode()
        first = cli_bytes(reference, candidate, "--format", "json")
        again = cli_bytes(reference, candidate, "--format", "json")
        self.assertEqual(first.stdout, again.stdout)
        self.assertEqual(first.stdout[-1:], b"\n")
        self.assertNotIn(b"\r\n", first.stdout)
        self.assertEqual(parse_vcd(reference.decode("utf-8-sig")).end_fs, 5_000_000)
        for fmt in ("text", "csv"):
            one = cli_bytes(reference, candidate, "--format", fmt)
            two = cli_bytes(reference, candidate, "--format", fmt)
            self.assertEqual(one.stdout, two.stdout)
            self.assertTrue(one.stdout.endswith(b"\n"))
            self.assertNotIn(b"\r\n", one.stdout)

    def test_A37_huge_sparse_time(self) -> None:
        maximum = 10**18
        reference = build([scalar_decl()], f"#0\n0a\n#1\n1a\n#{maximum}\n", "1 fs")
        candidate = build([scalar_decl("q")], f"#0\n0q\n#{maximum}\n", "1 fs")
        report = compare(parse_vcd(reference), parse_vcd(candidate))
        row = report["signals"][0]
        self.assertEqual(report["reference_end_fs"], maximum)
        self.assertEqual(row["mismatch_duration_fs"], maximum - 1)
        self.assertEqual(row["first_divergence_fs"], 1)

    def test_A38_dense_oracle(self) -> None:
        generator = random.Random(684)
        alphabet = ("0", "1", "x", "z")

        def state_at(events: list[tuple[int, str]], tick: int) -> str:
            state = "x"
            for when, value in events:
                if when > tick:
                    break
                state = value
            return state

        def source(events: list[tuple[int, str]], end: int, code: str) -> str:
            body: list[str] = []
            by_time: dict[int, list[str]] = {}
            for when, value in events:
                by_time.setdefault(when, []).append(value + code)
            body.append("#0")
            for when in sorted(by_time):
                if when != 0:
                    body.append(f"#{when}")
                body.extend(by_time[when])
            body.append(f"#{end}")
            return build([scalar_decl(code)], "\n".join(body) + "\n", "1 fs")

        for case in range(120):
            with self.subTest(case=case):
                ref_end, cand_end = generator.randrange(0, 9), generator.randrange(0, 9)
                ref_events = [(generator.randrange(ref_end + 1), generator.choice(alphabet))
                              for _ in range(generator.randrange(0, 9))]
                cand_events = [(generator.randrange(cand_end + 1), generator.choice(alphabet))
                               for _ in range(generator.randrange(0, 9))]
                ref_events.sort(key=lambda event: event[0])
                cand_events.sort(key=lambda event: event[0])
                horizon = min(ref_end, cand_end)
                comparisons = [
                    (state_at(ref_events, tick), state_at(cand_events, tick))
                    for tick in range(horizon + 1)
                ]
                mismatches = [left != right for left, right in comparisons]
                first = next((tick for tick, mismatch in enumerate(mismatches) if mismatch), None)
                duration = sum(mismatches[:horizon])
                intervals = sum(
                    mismatch and (tick == 0 or not mismatches[tick - 1])
                    for tick, mismatch in enumerate(mismatches)
                )
                expected_values = comparisons[first] if first is not None else (None, None)
                reference = parse_vcd(source(ref_events, ref_end, "a"))
                candidate = parse_vcd(source(cand_events, cand_end, "q"))
                row = compare(reference, candidate)["signals"][0]
                self.assertEqual(row["first_divergence_fs"], first)
                self.assertEqual(row["mismatch_duration_fs"], duration)
                self.assertEqual(row["mismatch_intervals"], intervals)
                self.assertEqual(row["endpoint_mismatch"], mismatches[-1])
                self.assertEqual((row["reference_value"], row["candidate_value"]), expected_values)

    def test_A39_bad_timescale(self) -> None:
        suffix = "$enddefinitions $end\n"
        headers = [
            "$scope module top $end\n$var wire 1 a sig $end\n$upscope $end\n" + suffix,
            "$timescale 1 ns $end\n$timescale 1 ps $end\n" + suffix,
            "$timescale 2 ns $end\n$scope module top $end\n$var wire 1 a sig $end\n$upscope $end\n" + suffix,
            "$timescale 1 ys $end\n$scope module top $end\n$var wire 1 a sig $end\n$upscope $end\n" + suffix,
        ]
        for source in headers:
            with self.subTest(source=source[:30]):
                with self.assertRaises(VCDParseError):
                    parse_vcd(source)
                result = cli_bytes(source.encode(), build([scalar_decl()], "#0\n").encode())
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")

    def test_A40_malformed_scopes(self) -> None:
        tail = "$timescale 1 fs $end\n$enddefinitions $end\n"
        bad = [
            "$upscope $end\n$scope module top $end\n$var wire 1 a sig $end\n$upscope $end\n",
            "$scope module top $end\n$var wire 1 a sig $end\n",
            "$scope class top $end\n$var wire 1 a sig $end\n$upscope $end\n",
            "$scope module 1top $end\n$var wire 1 a sig $end\n$upscope $end\n",
        ]
        for declarations in bad:
            with self.subTest(declarations=declarations):
                with self.assertRaises(VCDParseError):
                    parse_vcd(tail.replace("$timescale", declarations + "$timescale"))

    def test_A41_bad_declarations(self) -> None:
        base = "$timescale 1 fs $end\n$scope module top $end\n"
        leading_zero_width = (
            "$timescale 1 fs $end\n$scope module top $end\n"
            "$var wire 0001 a sig $end\n$upscope $end\n$enddefinitions $end\n"
        )
        self.assertEqual(parse_vcd(leading_zero_width).signals["top.sig"].width, 1)
        invalid_declarations = [
            "$var wire 0 a sig $end\n",
            "$var wire 65537 a sig $end\n",
            "$var wire 2 a sig [3:0] $end\n",
            "$var wire 1 a sig [0:1] $end\n",
            "$var wire 1 a sig [x] $end\n",
            f"$var wire 1 a sig [{'9' * 1001}] $end\n",
            "$var wire 1 a sig $end\n$var wire 1 b sig $end\n",
            "$var wire 1 a first $end\n$var wire 2 a second [1:0] $end\n",
        ]
        for declarations in invalid_declarations:
            with self.subTest(declarations=declarations):
                source = base + declarations + "$upscope $end\n$enddefinitions $end\n"
                with self.assertRaises(VCDParseError):
                    parse_vcd(source)

    def test_A42_invalid_events(self) -> None:
        cases = [
            ("$var wire 1 a sig $end\n", "#0\n0q\n"),
            ("$var wire 1 a sig $end\n", "#0\nb2 a\n"),
            ("$var wire 2 a sig [1:0] $end\n", "#0\n1a\n"),
            ("$var wire 1 a sig $end\n", "#0\nb10 a\n"),
        ]
        for declaration, body in cases:
            with self.subTest(body=body):
                with self.assertRaises(VCDParseError):
                    parse_vcd(build([declaration.rstrip()], body))

    def test_A43_malformed_timestamps(self) -> None:
        for timestamp in ("#-1", "#1.5", "#abc"):
            with self.subTest(timestamp=timestamp):
                with self.assertRaises(VCDParseError):
                    parse_vcd(build([scalar_decl()], f"#2\n{timestamp}\n"))
        with self.assertRaises(VCDParseError):
            parse_vcd(build([scalar_decl()], "#2\n#1\n"))
        with self.assertRaises(VCDParseError):
            parse_vcd(build([scalar_decl()], "#" + ("9" * 1001) + "\n"))

    def test_A44_unsupported_dump_gaps(self) -> None:
        for command in ("$dumpoff $end", "$dumpon $end"):
            with self.subTest(command=command):
                with self.assertRaises(VCDParseError):
                    parse_vcd(build([scalar_decl()], command + "\n"))

    def test_A45_unsupported_types_commands(self) -> None:
        for kind in ("real", "string", "event"):
            with self.subTest(kind=kind):
                with self.assertRaises(VCDParseError):
                    parse_vcd(build([f"$var {kind} 1 a sig $end"], "#0\n"))
        for command in ("$unknown $end", "$comment ok $end\n$foobar"):
            with self.subTest(command=command):
                with self.assertRaises(VCDParseError):
                    parse_vcd(build([scalar_decl()], command))
        with self.assertRaises(VCDParseError):
            parse_vcd("$mystery $end\n" + build([scalar_decl()], "#0\n"))

    def test_A46_truncated_input(self) -> None:
        complete_header = "$timescale 1 fs $end\n$scope module top $end\n$var wire 1 a sig $end\n$upscope $end\n"
        bad = [
            "$timescale 1 fs $end\n$scope module top $end\n$var wire 1 a sig $end\n$upscope $end\n",
            complete_header + "$enddefinitions $end\n$comment never ends",
            complete_header + "$enddefinitions $end\n$dumpvars 0a",
            complete_header + "$enddefinitions $end\n#0\nb1\n",
        ]
        for source in bad:
            with self.subTest(source=source[-30:]):
                with self.assertRaises(VCDParseError):
                    parse_vcd(source)

    def test_A47_io_errors(self) -> None:
        valid = build([scalar_decl()], "#0\n")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ref, cand = root / "ref.vcd", root / "cand.vcd"
            ref.write_bytes(valid.encode())
            cand.write_bytes(valid.encode())
            missing = subprocess.run([sys.executable, str(SCRIPT), str(root / "absent"), str(cand)],
                                     capture_output=True)
            self.assertEqual(missing.returncode, 2)
            self.assertEqual(missing.stdout, b"")
            self.assertIn(b"reference:", missing.stderr)
            is_dir = subprocess.run([sys.executable, str(SCRIPT), str(root), str(cand)],
                                    capture_output=True)
            self.assertEqual(is_dir.returncode, 2)
            self.assertIn(b"reference:", is_dir.stderr)
            ref.write_bytes(b"\xff")
            invalid = subprocess.run([sys.executable, str(SCRIPT), str(ref), str(cand)],
                                     capture_output=True)
            self.assertEqual(invalid.returncode, 2)
            self.assertEqual(invalid.stdout, b"")
            self.assertIn(b"reference:", invalid.stderr)

    def test_A48_argument_errors(self) -> None:
        missing = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True)
        unsupported = subprocess.run(
            [sys.executable, str(SCRIPT), "a", "b", "--format", "xml"],
            capture_output=True,
        )
        help_result = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True)
        self.assertEqual(missing.returncode, 2)
        self.assertEqual(unsupported.returncode, 2)
        self.assertEqual(help_result.returncode, 0)
        self.assertIn(b"usage:", missing.stderr)
        self.assertIn(b"usage:", unsupported.stderr)
        self.assertIn(b"usage:", help_result.stdout)

    def test_A49_untrusted_input(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "executed"
            dangerous_comment = f"$comment __import__('os').system('touch {marker}') $end\n"
            valid_bytes = build([scalar_decl()], "#0\n", metadata=dangerous_comment).encode()
            ref_path, cand_path = root / "ref.vcd", root / "cand.vcd"
            ref_path.write_bytes(valid_bytes)
            cand_path.write_bytes(valid_bytes)
            original_bytes = (ref_path.read_bytes(), cand_path.read_bytes())
            command = [sys.executable, str(SCRIPT), str(ref_path), str(cand_path)]
            result = subprocess.run(command, cwd=directory, capture_output=True)
            self.assertEqual(result.returncode, 0)
            self.assertFalse(marker.exists())
            self.assertTrue(result.stdout.startswith(b"VCD Diverge\n"))
            self.assertEqual((ref_path.read_bytes(), cand_path.read_bytes()), original_bytes)
            bad_candidate = build([scalar_decl()], "$system touch ignored\n")
            cand_path.write_bytes(bad_candidate.encode())
            selected = subprocess.run(
                [*command, "--signal", "top.sig", "--format", "json"],
                cwd=directory,
                capture_output=True,
            )
            self.assertEqual(selected.returncode, 2)
            self.assertEqual(selected.stdout, b"")

    def test_A50_cross_platform_output(self) -> None:
        left = build([scalar_decl()], "#0\n0a\n#2\n", "1 fs")
        right = build([scalar_decl("q", "different")], "#0\n0q\n#2\n", "1 fs")
        no_rows = cli_bytes(left.encode(), right.encode(), "--format", "csv")
        self.assertEqual(no_rows.returncode, 1)
        self.assertEqual(no_rows.stdout, CSV_HEADER)

        same = cli_bytes(left.encode(), left.encode(), "--format", "csv")
        self.assertEqual(same.returncode, 0)
        self.assertEqual(same.stdout.splitlines()[0], CSV_HEADER.rstrip(b"\n"))
        self.assertIn(b"top.sig,1,,0,0,,,false\n", same.stdout)

        ref_endpoint = build([scalar_decl()], "#0\n0a\n#2\n", "1 fs")
        cand_endpoint = build([scalar_decl("q")], "#0\n0q\n#2\n1q\n", "1 fs")
        endpoint = cli_bytes(ref_endpoint.encode(), cand_endpoint.encode(), "--format", "csv")
        self.assertIn(b",2,0,1,0,1,true\n", endpoint.stdout)
        self.assertNotIn(b"\r", endpoint.stdout)
        with tempfile.TemporaryDirectory() as directory:
            before = set(Path(directory).iterdir())
            for fmt in ("text", "json", "csv"):
                stdout = cli_bytes(left.encode(), left.encode(), "--format", fmt, cwd=directory)
                self.assertEqual(stdout.returncode, 0)
                self.assertEqual(set(Path(directory).iterdir()), before)
                self.assertEqual(stdout.stdout[-1:], b"\n")
                self.assertEqual(stdout.stderr, b"")


if __name__ == "__main__":
    unittest.main()
