#!/usr/bin/env python3
"""Compare digital VCD traces over their common observation interval."""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


_SCOPE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*\Z")
_REF = re.compile(r"([A-Za-z_][A-Za-z0-9_$]*)(\[[0-9]+(?::[0-9]+)?\])?\Z")
_RANGE = re.compile(r"\[([0-9]+)(?::([0-9]+))?\]\Z")
_TIMESCALE = re.compile(r"(1|10|100)(s|ms|us|ns|ps|fs)\Z")
_TIME_UNITS_FS = {
    "s": 10**15,
    "ms": 10**12,
    "us": 10**9,
    "ns": 10**6,
    "ps": 10**3,
    "fs": 1,
}
_VAR_TYPES = {
    "wire", "reg", "logic", "integer", "parameter", "time", "tri", "tri0",
    "tri1", "wand", "wor", "supply0", "supply1",
}
_SCOPE_TYPES = {"module", "task", "function", "begin", "fork"}
_VALUE_CHARS = frozenset("01xXzZ")
_VECTOR_CHARS = frozenset("01xXzZ")
_MAX_DECIMAL_DIGITS = 1000


class VCDParseError(ValueError):
    """A malformed or unsupported VCD input."""


@dataclass(frozen=True)
class Token:
    value: str
    line: int


@dataclass(frozen=True)
class Signal:
    name: str
    width: int
    identifier: str


@dataclass(frozen=True)
class VCDTrace:
    end_fs: int
    signals: dict[str, Signal]
    id_widths: dict[str, int]
    events: dict[str, tuple[tuple[int, str], ...]]


def _tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    line = 1
    previous_end = 0
    for match in re.finditer(r"[^ \t\r\n\f\v]+", text):
        gap = text[previous_end:match.start()]
        line += gap.count("\n") + gap.count("\r") - gap.count("\r\n")
        tokens.append(Token(match.group(), line))
        previous_end = match.end()
    return tokens


