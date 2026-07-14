# Executable conformance suite

This directory turns the normative cases in [`conformance-tests.md`](../conformance-tests.md) into an implementation-neutral executable contract. It does not contain a Zenon implementation and does not generate expectations from the implementation under test.

The suite has two independent inputs:

1. immutable JSONL case files and checked-in binary fixtures owned by this specification repository;
2. a thin candidate adapter implementing [`adapter-protocol.md`](./adapter-protocol.md).

The runner sends each call input to the adapter and compares the returned value, raw bytes, exact error, or classified abnormal outcome with the immutable expectation. JSON is only the harness envelope. Consensus bytes are represented as lowercase hexadecimal and JSON-RPC bytes as UTF-8 encoded hexadecimal, so JSON object normalization cannot hide a byte mismatch.

## Commands

Validate case syntax and every fixture checksum without a candidate implementation:

```sh
python3 conformance/run.py validate
```

List cases:

```sh
python3 conformance/run.py list
python3 conformance/run.py list --module 1
```

Run candidate-backed cases:

```sh
python3 conformance/run.py run --adapter '/path/to/candidate-conformance-adapter'
```

Filters are conjunctive:

```sh
python3 conformance/run.py run \
  --adapter '/path/to/candidate-conformance-adapter' \
  --module 7 \
  --id-prefix M7.PRNG
```

The adapter command is split with POSIX shell quoting rules but is executed directly, without a shell. Diagnostic logging belongs on stderr. Stdout must contain only one response JSON object per line.

## Release gates

Passing a subset must never be reported as full conformance.

| Gate | Required evidence | Current status |
|---|---|---|
| 0 — corpus integrity | every checked-in fixture and case checksum/shape passes `validate` | executable now |
| 1 — deterministic primitives | modules 1–3 and 6 pure encodings, hashes, signatures, PRNG, PoW, block hashes | initial executable corpus present; conversion of all prose rows remains required |
| 2 — deterministic state transitions | module 4 ordered patch bytes plus synthetic account/momentum commit and rollback scenarios | protocol defined; composite golden fixtures still incomplete |
| 3 — validation and consensus | ordered first errors, producer election, fork replacement, rollback-after-failure, finality horizon | prose contract present; scenario corpus incomplete |
| 4 — contracts and external protocols | every module-8 transition, raw JSON-RPC bytes, P2P/discovery/RLPx transcripts | prose contract present; deterministic RLPx and full P2P inventory incomplete |
| 5 — historical replay | genesis plus first 10,000 mainnet momentums, per-height hashes/patches/audit digest, restart and rollback checkpoints | release-blocking fixture absent |

“Conforms to the go-zenon behavioral specification” requires every mandatory gate. Until gates 1–4 are fully materialized and gate 5 exists, reports must name the exact case set and gates run.

Machine-readable gate and module status is tracked in [`coverage.json`](./coverage.json). Display it with:

```sh
python3 conformance/run.py status
```

`run --require-full` refuses to start unless every mandatory gate is marked complete. This option is the only runner mode suitable for a future unqualified conformance claim; it intentionally fails today.

## Case ownership and oracle rules

- A case expectation is immutable once published. Correcting one requires pinned source evidence and review of the old and new bytes.
- The candidate must never generate or update expected files.
- A live RPC endpoint is not an oracle.
- Reference probes used to establish new expectations must run against commit `667a69d9e9a418edf7580b08492ba5dcb9efd63a`; only their reviewed output and checksums belong in this final specification repository.
- Every normative `MUST REPLICATE THE BUG` must eventually have a negative discriminator: the intuitive “fixed” behavior must fail the case.
- Every ordered validator must have pairwise competing-failure cases, not only one-invalid-field cases.
- Stateful cases must compare ordered write/delete bytes and the resulting patch hash, not merely final logical state.

## What is executable today

[`cases/fixtures.jsonl`](./cases/fixtures.jsonl) checks the genesis, seeded-PRNG table, and four protobuf fixtures. [`cases/foundation.jsonl`](./cases/foundation.jsonl) provides black-box cases for hash primitives, hash parsing, identity derivation, ABI selection, fixed-width encodings, RLP primitives, protobuf serialization, patch commitment, core block hashes, and seeded PRNG behavior.

The larger prose suite remains normative even where conversion to JSONL is pending. An absent executable row is an evidence gap, not permission to omit the behavior.
