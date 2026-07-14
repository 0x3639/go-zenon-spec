# Candidate adapter protocol, version 1

The adapter is a test boundary, not an implementation architecture. It exposes deterministic operations already defined by the modules so that one immutable corpus can test implementations in any language.

## Transport

- stdin and stdout use UTF-8 JSON Lines: one complete JSON object followed by LF.
- Requests may arrive in any corpus order. Each call is independent unless its operation explicitly defines a session in a future case version.
- The adapter must emit exactly one response for every request and then continue reading until EOF.
- It must not emit banners or logs on stdout. stderr is unrestricted diagnostic output.
- The runner closes stdin after sending the selected cases. The adapter must exit zero after emitting all responses.

## Request

Every request has exactly these fields:

```json
{"schema":"zenon-conformance-adapter/v1","id":"M1.HASH.SHA3.EMPTY","operation":"crypto.hash","input":{"algorithm":"sha3-256","parts_hex":[]}}
```

- `id` is opaque and must be copied byte-for-byte into the response.
- `operation` selects one black-box behavior.
- `input` is the complete typed input defined in the operation catalog below.
- All byte strings are lowercase even-length hexadecimal without `0x`.
- Unsigned integers that can exceed JSON's interoperable exact range are decimal strings. Fields explicitly documented as small integers remain JSON numbers.

Unknown operations must return an error response with exact harness text `unsupported conformance operation`; they must not be silently skipped.

## Response and exact comparison

A successful response is:

```json
{"schema":"zenon-conformance-adapter/v1","id":"M1.HASH.SHA3.EMPTY","outcome":"return","value":"a7ffc6f8...f8434a"}
```

A returned error is:

```json
{"schema":"zenon-conformance-adapter/v1","id":"M1.HASH.PARSE.RAW31","outcome":"error","error":"error hash size 31"}
```

The response must contain exactly `schema`, `id`, `outcome`, and the fields in the case expectation. Extra fields fail. Comparison is structural for the harness JSON, but every consensus or wire byte string inside it is exact.

`outcome` values reserved by version 1 are:

- `return`: normal return; `value` is required.
- `error`: normal returned error; exact `error` text is required.
- `panic`: an unhandled primitive panic tested through an isolated adapter mode; exact normalized panic requirements must be declared by that case.
- `exit`: an isolated process termination; `code`, stdout bytes, stderr bytes, and persisted-state evidence are declared by that case.

The current foundation corpus uses `return` and `error`. Supervisor-recovered VM panics are ordinary protocol errors and therefore use `error` with `supervisor - VM panic`; they are not adapter `panic` outcomes.

## Version-1 operation catalog

The operation names and harness shapes are normative only at the adapter boundary.

| Operation | Input | Returned `value` |
|---|---|---|
| `crypto.hash` | `{algorithm,parts_hex[]}` where algorithm is `sha3-256`, `sha256`, or `keccak-256` | 32-byte lowercase hex |
| `types.hash.parse_raw` | `{bytes_hex}` | `{raw_hex,text}` or exact returned error |
| `types.hash.parse_text` | `{text}` | `{raw_hex,text}` or exact returned error |
| `types.address.from_public_key` | `{public_key_hex}` | `{raw_hex,text}` |
| `types.zts.from_parts` | `{parts_hex[]}` | `{raw_hex,text}` |
| `abi.method_selector` | `{signature}` | 4-byte hex |
| `encoding.uint` | `{width_bits,value}` with decimal-string value | fixed-width big-endian hex |
| `encoding.hash_height` | `{hash_hex,height}` | 40-byte raw hex |
| `rlp.encode` | `{type,value}`; current types are `uint`, `bytes`, `list` | encoded hex or exact error |
| `protobuf.account_block.serialize` | canonical harness account-block record | protobuf hex |
| `protobuf.momentum.serialize` | canonical harness momentum record | protobuf hex |
| `protobuf.election_data.serialize` | canonical harness ElectionData record | protobuf hex |
| `protobuf.consensus_point.serialize` | canonical harness Point record | protobuf hex |
| `storage.patch.commit` | `{ops:[{op,key_hex,value_hex?}]}` in operation order | `{dump_hex,hash_hex}` |
| `core.account_block.compute_hash` | canonical harness account-block record | 32-byte hash hex |
| `core.momentum.compute_hash` | canonical harness momentum record | 32-byte hash hex |
| `consensus.seeded_rand.int63` | `{seed,count}` with signed-decimal seed | array of unsigned decimal strings |
| `consensus.seeded_rand.perm` | `{seed,n}` | integer array |

Canonical harness block records spell every field explicitly. Binary fields are hex, amounts are signed decimal strings or null, and descendants are recursive arrays. These records are not the node's JSON-RPC encoding.

## Required future scenario operations

Gates 2–5 require additional case records, but their evidence shape is fixed now:

- state transition response: ordered `reads`, ordered `writes` (`put`/`delete`, exact key/value hex), `patch_dump_hex`, `changes_hash`, descendant block bytes, and post-state audit digest;
- validation response: accepted or exact first error plus the stage that returned it; no state writes on rejected paths unless the module specifies a partial-write bug;
- RPC response: complete HTTP/WS/IPC response bytes, not parsed JSON;
- P2P response: complete packet/frame bytes and connection state/disconnect reason;
- replay checkpoint: height, every contained block hash/ChangesHash, momentum hash/ChangesHash, patch dump, ordered full-state audit digest, and persistence/restart result.

Those fields prevent a harness from accepting equal final state with different ordered patch history.