class _Parser:
    def __init__(self, text: str):
        self.tokens = _tokenize(text.removeprefix("\ufeff"))
        self.pos = 0
        self.scopes: list[str] = []
        self.signals: dict[str, Signal] = {}
        self.id_widths: dict[str, int] = {}
        self.raw_events: dict[str, list[tuple[int, str]]] = {}
        self.timescale_fs: int | None = None
        self.end_fs = 0
        self.current_fs = 0

    def error(self, message: str, token: Token | None = None) -> VCDParseError:
        if token is None and self.pos < len(self.tokens):
            token = self.tokens[self.pos]
        if token is None:
            return VCDParseError(message)
        return VCDParseError(f"line {token.line}: {message}")

    def take(self, expected: str | None = None) -> Token:
        if self.pos >= len(self.tokens):
            raise self.error(f"expected {expected or 'token'}, found end of file")
        token = self.tokens[self.pos]
        self.pos += 1
        if expected is not None and token.value != expected:
            raise self.error(f"expected {expected!r}, found {token.value!r}", token)
        return token

    def until_end(self) -> list[Token]:
        contents: list[Token] = []
        while self.pos < len(self.tokens):
            token = self.take()
            if token.value == "$end":
                return contents
            contents.append(token)
        raise self.error("missing $end")

    @staticmethod
    def _valid_identifier(value: str) -> bool:
        return bool(value) and all(33 <= ord(char) <= 126 for char in value)

    def _parse_timescale(self, command: Token) -> None:
        if self.timescale_fs is not None:
            raise self.error("duplicate $timescale", command)
        parts = self.until_end()
        if len(parts) == 1:
            match = _TIMESCALE.fullmatch(parts[0].value)
        elif len(parts) == 2:
            match = _TIMESCALE.fullmatch(parts[0].value + parts[1].value)
        else:
            match = None
        if match is None:
            raise self.error("invalid $timescale; expected 1, 10 or 100 and a supported unit", command)
        self.timescale_fs = int(match.group(1)) * _TIME_UNITS_FS[match.group(2)]

    def _parse_scope(self, command: Token) -> None:
        scope_type = self.take().value
        name = self.take().value
        self.take("$end")
        if scope_type not in _SCOPE_TYPES or not _SCOPE_NAME.fullmatch(name):
            raise self.error("invalid scope type or name", command)
        self.scopes.append(name)

    def _parse_var(self, command: Token) -> None:
        parts = self.until_end()
        if len(parts) not in (4, 5):
            raise self.error("malformed $var declaration", command)
        var_type, width_text, identifier, reference = (item.value for item in parts[:4])
        if var_type not in _VAR_TYPES:
            raise self.error(f"unsupported variable type {var_type!r}", command)
        if (not width_text.isascii() or not width_text.isdecimal()
                or len(width_text) > _MAX_DECIMAL_DIGITS):
            raise self.error("width must be an ASCII decimal integer from 1 to 65536", command)
        width = int(width_text)
        if not 1 <= width <= 65536:
            raise self.error("width must be from 1 to 65536", command)
        if not self._valid_identifier(identifier):
            raise self.error("identifier code must be printable ASCII", command)

        match = _REF.fullmatch(reference)
        if match is None:
            raise self.error(f"invalid reference {reference!r}", command)
        leaf, attached_range = match.groups()
        if len(parts) == 5:
            if attached_range is not None:
                raise self.error("range specified both attached and separately", command)
            range_text = parts[4].value
            range_match = _RANGE.fullmatch(range_text)
            if range_match is None:
                raise self.error(f"invalid range {range_text!r}", command)
            attached_range = range_text
        if attached_range is not None:
            range_match = _RANGE.fullmatch(attached_range)
            assert range_match is not None
            left, right = range_match.groups()
            if len(left) > _MAX_DECIMAL_DIGITS or (right is not None and len(right) > _MAX_DECIMAL_DIGITS):
                raise self.error("range index is unreasonably long", command)
            range_width = 1 if right is None else abs(int(left) - int(right)) + 1
            if width != range_width:
                raise self.error("declared width does not match range", command)

        name = ".".join((*self.scopes, leaf)) + (attached_range or "")
        if name in self.signals:
            raise self.error(f"duplicate full signal name {name!r}", command)
        prior_width = self.id_widths.get(identifier)
        if prior_width is not None and prior_width != width:
            raise self.error("aliases sharing an identifier must have equal widths", command)
        self.id_widths[identifier] = width
        self.signals[name] = Signal(name, width, identifier)
        self.raw_events.setdefault(identifier, [])

    def _record_value(self, value_token: Token, identifier: Token) -> None:
        id_code = identifier.value
        if id_code not in self.id_widths:
            raise self.error(f"unknown identifier code {id_code!r}", identifier)
        width = self.id_widths[id_code]
        token_value = value_token.value
        if len(token_value) >= 1 and token_value[0] in _VALUE_CHARS:
            if width != 1:
                raise self.error("scalar change used for a non-scalar identifier", value_token)
            value = token_value[0].lower()
        elif len(token_value) >= 2 and token_value[0] in "bB":
            bits = token_value[1:]
            if any(char not in _VECTOR_CHARS for char in bits):
                raise self.error("invalid vector value alphabet", value_token)
            if len(bits) > width:
                raise self.error("vector value exceeds declared width", value_token)
            if not bits:
                raise self.error("empty vector value", value_token)
            value = bits.lower()
            if len(value) < width:
                fill = "x" if value[0] == "x" else "z" if value[0] == "z" else "0"
                value = fill * (width - len(value)) + value
        else:
            raise self.error(f"invalid value change {token_value!r}", value_token)
        self.raw_events[id_code].append((self.current_fs, value))

    def _change(self, token: Token) -> None:
        value = token.value
        if value[0] in _VALUE_CHARS:
            if len(value) == 1:
                raise self.error("scalar change is missing an identifier code", token)
            identifier = Token(value[1:], token.line)
            self._record_value(Token(value[0], token.line), identifier)
            return
        if len(value) >= 2 and value[0] in "bB":
            if any(char not in _VECTOR_CHARS for char in value[1:]):
                raise self.error("invalid vector value alphabet", token)
            identifier = self.take()
            self._record_value(Token(value, token.line), identifier)
            return
        raise self.error(f"unsupported body token {value!r}", token)

    def _parse_timestamp(self, token: Token) -> None:
        digits = token.value[1:]
        if not digits or not digits.isascii() or not digits.isdecimal():
            raise self.error(f"malformed timestamp {token.value!r}", token)
        if len(digits) > _MAX_DECIMAL_DIGITS:
            raise self.error("timestamp is unreasonably long", token)
        ticks = int(digits)
        assert self.timescale_fs is not None
        timestamp = ticks * self.timescale_fs
        if timestamp < self.current_fs:
            raise self.error("timestamps must be nondecreasing", token)
        self.current_fs = timestamp
        self.end_fs = timestamp

    def _parse_body(self) -> None:
        while self.pos < len(self.tokens):
            token = self.take()
            if token.value.startswith("#"):
                self._parse_timestamp(token)
            elif token.value.startswith("$"):
                if token.value == "$comment":
                    self.until_end()
                elif token.value in ("$dumpvars", "$dumpall"):
                    while True:
                        if self.pos >= len(self.tokens):
                            raise self.error("unterminated dump block")
                        item = self.take()
                        if item.value == "$end":
                            break
                        if item.value.startswith("$") or item.value.startswith("#"):
                            raise self.error("only value changes are allowed inside dump blocks", item)
                        self._change(item)
                elif token.value in ("$dumpoff", "$dumpon"):
                    raise self.error(f"unsupported command {token.value}", token)
                else:
                    raise self.error(f"unsupported body command {token.value!r}", token)
            else:
                self._change(token)

    def parse(self) -> VCDTrace:
        if not self.tokens:
            raise VCDParseError("empty input")
        ended = False
        while self.pos < len(self.tokens):
            command = self.take()
            if not command.value.startswith("$"):
                raise self.error(f"expected header command, found {command.value!r}", command)
            if command.value in ("$date", "$version", "$comment"):
                self.until_end()
            elif command.value == "$timescale":
                self._parse_timescale(command)
            elif command.value == "$scope":
                self._parse_scope(command)
            elif command.value == "$upscope":
                self.take("$end")
                if not self.scopes:
                    raise self.error("$upscope without matching $scope", command)
                self.scopes.pop()
            elif command.value == "$var":
                self._parse_var(command)
            elif command.value == "$enddefinitions":
                self.take("$end")
                if self.scopes:
                    raise self.error("unbalanced scope stack at $enddefinitions", command)
                if self.timescale_fs is None:
                    raise self.error("missing $timescale", command)
                if not self.signals:
                    raise self.error("at least one declaration is required", command)
                ended = True
                break
            else:
                raise self.error(f"unsupported header command {command.value!r}", command)
        if not ended:
            raise self.error("missing $enddefinitions")
        self._parse_body()

        events: dict[str, tuple[tuple[int, str], ...]] = {}
        for identifier, changes in self.raw_events.items():
            coalesced: list[tuple[int, str]] = []
            for timestamp, value in changes:
                if coalesced and coalesced[-1][0] == timestamp:
                    coalesced[-1] = (timestamp, value)
                else:
                    coalesced.append((timestamp, value))
            events[identifier] = tuple(coalesced)
        return VCDTrace(self.end_fs, dict(self.signals), dict(self.id_widths), events)


