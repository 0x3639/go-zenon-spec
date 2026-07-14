# Normative local fixtures

These files are part of the behavioral contract. A reimplementation must consume the bytes in this directory rather than reconstructing them from documentation or a live network service.

| file | size/entries | SHA-256 | provenance |
|---|---:|---|---|
| `mainnet-genesis.json` | 3,110,907 bytes | `be1ea67ecc33f1effe3bac86c7b23f94916bdc654cbf7db0a80e3244e6038206` | exact bytes between the raw-string delimiters in `chain/genesis/embedded_genesis_string.go` at go-zenon commit `667a69d9e9a418edf7580b08492ba5dcb9efd63a` |
| `go1-rng-cooked-decimal.txt` | 607 signed decimal `int64` values, one per LF-terminated line | `f80ec7acd5eebd12590fc014d67af0b02dc5c18c07bc238bfbd735432055b0fa` | `rngCooked[0]` through `rngCooked[606]` from the Go 1 seeded `math/rand` source; independently checked against the Go 1.20 source used to define Module 7 |
| `populated-account-block.protobuf.hex` | 842 decoded bytes | hex-file SHA-256 `3c2ad6f4ac81ba0dc62365f6468fe16507f16eaa38ec5f64f5615473ed555585`; decoded-byte SHA-256 `feedfb890fdba2b07e4b57db4c61357e31057e94eac68c9b796e1ea8022c296c` | pinned-reference vector; structured input in `conformance/cases/foundation.jsonl` |
| `populated-momentum.protobuf.hex` | 290 decoded bytes | hex-file SHA-256 `4413d8e9bea4c83f7812d61e3157783428b057dfcfb87e569bd03d3888f670d1`; decoded-byte SHA-256 `ade429528d3ad116901641d10fa584bed42d063a9d28844bbdb5bad65123a193` | pinned-reference vector; structured input in `conformance/cases/foundation.jsonl` |
| `election-data.protobuf.hex` | 74 decoded bytes | hex-file SHA-256 `1b158dea062eeefd48241642a765e560fd822a8a8f7cbcde1d70a5a88c672d19`; decoded-byte SHA-256 `0249df926b364e1eef33d271ce8262557443f5c8a8429685ea6e238279cb16fd` | pinned-reference vector; structured input in `conformance/cases/foundation.jsonl` |
| `consensus-point.protobuf.hex` | 89 decoded bytes | hex-file SHA-256 `dd808db57540d34f6e600c9bb4b52f32ee97a982cebf28a2f05e1d599f345184`; decoded-byte SHA-256 `2eec46797af40b03ceb3bd106bf811f738ea03d537781cdf245aaf64fecc5727` | pinned-reference vector; structured input in `conformance/cases/foundation.jsonl` |

`mainnet-genesis.json` excludes the Go declaration, backtick delimiters, and source-file newline. JSON whitespace and object/array order are preserved exactly.

`go1-rng-cooked-decimal.txt` is a language-neutral representation of the normative table. Parse each complete line as a signed base-10 64-bit integer in file order; no commas, brackets, or comments are part of the data.

The `*.protobuf.hex` files contain lowercase hexadecimal plus one final LF. Decode the hexadecimal before feeding it to a protobuf parser; the final LF is not part of the protobuf message.

Verification commands:

```sh
wc -c fixtures/mainnet-genesis.json
wc -l fixtures/go1-rng-cooked-decimal.txt
shasum -a 256 fixtures/mainnet-genesis.json fixtures/go1-rng-cooked-decimal.txt
```
