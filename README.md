# go-zenon behavioral specification

This repository is the implementation-independent behavioral contract for the Zenon Network “Network of Momentum” full node. It describes the observable behavior of [`zenon-network/go-zenon`](https://github.com/zenon-network/go-zenon) at commit [`667a69d9e9a418edf7580b08492ba5dcb9efd63a`](https://github.com/zenon-network/go-zenon/commit/667a69d9e9a418edf7580b08492ba5dcb9efd63a) (v0.0.8).

The objective is byte-exact compatibility: identical hashes, serialized bytes, ordered state patches, `ChangesHash` values, validation decisions and first errors, consensus outcomes, embedded-contract transitions, JSON-RPC responses, and P2P messages. Historical quirks and bugs identified as normative must be reproduced.

## Specification modules

Read the modules in order:

1. [Cryptography and hashing](./module-01-crypto-hashing.md)
2. [Serialization and encoding](./module-02-serialization-encoding.md)
3. [Core types and account chains](./module-03-core-types-account-chains.md)
4. [Storage and state database](./module-04-storage-state-db.md)
5. [Block and momentum validation](./module-05-validation.md)
6. [Plasma and PoW](./module-06-plasma-pow.md)
7. [Consensus, production, fork choice, and finality](./module-07-consensus.md)
8. [Embedded contracts](./module-08-embedded-contracts.md)
9. [JSON-RPC](./module-09-json-rpc.md)
10. [P2P, handshake, propagation, and sync](./module-10-p2p.md)

Supporting contracts:

- [Conformance test requirements](./conformance-tests.md)
- [Executable conformance corpus](./conformance/README.md)
- [Divergence risk register](./divergence-risks.md)
- [Normative fixtures and checksums](./fixtures/README.md)

## Conformance commands

The executable suite uses only the Python standard library and a language-neutral JSONL adapter protocol.

```sh
python3 conformance/run.py validate
python3 conformance/run.py status
python3 conformance/run.py run --adapter '/path/to/candidate-conformance-adapter'
```

The current executable corpus validates 41 records: six immutable fixture checks and 35 candidate-backed foundation cases. It is intentionally marked incomplete. `--require-full` refuses an unqualified conformance run until every mandatory gate in [`conformance/coverage.json`](./conformance/coverage.json) is complete.

## Current limitations

This repository does **not** yet certify an implementation as fully consensus-compatible. The following release-blocking evidence remains unavailable or incompletely materialized:

- the first 10,000 mainnet detailed momentums and per-height replay manifest;
- complete state-transition and rollback scenario fixtures;
- executable validation-precedence and fork-choice scenarios;
- complete embedded-contract, JSON-RPC, and P2P scenario corpora;
- a deterministic RLPx transcript and EIP-8 negative fixture;
- a comprehensive P2P source-entrypoint inventory.

Passing the current foundation corpus must be reported as an incomplete subset, never as full node conformance.

## Authority and change control

For behavior represented here, this repository is the implementation contract. When correcting or extending it:

1. pin evidence to the reference commit above;
2. preserve bug-compatible observable behavior;
3. include exact source citations for nontrivial claims;
4. add or update an immutable conformance vector;
5. never generate expected values from the implementation under test or a live RPC endpoint.

There is no Merkle state root in go-zenon. Consensus commits the ordered database patch through `ChangesHash = SHA3-256(Patch.Dump())`; the full-state verification digest defined by this specification is diagnostic only.