def parse_vcd(text: str) -> VCDTrace:
    """Parse the documented strict digital VCD subset into a timeline."""
    if not isinstance(text, str):
        raise TypeError("parse_vcd expects text")
    return _Parser(text).parse()


def _signal_result(reference: VCDTrace, candidate: VCDTrace, name: str, horizon: int) -> dict:
    ref_signal = reference.signals[name]
    cand_signal = candidate.signals[name]
    ref_events = reference.events[ref_signal.identifier]
    cand_events = candidate.events[cand_signal.identifier]
    ref_initial = "x" * ref_signal.width
    cand_initial = "x" * cand_signal.width
    ref_index = cand_index = 0

    while ref_index < len(ref_events) and ref_events[ref_index][0] == 0:
        ref_initial = ref_events[ref_index][1]
        ref_index += 1
    while cand_index < len(cand_events) and cand_events[cand_index][0] == 0:
        cand_initial = cand_events[cand_index][1]
        cand_index += 1

    ref_value, cand_value = ref_initial, cand_initial
    mismatch = ref_value != cand_value
    first_divergence = 0 if mismatch else None
    first_ref = ref_value if mismatch else None
    first_cand = cand_value if mismatch else None
    intervals = 1 if mismatch else 0
    duration = 0
    time = 0

    while time < horizon:
        next_time = horizon
        if ref_index < len(ref_events):
            next_time = min(next_time, ref_events[ref_index][0])
        if cand_index < len(cand_events):
            next_time = min(next_time, cand_events[cand_index][0])
        if next_time < time:
            raise AssertionError("event order invariant violated")
        if mismatch:
            duration += next_time - time
        time = next_time
        while ref_index < len(ref_events) and ref_events[ref_index][0] == time:
            ref_value = ref_events[ref_index][1]
            ref_index += 1
        while cand_index < len(cand_events) and cand_events[cand_index][0] == time:
            cand_value = cand_events[cand_index][1]
            cand_index += 1
        next_mismatch = ref_value != cand_value
        if next_mismatch and not mismatch:
            intervals += 1
            if first_divergence is None:
                first_divergence = time
                first_ref, first_cand = ref_value, cand_value
        mismatch = next_mismatch
        if time == horizon:
            break

    return {
        "name": name,
        "width": ref_signal.width,
        "first_divergence_fs": first_divergence,
        "mismatch_duration_fs": duration,
        "mismatch_intervals": intervals,
        "reference_value": first_ref,
        "candidate_value": first_cand,
        "endpoint_mismatch": mismatch,
    }


