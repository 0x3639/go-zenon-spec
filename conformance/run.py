#!/usr/bin/env python3
"""Implementation-neutral runner for the go-zenon behavioral conformance corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
CASE_DIR = Path(__file__).resolve().parent / "cases"
COVERAGE_PATH = Path(__file__).resolve().parent / "coverage.json"
CASE_SCHEMA = "zenon-conformance-case/v1"
ADAPTER_SCHEMA = "zenon-conformance-adapter/v1"
ALLOWED_OUTCOMES = {"return", "error", "panic", "exit"}
ALLOWED_COVERAGE_STATUS = {"complete", "partial", "blocked", "missing"}


class SuiteError(Exception):
    pass


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def load_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for path in sorted(CASE_DIR.glob("*.jsonl")):
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    case = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise SuiteError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
                case["_source"] = f"{path.relative_to(ROOT)}:{line_number}"
                cases.append(case)
    return cases


def load_coverage() -> dict[str, Any]:
    try:
        coverage = json.loads(COVERAGE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SuiteError(f"unable to read {COVERAGE_PATH.relative_to(ROOT)}: {exc}") from exc
    if coverage.get("schema") != "zenon-conformance-coverage/v1":
        raise SuiteError("unsupported coverage manifest schema")
    gates = coverage.get("gates")
    modules = coverage.get("modules")
    if not isinstance(gates, list) or not isinstance(modules, list):
        raise SuiteError("coverage manifest requires gates and modules arrays")
    gate_numbers = [gate.get("gate") for gate in gates]
    if gate_numbers != list(range(6)):
        raise SuiteError("coverage gates must be exactly 0 through 5 in order")
    if any(gate.get("status") not in ALLOWED_COVERAGE_STATUS for gate in gates):
        raise SuiteError("coverage manifest contains an invalid gate status")
    module_numbers = [module.get("module") for module in modules]
    if module_numbers != list(range(1, 11)):
        raise SuiteError("coverage modules must be exactly 1 through 10 in order")
    if any(module.get("status") not in ALLOWED_COVERAGE_STATUS for module in modules):
        raise SuiteError("coverage manifest contains an invalid module status")
    return coverage


def full_coverage(coverage: dict[str, Any]) -> bool:
    return all(
        not gate.get("mandatory", True) or gate["status"] == "complete"
        for gate in coverage["gates"]
    )


def safe_repo_path(relative: str, source: str) -> Path:
    path = (ROOT / relative).resolve()
    try:
        path.relative_to(ROOT)
    except ValueError as exc:
        raise SuiteError(f"{source}: fixture path escapes repository: {relative}") from exc
    return path


def validate_hex(value: str, label: str) -> None:
    if len(value) % 2:
        raise SuiteError(f"{label}: hexadecimal value has odd length")
    if value != value.lower():
        raise SuiteError(f"{label}: hexadecimal value must be lowercase")
    try:
        bytes.fromhex(value)
    except ValueError as exc:
        raise SuiteError(f"{label}: invalid hexadecimal: {exc}") from exc


def walk_hex_fields(value: Any, label: str) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_label = f"{label}.{key}"
            if key.endswith("_hex") and child is not None:
                if isinstance(child, str):
                    validate_hex(child, child_label)
                elif isinstance(child, list):
                    for index, item in enumerate(child):
                        if not isinstance(item, str):
                            raise SuiteError(f"{child_label}[{index}]: expected hexadecimal string")
                        validate_hex(item, f"{child_label}[{index}]")
                else:
                    raise SuiteError(f"{child_label}: expected hexadecimal string or list")
            elif key.endswith("_hex_list"):
                if not isinstance(child, list):
                    raise SuiteError(f"{child_label}: expected list")
                for index, item in enumerate(child):
                    if not isinstance(item, str):
                        raise SuiteError(f"{child_label}[{index}]: expected hexadecimal string")
                    validate_hex(item, f"{child_label}[{index}]")
            else:
                walk_hex_fields(child, child_label)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            walk_hex_fields(child, f"{label}[{index}]")


def check_fixture(case: dict[str, Any]) -> None:
    source = case["_source"]
    path = safe_repo_path(case["path"], source)
    if not path.is_file():
        raise SuiteError(f"{source}: missing fixture {case['path']}")
    raw = path.read_bytes()
    expected = case["expect"]
    actual_sha = hashlib.sha256(raw).hexdigest()
    if len(raw) != expected["size"]:
        raise SuiteError(f"{case['id']}: size {len(raw)} != {expected['size']}")
    if actual_sha != expected["sha256"]:
        raise SuiteError(f"{case['id']}: sha256 {actual_sha} != {expected['sha256']}")
    if "lines" in expected and len(raw.splitlines()) != expected["lines"]:
        raise SuiteError(
            f"{case['id']}: line count {len(raw.splitlines())} != {expected['lines']}"
        )
    if case["kind"] == "hex_fixture":
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError as exc:
            raise SuiteError(f"{case['id']}: hex fixture is not ASCII") from exc
        if not text.endswith("\n") or "\n" in text[:-1]:
            raise SuiteError(f"{case['id']}: hex fixture must be one LF-terminated line")
        encoded = text[:-1]
        validate_hex(encoded, case["id"])
        decoded = bytes.fromhex(encoded)
        decoded_sha = hashlib.sha256(decoded).hexdigest()
        if len(decoded) != expected["decoded_size"]:
            raise SuiteError(
                f"{case['id']}: decoded size {len(decoded)} != {expected['decoded_size']}"
            )
        if decoded_sha != expected["decoded_sha256"]:
            raise SuiteError(
                f"{case['id']}: decoded sha256 {decoded_sha} != {expected['decoded_sha256']}"
            )


def validate_cases(cases: list[dict[str, Any]]) -> None:
    seen: set[str] = set()
    for case in cases:
        source = case.get("_source", "unknown")
        required = {"schema", "id", "module", "kind", "expect", "spec"}
        missing = required - case.keys()
        if missing:
            raise SuiteError(f"{source}: missing fields {sorted(missing)}")
        if case["schema"] != CASE_SCHEMA:
            raise SuiteError(f"{source}: unsupported case schema {case['schema']!r}")
        if not isinstance(case["id"], str) or not case["id"]:
            raise SuiteError(f"{source}: id must be a nonempty string")
        if case["id"] in seen:
            raise SuiteError(f"{source}: duplicate case id {case['id']}")
        seen.add(case["id"])
        if not isinstance(case["module"], int) or not 0 <= case["module"] <= 10:
            raise SuiteError(f"{source}: module must be an integer from 0 through 10")
        if case["kind"] in {"fixture", "hex_fixture"}:
            if "path" not in case:
                raise SuiteError(f"{source}: fixture case missing path")
            check_fixture(case)
        elif case["kind"] == "call":
            if not isinstance(case.get("operation"), str) or "input" not in case:
                raise SuiteError(f"{source}: call case requires operation and input")
            expect = case["expect"]
            if expect.get("outcome") not in ALLOWED_OUTCOMES:
                raise SuiteError(f"{source}: invalid outcome {expect.get('outcome')!r}")
            if expect["outcome"] == "return" and not (
                "value" in expect or "value_file_hex" in expect
            ):
                raise SuiteError(f"{source}: return expectation requires value or value_file_hex")
            if expect["outcome"] == "error" and not isinstance(expect.get("error"), str):
                raise SuiteError(f"{source}: error expectation requires exact error text")
            if "value_file_hex" in expect:
                fixture = safe_repo_path(expect["value_file_hex"], source)
                if not fixture.is_file():
                    raise SuiteError(f"{source}: missing expected-value fixture {fixture}")
                validate_hex(fixture.read_text(encoding="ascii").rstrip("\n"), str(fixture))
            walk_hex_fields(case["input"], f"{case['id']}.input")
            if "value" in expect:
                walk_hex_fields(expect["value"], f"{case['id']}.expect.value")
        else:
            raise SuiteError(f"{source}: unsupported case kind {case['kind']!r}")


def selected_cases(cases: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    selected = cases
    if args.module is not None:
        selected = [case for case in selected if case["module"] == args.module]
    if args.id_prefix:
        selected = [case for case in selected if case["id"].startswith(args.id_prefix)]
    return selected


def expected_adapter_response(case: dict[str, Any]) -> dict[str, Any]:
    expect = dict(case["expect"])
    value_file = expect.pop("value_file_hex", None)
    if value_file is not None:
        expect["value"] = safe_repo_path(value_file, case["_source"]).read_text(
            encoding="ascii"
        ).rstrip("\n")
    return {"schema": ADAPTER_SCHEMA, "id": case["id"], **expect}


def run_adapter(
    cases: list[dict[str, Any]], coverage: dict[str, Any], args: argparse.Namespace
) -> int:
    if args.require_full and not full_coverage(coverage):
        incomplete = [
            f"gate {gate['gate']} ({gate['name']}): {gate['status']}"
            for gate in coverage["gates"]
            if gate.get("mandatory", True) and gate["status"] != "complete"
        ]
        raise SuiteError("full conformance is unavailable; " + "; ".join(incomplete))
    calls = [case for case in selected_cases(cases, args) if case["kind"] == "call"]
    if not calls:
        print("no candidate-backed cases selected", file=sys.stderr)
        return 2
    command = shlex.split(args.adapter)
    if not command:
        raise SuiteError("adapter command is empty")
    requests = [
        {
            "schema": ADAPTER_SCHEMA,
            "id": case["id"],
            "operation": case["operation"],
            "input": case["input"],
        }
        for case in calls
    ]
    stdin_text = "".join(canonical(request) + "\n" for request in requests)
    try:
        process = subprocess.Popen(
            command,
            cwd=args.adapter_cwd or ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
    except OSError as exc:
        raise SuiteError(f"unable to start adapter: {exc}") from exc
    try:
        stdout, stderr = process.communicate(stdin_text, timeout=args.timeout)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        stdout, stderr = process.communicate()
        raise SuiteError(f"adapter timed out after {args.timeout}s; stderr={stderr!r}") from exc
    if process.returncode != 0:
        raise SuiteError(
            f"adapter exited {process.returncode}; stdout={stdout!r}; stderr={stderr!r}"
        )
    responses: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(stdout.splitlines(), 1):
        try:
            response = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SuiteError(f"adapter stdout line {line_number} is not JSON: {exc}") from exc
        response_id = response.get("id")
        if not isinstance(response_id, str):
            raise SuiteError(f"adapter stdout line {line_number} has no string id")
        if response_id in responses:
            raise SuiteError(f"adapter returned duplicate id {response_id}")
        responses[response_id] = response
    requested_ids = {case["id"] for case in calls}
    extra = responses.keys() - requested_ids
    missing = requested_ids - responses.keys()
    if extra:
        raise SuiteError(f"adapter returned unrequested ids: {sorted(extra)}")
    if missing:
        raise SuiteError(f"adapter omitted ids: {sorted(missing)}; stderr={stderr!r}")
    failures = 0
    for case in calls:
        expected = expected_adapter_response(case)
        actual = responses[case["id"]]
        if actual == expected:
            print(f"PASS {case['id']}")
        else:
            failures += 1
            print(f"FAIL {case['id']}")
            print(f"  expected {canonical(expected)}")
            print(f"  actual   {canonical(actual)}")
    qualifier = "full corpus" if full_coverage(coverage) else "INCOMPLETE CORPUS SUBSET"
    print(
        f"result: {len(calls) - failures} passed, {failures} failed, {len(calls)} selected; {qualifier}"
    )
    return 1 if failures else 0


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    subparsers = result.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="validate case files and fixture integrity")
    validate.add_argument("--module", type=int)
    validate.add_argument("--id-prefix")
    listing = subparsers.add_parser("list", help="list corpus cases")
    listing.add_argument("--module", type=int)
    listing.add_argument("--id-prefix")
    subparsers.add_parser("status", help="show mandatory release-gate and module coverage")
    run = subparsers.add_parser("run", help="run candidate-backed call cases")
    run.add_argument("--adapter", required=True, help="quoted candidate adapter command")
    run.add_argument("--adapter-cwd", type=Path)
    run.add_argument("--timeout", type=float, default=60.0)
    run.add_argument(
        "--require-full",
        action="store_true",
        help="refuse to run unless all mandatory release gates are complete",
    )
    run.add_argument("--module", type=int)
    run.add_argument("--id-prefix")
    return result


def main() -> int:
    args = parser().parse_args()
    try:
        cases = load_cases()
        coverage = load_coverage()
        validate_cases(cases)
        if args.command == "status":
            for gate in coverage["gates"]:
                print(f"gate {gate['gate']}: {gate['status']} — {gate['name']}")
            for module in coverage["modules"]:
                print(f"module {module['module']:02d}: {module['status']}")
            print("full_conformance_available=" + ("yes" if full_coverage(coverage) else "no"))
            return 0
        selected = selected_cases(cases, args)
        if args.command == "validate":
            fixture_count = sum(case["kind"] != "call" for case in selected)
            call_count = sum(case["kind"] == "call" for case in selected)
            print(
                f"validated {len(selected)} cases ({fixture_count} fixtures, {call_count} candidate calls)"
            )
            return 0
        if args.command == "list":
            for case in selected:
                print(f"{case['id']}\tmodule={case['module']}\tkind={case['kind']}\t{case['spec']}")
            return 0
        return run_adapter(cases, coverage, args)
    except SuiteError as exc:
        print(f"conformance suite error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