def compare(
    reference: VCDTrace,
    candidate: VCDTrace,
    signals: Iterable[str] | None = None,
) -> dict:
    """Compare selected full signal names and return the deterministic report model."""
    selected = set(reference.signals) | set(candidate.signals) if signals is None else set(signals)
    if not selected:
        selected = set()
    absent_both = selected - set(reference.signals) - set(candidate.signals)
    if absent_both:
        raise ValueError("selected signal absent from both traces: " + ", ".join(sorted(absent_both)))

    common = set(reference.signals) & set(candidate.signals) & selected
    missing_reference = sorted((set(candidate.signals) - set(reference.signals)) & selected)
    missing_candidate = sorted((set(reference.signals) - set(candidate.signals)) & selected)
    incompatible = [
        {
            "name": name,
            "reference_width": reference.signals[name].width,
            "candidate_width": candidate.signals[name].width,
        }
        for name in sorted(common)
        if reference.signals[name].width != candidate.signals[name].width
    ]
    compatible = [
        name for name in common
        if reference.signals[name].width == candidate.signals[name].width
    ]
    horizon = min(reference.end_fs, candidate.end_fs)
    rows = [_signal_result(reference, candidate, name, horizon) for name in compatible]
    rows.sort(key=lambda row: (
        -row["mismatch_duration_fs"],
        row["first_divergence_fs"] is None,
        row["first_divergence_fs"] if row["first_divergence_fs"] is not None else 0,
        row["name"],
    ))
    first_values = [row["first_divergence_fs"] for row in rows
                    if row["first_divergence_fs"] is not None]
    first_divergence = min(first_values) if first_values else None
    different = sum(row["first_divergence_fs"] is not None for row in rows)
    incomplete = (
        reference.end_fs != candidate.end_fs
        or bool(missing_reference)
        or bool(missing_candidate)
        or bool(incompatible)
        or not rows
    )
    status = "incomplete" if incomplete else "different" if different else "equal"
    return {
        "status": status,
        "reference_end_fs": reference.end_fs,
        "candidate_end_fs": candidate.end_fs,
        "comparison_end_fs": horizon,
        "first_divergence_fs": first_divergence,
        "matched_signals": len(rows),
        "different_signals": different,
        "missing_in_reference": missing_reference,
        "missing_in_candidate": missing_candidate,
        "incompatible_signals": incompatible,
        "signals": rows,
    }


_ROW_KEYS = (
    "name", "width", "first_divergence_fs", "mismatch_duration_fs",
    "mismatch_intervals", "reference_value", "candidate_value", "endpoint_mismatch",
)


def render_json(report: dict) -> str:
    return json.dumps(report, indent=2, ensure_ascii=False) + "\n"


def render_csv(report: dict) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(_ROW_KEYS)
    for row in report["signals"]:
        writer.writerow([
            str(row[key]) if row[key] is not None and key != "endpoint_mismatch"
            else str(row[key]).lower() if key == "endpoint_mismatch"
            else ""
            for key in _ROW_KEYS
        ])
    return output.getvalue()


def render_text(report: dict) -> str:
    lines = [
        "VCD Diverge",
        f"Status: {report['status']}",
        f"Reference end: {report['reference_end_fs']} fs",
        f"Candidate end: {report['candidate_end_fs']} fs",
        f"Comparison end: {report['comparison_end_fs']} fs",
        f"First divergence: {report['first_divergence_fs'] if report['first_divergence_fs'] is not None else 'none'} fs",
        f"Matched signals: {report['matched_signals']}",
        f"Different signals: {report['different_signals']}",
        f"Missing in reference: {', '.join(report['missing_in_reference']) or 'none'}",
        f"Missing in candidate: {', '.join(report['missing_in_candidate']) or 'none'}",
        "Incompatible signals: " + (
            ", ".join(
                f"{item['name']} (reference width {item['reference_width']}, "
                f"candidate width {item['candidate_width']})"
                for item in report["incompatible_signals"]
            ) or "none"
        ),
    ]
    if report["status"] == "incomplete":
        lines.append(
            "Incomplete: only the common observation horizon is compared; "
            "missing or incompatible coverage prevents a complete result."
        )
    for row in report["signals"]:
        lines.extend([
            f"Signal: {row['name']}",
            f"  Width: {row['width']}",
            f"  First divergence: {row['first_divergence_fs'] if row['first_divergence_fs'] is not None else 'none'} fs",
            f"  Mismatch duration: {row['mismatch_duration_fs']} fs",
            f"  Mismatch intervals: {row['mismatch_intervals']}",
            f"  Reference value: {row['reference_value'] if row['reference_value'] is not None else 'none'}",
            f"  Candidate value: {row['candidate_value'] if row['candidate_value'] is not None else 'none'}",
            f"  Endpoint mismatch: {str(row['endpoint_mismatch']).lower()}",
        ])
    return "\n".join(lines) + "\n"


def _read_trace(path: str, role: str) -> VCDTrace:
    file_path = Path(path)
    try:
        if not file_path.is_file():
            raise OSError("not a regular file")
        raw = file_path.read_bytes()
        text = raw.decode("utf-8-sig")
    except (OSError, ValueError) as exc:
        raise ValueError(f"{role}: {exc}") from None
    try:
        return parse_vcd(text)
    except VCDParseError as exc:
        raise ValueError(f"{role}: {exc}") from None


def _argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compare two digital VCD traces over their common observation interval."
    )
    parser.add_argument("reference", help="reference VCD file")
    parser.add_argument("candidate", help="candidate VCD file")
    parser.add_argument("--signal", action="append", default=[], metavar="NAME",
                        help="compare this exact full signal name (repeatable)")
    parser.add_argument("--format", choices=("text", "json", "csv"), default="text")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _argument_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)
    try:
        reference = _read_trace(args.reference, "reference")
        candidate = _read_trace(args.candidate, "candidate")
        selection = list(dict.fromkeys(args.signal)) if args.signal else None
        report = compare(reference, candidate, selection)
    except (ValueError, OSError) as exc:
        try:
            sys.stderr.write(f"vcd-diverge: {exc}\n")
        except OSError:
            pass
        return 2
    output = {
        "text": render_text,
        "json": render_json,
        "csv": render_csv,
    }[args.format](report)
    try:
        sys.stdout.buffer.write(output.encode("utf-8"))
        sys.stdout.buffer.flush()
    except OSError as exc:
        try:
            sys.stderr.write(f"vcd-diverge: stdout: {exc}\n")
        except OSError:
            pass
        return 2
    return 0 if report["status"] == "equal" else 1


if __name__ == "__main__":
    raise SystemExit(main())
