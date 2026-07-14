# Module 2 — Serialization and encoding

## 1. Scope and precedence

This document specifies the byte encodings used by go-zenon commit `667a69d9e9a418edf7580b08492ba5dcb9efd63a`. There is no single universal encoding:

1. ledger objects and consensus caches use Protocol Buffers v3;
2. ledger hashes use fixed-width raw concatenations, not protobuf;
3. embedded-contract call data and values use Zenon's Ethereum-ABI-derived 32-byte-word codec;
4. RPC uses Go JSON with custom text encoders and an account-block adapter;
5. P2P envelopes use RLP under the rules in section 7 of this document; module 10 completes the message envelopes.

An implementation must select the encoding by context. Reusing protobuf bytes as a hash preimage, or ABI bytes as a database key, is incorrect.

## 2. Primitive byte encodings

### 2.1 Fixed-width integers

Consensus raw concatenations encode `uint32` and `uint64` as unsigned big-endian, exactly 4 and 8 bytes respectively. Decoding `uint64` reads the first eight supplied bytes; if fewer are present it panics with the Go runtime slice-bounds error (`runtime error: index out of range [7] with length N`), a recoverable runtime panic, not a custom message. These helpers are defined at [`common/bytes.go:18-31`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L18-L31).

ABI integers occupy a 32-byte big-endian word and are reduced modulo 2²⁵⁶. Signed fixed-width decoding reads the low 1/2/4/8 bytes and casts that unsigned pattern to two's-complement `int8/int16/int32/int64`; `int256` decoding instead uses unsigned `SetBytes` and therefore cannot produce a negative big integer ([`vm/abi/unpack.go:12-34`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/unpack.go#L12-L34)).

### 2.2 Arbitrary integers

`BigIntToBytes(x)` returns 32-byte left-padded unsigned magnitude. Nil is encoded identically to zero. If the magnitude already exceeds 32 bytes, it is returned untruncated by the padding helper. `BytesToBigInt` treats empty as zero and every nonempty slice as unsigned big-endian magnitude ([`common/bytes.go:33-46`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L33-L46)). Negative signs are not represented by this encoding.

Decimal JSON conversion uses Go `big.Int.SetString(str, 10)`. The accepted grammar is: an optional leading `+` or `-` sign followed by one or more ASCII decimal digits; leading zeros are allowed (`"007"` parses to 7). A leading `-` produces a **negative** big integer that survives parsing (`"amount":"-12345"` unmarshals without error to −12345 and only later meets module 3 magnitude hashing and module 5 amount validation). Anything else—empty text, whitespace anywhere, `0x` prefixes, underscores (base is fixed at 10), or any non-digit—fails the parse and silently becomes zero ([`common/bytes.go:67-74`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L67-L74)).

> **MUST REPLICATE THE BUG — malformed decimal means zero.** Account-block JSON containing `"amount":"garbage"` is not rejected for its amount. It yields amount zero; a later field may still fail. Signed decimal text is *not* malformed: it parses to a signed value. Do not implement this field as an unsigned parser.

### 2.3 Fixed byte types

| Type | Raw size | Text/JSON |
|---|---:|---|
| `Hash` | 32 | 64 lowercase hex, no `0x` |
| `Address` | 20 | original Bech32, HRP `z` |
| `ZenonTokenStandard` | 10 | original Bech32, HRP `zts` |
| `Nonce` | 8 | 16 lowercase hex, no `0x` |
| Ed25519 public key | normally 32 | standard padded Base64 in JSON because it is `[]byte` |
| signature/data | variable | standard padded Base64 in JSON because they are `[]byte` |

Address raw length errors are exactly `error address size  N` with two spaces before the number ([`common/types/address.go:54-60`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L54-L60)). Token-standard errors are `invalid ZTS size error N` ([`common/types/tokenstandard.go:28-33`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/tokenstandard.go#L28-L33)).

Nonce parsing first hex-decodes the entire string; decoding is case-insensitive (`"ABCDEF0123456789"` is accepted and round-trips to lowercase output), while emission is always lowercase. Hex failure returns `failed to decode nonce:` immediately followed by the decoder error. A successfully decoded non-8-byte value returns `invalid nonce length`. Raw nonce deserialization of a non-8-byte slice panics with `invalid nonce length` ([`chain/nom/account_block.go:47-81`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L47-L81)).

### 2.4 Bech32

Formatting converts raw bytes from 8 bits to 5 bits with padding enabled, then applies the original Bech32 (constant-1) checksum; emitted strings are always lowercase. Parsing decodes with the pinned decoder, converts 5 bits to 8 bits with padding also enabled, checks the exact HRP, then checks decoded raw length ([`common/types/address.go:146-171`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L146-L171)). Address HRP mismatch returns `invalid address prefix X`; token HRP mismatch returns `invalid ZTS String prefix X` ([`common/types/address.go:78-90`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L78-L90), [`common/types/tokenstandard.go:54-69`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/tokenstandard.go#L54-L69)).

The pinned decoder is `github.com/btcsuite/btcd/btcutil v1.1.3` `bech32.Decode` ([`btcutil/bech32/bech32.go:264-286`](https://github.com/btcsuite/btcd/blob/btcutil/v1.1.3/btcutil/bech32/bech32.go#L264-L286)), whose contract is normative:

- total string length must be ≤ 90 and ≥ 8, else `invalid bech32 string length N`;
- the string must be entirely lowercase or entirely uppercase (uppercase input is lowercased and accepted; the returned HRP is lowercase); mixed case returns `string not all lowercase or all uppercase`;
- every character must be ASCII 33–126, and data characters must belong to the Bech32 charset; violations return `invalid character not part of charset: N` (decimal byte value). The last `1` is the separator; a missing or position-0 separator returns `invalid separator index N`;
- checksum failure returns `invalid checksum (expected (bech32=X, bech32m=Y), got Z)`, exposing both candidate checksums;
- 5→8 bit conversion uses padding-tolerant `ConvertBits(data, 5, 8, true)` ([`btcutil/bech32/bech32.go:342`](https://github.com/btcsuite/btcd/blob/btcutil/v1.1.3/btcutil/bech32/bech32.go#L342)): excess 5-bit groups—whether their padding bits are zero or nonzero—become an extra trailing byte and are rejected only by the subsequent raw-length check (a 33-group `z` string fails with `error address size  21`, two spaces), never by a padding check.

> **MUST REPLICATE THE BUG — bech32m checksums are accepted.** `bech32.Decode` in the pinned version verifies the checksum against *both* the original Bech32 constant and the Bech32m constant and accepts either. Every address and ZTS therefore has two accepted textual spellings: `ParseAddress("z1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq95cq0t")` (Bech32m checksum) succeeds and yields the same zero address that is always re-emitted in Bech32 form `z1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqsggv2f`. A strict BIP-173-only parser rejects inputs the reference accepts ([`btcutil/bech32/bech32.go:264-286`](https://github.com/btcsuite/btcd/blob/btcutil/v1.1.3/btcutil/bech32/bech32.go#L264-L286)).

No whitespace trimming or prefix normalization is performed beyond these rules.

## 3. Raw hash-preimage encodings

These are not self-describing wire formats.

### 3.1 `HashHeight`

Fields are `Hash [32]byte`, then `Height uint64`. Raw `Bytes()` is `hash32 || height_be64`, exactly 40 bytes ([`common/types/hash_height.go:9-26`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash_height.go#L9-L26)).

### 3.2 `AccountHeader`

Fields are `Address [20]byte`, embedded `HashHeight`. Raw `Bytes()` is unusually ordered `address20 || height_be64 || hash32`, exactly 60 bytes—not address followed by `HashHeight.Bytes()` ([`common/types/account_header.go:9-12`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/account_header.go#L9-L12), [`common/types/account_header.go:41-46`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/account_header.go#L41-L46)).

Worked vector:

- address `z1qph8dkja68pg3g6j4spwk9re0kjdkul0amwqnt`, raw `006e76da5dd1c288a352ac02eb14797da4db73ef`;
- height `10`;
- hash `1dbd7d0b561a41d23c2a469ad42fbd70d5438bae826f6fd607413190c37c363b`;
- bytes `006e76da5dd1c288a352ac02eb14797da4db73ef000000000000000a1dbd7d0b561a41d23c2a469ad42fbd70d5438bae826f6fd607413190c37c363b`.

### 3.3 Momentum content

`MomentumContent` is an ordered list of account-header pointers. Raw bytes are every 60-byte `AccountHeader.Bytes()` concatenated in list order; empty and nil lists both yield empty bytes. Its hash is SHA3-256 of that concatenation ([`chain/nom/momentum_content.go:10-39`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum_content.go#L10-L39)). Canonical construction sorting is module 3.

> **MUST REPLICATE THE BUG — header field order differs by encoding.** Protobuf `HashHeight` logically orders hash before height. The momentum-content hash orders address, height, then hash. Do not derive this preimage by concatenating serialized/protobuf components.

## 4. Protocol Buffers v3 wire contract

The generated runtime is `google.golang.org/protobuf v1.27.1`; messages contain no protobuf maps. Serialization uses ordinary `proto.Marshal`, and decoding uses ordinary `proto.Unmarshal` ([`go.mod:30-52`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/go.mod#L30-L52)). Standard proto3 rules therefore apply: unsigned integers are minimal varints unless declared `fixed32`; zero scalars and empty byte strings are omitted; length-delimited fields are tag, length varint, content; repeated elements preserve slice order; unknown fields are accepted and retained by the generated message runtime.

Decoding is permissive in the standard proto3 ways, verified against the pinned runtime: over-long (non-minimal) varints are accepted (`08 81 00` decodes version = 1); fields may appear in any tag order; a duplicated scalar field takes the last occurrence (`08 01 08 02` decodes version = 2); a duplicated `bytes` field likewise takes the last occurrence (a second `amount` field replaces the first). These bytes are normally self-written database values, but an implementation reading a database produced by the reference node must accept all of them.

### 4.1 Common messages

The authoritative schema is [`common/types/protobuf.proto:1-18`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/protobuf.proto#L1-L18).

| Message | Field number / wire type / value |
|---|---|
| `AddressProto` | 1 / length-delimited / raw address20 |
| `HashProto` | 1 / length-delimited / raw hash32 |
| `HashHeightProto` | 1 / length-delimited / nested `HashProto`; 2 / varint / `uint64 height` |
| `AccountHeaderProto` | 1 / length-delimited / nested `AddressProto`; 2 / length-delimited / nested `HashHeightProto` |

Deserializing a present address/hash wrapper with the wrong byte length panics, not returns an error. Address's panic text incorrectly says `wanted hash size 32` even though it checks address size 20 ([`common/types/address.go:137-143`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L137-L143)). Missing nested message pointers can likewise panic during de-proto conversion.

Worked protobuf vectors:

- `HashHeight(hash above,height=10)`: `0a220a201dbd7d0b561a41d23c2a469ad42fbd70d5438bae826f6fd607413190c37c363b100a`.
- `AccountHeader` above: `0a160a14006e76da5dd1c288a352ac02eb14797da4db73ef12260a220a201dbd7d0b561a41d23c2a469ad42fbd70d5438bae826f6fd607413190c37c363b100a`.

### 4.2 `AccountBlockProto`

The authoritative field numbers are [`chain/nom/protobuf.proto:7-37`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/protobuf.proto#L7-L37):

| No. | Field | Proto type | Application representation |
|---:|---|---|---|
| 1 | version | uint64 varint | unsigned 64 |
| 2 | chainIdentifier | uint64 varint | unsigned 64 |
| 3 | blockType | uint64 varint | unsigned 64 |
| 4 | hash | nested | 32 bytes |
| 5 | previousHash | nested | 32 bytes |
| 6 | height | uint64 varint | unsigned 64 |
| 7 | momentumAcknowledged | nested | hash + uint64 |
| 8 | address | nested | 20 bytes |
| 9 | toAddress | nested | 20 bytes |
| 10 | amount | bytes | normally 32-byte unsigned magnitude; nil becomes 32 zero bytes |
| 11 | tokenStandard | bytes | exactly 10 bytes |
| 12 | fromBlockHash | nested | 32 bytes |
| 13 | descendantBlocks | repeated nested | list order, recursive |
| 14 | data | bytes | raw |
| 15 | fusedPlasma | uint64 varint | unsigned 64 |
| 16 | **unused** | — | never emit |
| 17 | difficulty | uint64 varint | unsigned 64 |
| 18 | nonce | bytes | exactly 8 bytes |
| 19 | basePlasma | uint64 varint | unsigned 64 |
| 20 | totalPlasma | uint64 varint | unsigned 64 |
| 21 | changesHash | nested | 32 bytes |
| 22 | publicKey | bytes | raw, normally 32 |
| 23 | signature | bytes | raw, normally 64 |

Conversion always constructs hash/address wrappers, amount bytes, token bytes, nonce bytes, and changes-hash wrapper even when values are zero; protobuf therefore emits these nonempty/nested fields. Scalar zero values, nil data, nil public key/signature, and an empty descendants slice are omitted. Conversion order and recursive list preservation are at [`chain/nom/account_block.go:220-290`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L220-L290).

> **MUST REPLICATE THE BUG — field 16 is a permanent hole.** Difficulty is tag 17, not 16. Emitting it as tag 16 produces different persisted/network bytes and is not decoded into the field by the reference schema.

The exact serialized zero-valued block with non-nil amount zero is:

`22220a2000000000000000000000000000000000000000000000000000000000000000002a220a2000000000000000000000000000000000000000000000000000000000000000003a240a220a20000000000000000000000000000000000000000000000000000000000000000042160a1400000000000000000000000000000000000000004a160a140000000000000000000000000000000000000000522000000000000000000000000000000000000000000000000000000000000000005a0a0000000000000000000062220a2000000000000000000000000000000000000000000000000000000000000000009201080000000000000000aa01220a200000000000000000000000000000000000000000000000000000000000000000`.

### 4.3 `MomentumProto`

Schema: [`chain/nom/protobuf.proto:39-51`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/protobuf.proto#L39-L51).

| No. | Field | Proto type |
|---:|---|---|
| 1 | version | uint64 varint |
| 2 | chainIdentifier | uint64 varint |
| 3 | hash | nested `HashProto` |
| 4 | previousHash | nested `HashProto` |
| 5 | height | uint64 varint |
| 6 | timestamp | uint64 varint |
| 7 | data | bytes |
| 8 | content | repeated nested `AccountHeaderProto`, list order |
| 9 | changesHash | nested `HashProto` |
| 10 | publicKey | bytes |
| 11 | signature | bytes |

Conversion is direct and preserves content order ([`chain/nom/momentum.go:102-147`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum.go#L102-L147)). Exact serialized zero momentum:

`1a220a20000000000000000000000000000000000000000000000000000000000000000022220a2000000000000000000000000000000000000000000000000000000000000000004a220a200000000000000000000000000000000000000000000000000000000000000000`.

### 4.4 Consensus-cache protobufs

`ElectionDataProto` fields are: repeated producer raw address bytes at tag 1; repeated delegation messages at tag 2. A delegation contains producing-address bytes tag 1, UTF-8 name tag 2, and unsigned minimal big-int magnitude tag 3 ([`consensus/storage/election_data.proto:1-14`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/election_data.proto#L1-L14)). Slice order is preserved and invalid address length returns the address-size error ([`consensus/storage/election_data.go:16-65`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/election_data.go#L16-L65)).

`ConsensusPointProto` contains prev-hash bytes tag 1, end-hash bytes tag 2, total-weight unsigned magnitude tag 3, and repeated producer detail tag 4. Detail fields are name string tag 1, `fixed32` factual count tag 2, `fixed32` expected count tag 3, and weight magnitude bytes tag 4 ([`consensus/storage/point.proto:1-17`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/point.proto#L1-L17)). Note proto field order is factual then expected even though the in-memory type declares expected then factual ([`consensus/storage/point.go:13-17`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/point.go#L13-L17)).

> **MUST REPLICATE THE BUG — consensus-point bytes are nondeterministic.** Producer details are built by ranging over a Go map without sorting before protobuf marshal ([`consensus/storage/point.go:49-69`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/point.go#L49-L69)). Repeated-field order can vary between marshals/processes. Decoding places entries back into a map, so logical behavior is order-independent; do not use these bytes as a consensus commitment.

## 5. Zenon ABI codec

### 5.1 Method and variable envelopes

ABI word size is exactly 32 bytes ([`vm/abi/numbers.go:11-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/numbers.go#L11-L20)). Method data is `selector4 || packed arguments`; variable data is only packed arguments, with no selector ([`vm/abi/abi.go:28-60`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/abi.go#L28-L60)). Selector derivation is module 1.

Method unpack ordering is observable:

- nonempty method: length `<=4` returns `unmarshalling empty output`; otherwise selector must resolve and its name must equal the requested name, else `abi: could not locate named method`;
- empty method: length `<4` returns empty-output; length `>4` returns `unmarshalling too long input`; exactly four then checks selector/name;
- variable: length zero returns empty-output before checking whether the variable name exists; unknown nonempty variable returns `abi: could not locate named variable`.

These rules are at [`vm/abi/abi.go:63-107`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/abi.go#L63-L107); exact literals are [`vm/abi/error.go:11-24`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/error.go#L11-L24).

### 5.2 Supported types

The accepted ABI spelling and application widths are ([`vm/abi/type.go:44-162`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/type.go#L44-L162)):

| ABI spelling | Value | Word encoding |
|---|---|---|
| `uint8/16/32/64/256` | matching unsigned or big integer | left-padded big-endian modulo 2²⁵⁶ |
| `int8/16/32/64/256` | matching signed or big integer | same modulo encoding; see signed decode defect |
| `bool` | Boolean | 31 zero bytes + `00` or `01` |
| `address` | 20 raw bytes | 12 zero bytes + address20 |
| `tokenStandard` | 10 raw bytes | 22 zero bytes + token10 |
| `hash` | 32 raw bytes | exact word |
| `bytesN` | fixed array of N bytes | bytes then right-zero-pad to 32 |
| `bytes` | dynamic bytes | offset word, then length word + bytes + right-zero padding |
| `string` | raw UTF-8/string bytes | same dynamic layout |
| `T[]` | dynamic slice | offset; then element count and encoded elements |
| `T[N]` | fixed nonzero array | inline if static; dynamic-element offsets if needed |

The table's integer widths are those used by the shipped ABI JSON; they are **not** the parser's acceptance set. `NewType` accepts any nonzero decimal size: `uint24`, `uint255`, and `bytes33` all parse, with integer sizes outside {8,16,32,64} mapped to the `*big.Int` kind and fixed-bytes sizes above 32 producing misaligned words if ever packed or unpacked ([`vm/abi/type.go:99-162`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/type.go#L99-L162), [`vm/abi/reflect.go:19-43`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/reflect.go#L19-L43)). Rejected with exact errors: bare `uint`/`int` and unknown base names (`abi: unsupported arg type: X`), zero sizes (`abi: invalid zero variable size`), and more than one bracket dimension (`abi: unsupported arg type: X`, so nested fixed arrays are unreachable). A fixed array of a dynamic element (for example `string[2]`) parses, but its head-size accounting in `Arguments.Pack` and its unpack offset resolution are mutually inconsistent; no shipped ABI uses `T[N]` at all, and the shipped slice types are exactly `address[]`, `bytes[]`, `hash[]`, `string[]`, `uint256[]`, `uint32[]`. The parser's regex is not anchored and malformed type strings can panic during ABI initialization rather than cleanly error; all shipped ABI JSON is fixed and valid.

### 5.3 Tuple head/tail layout

For arguments in declaration order, static values occupy their inline head space. Each dynamic argument occupies one 32-byte offset word in the head. Offset is measured from the beginning of the argument block (after a method selector) to that value's tail. Dynamic tails are appended in argument order. Tail is a 32-byte length/count followed by content padded with zeros to a 32-byte boundary. The implementation is [`vm/abi/argument.go:179-229`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/argument.go#L179-L229) and [`vm/abi/pack.go:12-63`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/pack.go#L12-L63).

Decoding validates dynamic offsets in this exact order: first `offset+32 > len(input)` fails with `abi: cannot marshal in to go slice: offset %v would go over slice boundary (len=%v)` (the `%v` is the big-integer value of `offset+32`, so an offset word of 2²⁵⁶−1 reports `offset 1157…639967`); the subsequent signed-64-bit check on `offset+32` (`abi offset larger than int64: %v`) is therefore unreachable in practice because input lengths are far below 2⁶³; then the signed-64-bit check on `offset+32+length` fails with `abi length larger than int64: %v`; finally `offset+32+length > len(input)` fails with `abi: cannot marshal in to go type: length insufficient %v require %v`. A head word beyond the input for an atomic value fails with `abi: cannot marshal in to go type: length insufficient %d require %d`. It does **not** require dynamic data to be 32-byte padded, reject overlapping tails, require offsets after the head (an offset of 0 pointing into the head is accepted), or reject trailing bytes ([`vm/abi/unpack.go:121-208`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/unpack.go#L121-L208), [`vm/abi/error.go:97-117`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/error.go#L97-L117)). Embedded-contract entry points usually replace these inner errors with `invalid unpack method data` ([`vm/constants/errors.go:16`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/errors.go#L16)); the accept/reject boundary itself is the consensus-relevant surface. Boolean decoding alone requires canonical all-zero high bytes and low byte 0/1 ([`vm/abi/unpack.go:36-51`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/unpack.go#L36-L51)). Integer/address/token/hash decoders ignore noncanonical high bytes outside the portion they read, except a hash consumes the full word.

> **MUST REPLICATE THE BUG — permissive ABI decoding.** Do not impose Ethereum canonical-padding, non-overlap, tail-order, or no-trailing-data checks that the reference does not perform. Static validation methods commonly decode then repack canonical bytes, but the initial accept/reject boundary depends on this permissiveness.

> **MUST REPLICATE THE BUG — signed big integers decode unsigned.** `int256` is represented as `*big.Int`, but decoding calls unsigned `SetBytes`; negative two's-complement words become large positive values. Fixed signed widths do cast their low bytes and therefore decode negative values.

### 5.4 Mutating modulo conversion

ABI numeric packing calls `n.And(n, 2²⁵⁶-1)` on the supplied `*big.Int`, then emits the result big-endian ([`vm/abi/numbers.go:39-57`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/numbers.go#L39-L57), [`vm/abi/pack.go:66-78`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/pack.go#L66-L78)).

> **MUST REPLICATE THE BUG — packing mutates caller state.** A `*big.Int` argument is reduced in place. Values ≥2²⁵⁶ and negative values are changed before the pack call returns. Contract validation often repacks fields stored in parameter objects, so this mutation can affect subsequent observable logic.

### 5.5 Golden ABI vectors

The Go tests fix these complete method encodings ([`vm/embedded/tests/encoding_test.go:13-53`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/encoding_test.go#L13-L53)):

- `Mint(tokenStandard=zts1znn…, amount=123456789, address=z1qzal6…)`:
  `cd70f9bc0000000000000000000000000000000000000000000014e66318c6318c6318c600000000000000000000000000000000000000000000000000000000075bcd1500000000000000000000000000bbfd629028e53999aa179ac6de460ef72aa76e`.
- `Cancel(hash=SHA3("t"))`:
  `5a92fe32889729e8d2d8864a59db1e195ad67c76949578ff2b4637388564a81dd68fc01e`.

The longer string/boolean/uint vectors remain normative verbatim in that cited test and must be copied into the executable conformance fixture rather than manually transcribed again.

## 6. JSON contract

### 6.1 Common values

Hash, Address, and token standard implement text marshaling, so JSON values are strings. `HashHeight` object field order is `hash`, then `height`; `AccountHeader` order is `address`, then flattened embedded `hash`, `height`, demonstrated at [`common/types/json_test.go:43-104`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/json_test.go#L43-L104). Nil pointers encode `null`. Byte slices encode standard padded Base64; nil encodes `null`, non-nil empty encodes `""`.

All JSON emission uses Go `encoding/json` with its default escaper: inside strings, `<`, `>`, and `&` are emitted as `\u003c`, `\u003e`, `\u0026`, and U+2028/U+2029 as `\u2028`/`\u2029` (verified: marshaling the Go string `a<b>&c` followed by U+2028 U+2029 yields exactly `"a\u003cb\u003e\u0026c\u2028\u2029"`). A serializer that emits these characters raw produces different response bytes wherever they reach a string field.

### 6.2 Account block JSON fields

Exact emission order and JSON names are:

`version`, `chainIdentifier`, `blockType`, `hash`, `previousHash`, `height`, `momentumAcknowledged`, `address`, `toAddress`, `amount`, `tokenStandard`, `fromBlockHash`, `descendantBlocks`, `data`, `fusedPlasma`, `difficulty`, `nonce`, `basePlasma`, `usedPlasma`, `changesHash`, `publicKey`, `signature`.

Widths are the in-memory types in module 3. Amount is a base-10 string; nonce is 16 lowercase hex; byte slices are Base64. The adapter fields are defined at [`chain/nom/account_block.go:303-339`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L303-L339).

Zero-block JSON with a non-nil zero amount is exactly:

```json
{"version":0,"chainIdentifier":0,"blockType":0,"hash":"0000000000000000000000000000000000000000000000000000000000000000","previousHash":"0000000000000000000000000000000000000000000000000000000000000000","height":0,"momentumAcknowledged":{"hash":"0000000000000000000000000000000000000000000000000000000000000000","height":0},"address":"z1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqsggv2f","toAddress":"z1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqsggv2f","amount":"0","tokenStandard":"zts1qqqqqqqqqqqqqqqqtq587y","fromBlockHash":"0000000000000000000000000000000000000000000000000000000000000000","descendantBlocks":[],"data":null,"fusedPlasma":0,"difficulty":0,"nonce":"0000000000000000","basePlasma":0,"usedPlasma":0,"changesHash":"0000000000000000000000000000000000000000000000000000000000000000","publicKey":null,"signature":null}
```

Marshaling a block whose amount pointer is nil does **not** panic. `(*big.Int)(nil).String()` returns the literal text `<nil>`, so the adapter emits an amount whose on-wire bytes, after Go's default escaper renders the angle brackets, are `"amount":"\u003cnil\u003e"`; every other field is identical to the zero block. Re-unmarshaling that JSON runs the silent-zero rule on `<nil>` and produces amount zero without error ([`chain/nom/account_block.go:341-371`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L341-L371)). Unmarshal processes JSON syntax/types first, then converts amount with the silent-zero rule, then parses nonce and returns its error if invalid ([`chain/nom/account_block.go:406-443`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L406-L443)). Unknown JSON fields are ignored and missing scalar fields retain zero values.

> **MUST REPLICATE THE BUG — nil amount marshals as escaped `<nil>`, never panics.** A conformance harness that expects a panic here is wrong; the exact on-wire bytes are `"amount":"\u003cnil\u003e"`, because Go's default JSON encoder HTML-escapes the angle brackets. Decoding that string round-trips to numeric zero. Note this differs from `ToNomMarshalJson`'s sibling adapter `FromNomMarshalJson`, and from any path that dereferences a nil amount for arithmetic; only the JSON string conversion is nil-safe.

### 6.3 Momentum JSON fields

Default Go JSON emits in struct declaration order: `version`, `chainIdentifier`, `hash`, `previousHash`, `height`, `timestamp`, `data`, `content`, `changesHash`, `publicKey`, `signature`. Cached `Timestamp` and producer are excluded ([`chain/nom/momentum.go:32-50`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum.go#L32-L50)). Zero momentum JSON is:

```json
{"version":0,"chainIdentifier":0,"hash":"0000000000000000000000000000000000000000000000000000000000000000","previousHash":"0000000000000000000000000000000000000000000000000000000000000000","height":0,"timestamp":0,"data":null,"content":null,"changesHash":"0000000000000000000000000000000000000000000000000000000000000000","publicKey":null,"signature":null}
```

## 7. RLP wire contract

P2P envelopes and chain objects on the wire use RLP, not protobuf. The codec is go-ethereum's `rlp` package pinned at `github.com/ethereum/go-ethereum v1.10.22` ([`go.mod:10`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/go.mod#L10)). Module 10 assembles the message envelopes and chain-object field lists; this section states the byte-level codec rules the reimplementation must reproduce exactly, on both the encode and the decode side. Historical/strict-canonicality behavior of this dependency version is part of the contract.

### 7.1 Encoding

- **Single byte:** a byte string of one byte whose value is in `[0x00, 0x7f]` is that byte itself. In particular the byte `0x00` encodes as `00`, not `8100`.
- **Byte string 0–55 bytes:** prefix `0x80 + len`, then the bytes. The empty byte string is `80`.
- **Byte string ≥ 56 bytes:** prefix `0xb7 + len(lenBE)`, then the big-endian minimal-length length, then the bytes.
- **List, total payload 0–55 bytes:** prefix `0xc0 + payloadLen`, then the concatenated encoded items. The empty list is `c0`. Note `c0` (empty list) and `80` (empty string) are distinct and non-interchangeable.
- **List, total payload ≥ 56 bytes:** prefix `0xf7 + len(lenBE)`, then the big-endian minimal length, then the items.
- **Unsigned integers** (`uintN`, and `*big.Int`/`big.Int` ≥ 0) encode as the shortest big-endian byte string with no leading zero bytes; the value 0 encodes as the empty byte string `80`; values `1..127` encode as their single byte. These follow the byte-string rules above once the minimal big-endian magnitude is formed ([`go-ethereum@v1.10.22/rlp/encode.go:174-211`](https://github.com/ethereum/go-ethereum/blob/v1.10.22/rlp/encode.go#L174-L211)).
- **Structs** encode as a list of their exported fields in declaration order. A field tagged `rlp:"-"` is skipped, and unexported fields are skipped (this is how `Momentum.TimestampUnix` is included while cached `Timestamp` and unexported `producer` are excluded — see module 10's field lists).
- **Fixed byte arrays** `[N]byte` (`Hash`, `Address`, `ZenonTokenStandard`) encode as a byte string of exactly N bytes, never as a list and never in textual form.
- **`*big.Int` pointers:** a nil `*big.Int` is handled by the pinned encoder's big-integer writer and encodes as the empty byte string `80` (numeric zero). A nil account-block amount therefore encodes identically to numeric zero and decodes back to zero. Do not generalize this rule to unrelated pointer types; their nil encoding depends on the RLP element kind and tags ([`go-ethereum@v1.10.22/rlp/encode.go:184-195`](https://github.com/ethereum/go-ethereum/blob/v1.10.22/rlp/encode.go#L184-L195)).

> **MUST REPLICATE THE BUG — negative big integers are a hard encode error, not a wrap.** Encoding a `*big.Int` (or `big.Int`) with `Sign() == -1` returns exactly `rlp: cannot encode negative big.Int` before any frame byte is written; the value is not reduced modulo 2²⁵⁶ the way the ABI codec does. An `AccountBlock` with `Amount = -1` fails to RLP-encode with this literal ([`go-ethereum@v1.10.22/rlp/encode.go:36,184-206`](https://github.com/ethereum/go-ethereum/blob/v1.10.22/rlp/encode.go#L36)).

### 7.2 Decoding — canonicality is enforced

The pinned decoder rejects non-canonical encodings; a reimplementation must reproduce these rejections (with these exact error strings, where `TYPE` is the Go destination type name, e.g. `uint64`) or it will accept payloads the reference rejects:

- An integer destination fed a byte string with leading zero byte(s) returns `rlp: non-canonical integer (leading zero bytes) for TYPE` (e.g. input `820001` into a `uint64`).
- An integer destination fed a value in `0..127` encoded with a redundant `0x81` length prefix returns `rlp: non-canonical size information for TYPE` (e.g. input `8101`).
- A single-byte value `0x00..0x7f` written with an `0x81` prefix, and any string/list header that uses the long form (`0xb8+`/`0xf8+`) for a length that fits the short form, or a long-form length with leading zero bytes, likewise return `rlp: non-canonical size information for TYPE` ([`go-ethereum@v1.10.22/rlp/decode.go:43-44,115-131`](https://github.com/ethereum/go-ethereum/blob/v1.10.22/rlp/decode.go#L115-L131)).
- Struct/list decoding is strict on element count: too few elements returns `rlp: too few elements for TYPE`; trailing elements return `rlp: input list has too many elements for TYPE`. A list where a string was expected returns `rlp: expected input string or byte for TYPE`; a string where a list was expected returns `rlp: expected input list for TYPE`.

### 7.3 Zero-object RLP goldens

Verified against the pinned dependency (these are the same objects whose protobuf and JSON forms appear in sections 4 and 6; the RLP form is completely different):

- Zero `AccountBlock` (non-nil zero amount): `f8f3808080a00000000000000000000000000000000000000000000000000000000000000000a0000000000000000000000000000000000000000000000000000000000000000080e2a0000000000000000000000000000000000000000000000000000000000000000080940000000000000000000000000000000000000000940000000000000000000000000000000000000000808a00000000000000000000a00000000000000000000000000000000000000000000000000000000000000000c0808080c98800000000000000008080a000000000000000000000000000000000000000000000000000000000000000008080`.
- Zero `Momentum`: `f86b8080a00000000000000000000000000000000000000000000000000000000000000000a00000000000000000000000000000000000000000000000000000000000000000808080c0a000000000000000000000000000000000000000000000000000000000000000008080`.

The `Nonce` appears within the block as a one-item list wrapping its 8-byte string (`c988...` in the block above), not as a bare byte string at the parent level. Module 10 gives the full field ordering and the `DetailedMomentum` envelope.

## 8. Nondeterminism and state effects

- Protobuf messages without maps serialize fields in stable field-number order in the pinned runtime. Repeated slice order is observable.
- `ConsensusPoint` violates deterministic construction by ranging over a map; its bytes must never be committed or compared for canonical equality.
- JSON struct field order is deterministic; JSON maps elsewhere are not a consensus encoding.
- ABI contract method lookup ranges over a map, but the pinned ABI set has no within-contract selector collision. The collision check below remains mandatory.
- Pure encoding performs no chain-state writes. Protobuf bytes become database values in modules 4 and 7; ABI variable bytes become embedded-contract values in module 8. Write keys/order are specified there.

## 9. Open questions

P2P never carries these protobuf messages; it RLP-encodes application structs. Persistence serialization always constructs a fresh protobuf from the application object, while deserialization unmarshals and immediately converts to an application object. Thus unknown protobuf fields survive only if a caller directly unmarshals and re-marshals a generated protobuf message or retains already-stored raw bytes; they are discarded at every `Deserialize*`→`Serialize` application round trip (`chain/nom/account_block.go:219-300`; `chain/nom/momentum.go:102-147`; module 10).

An automated check of every method in the twelve shipped ABI objects found no duplicate four-byte selector within any one ABI at the pinned commit (method counts: Common 7, Pillar 10, Sentinel 6, Stake 4, Token 4, Accelerator 7, Swap 1, HTLC 5, Bridge 21, Liquidity 15, Plasma 2, Spork 2). Collisions across different contract ABIs are harmless because address dispatch selects one ABI first. This is a mandatory build-time conformance check because `MethodById` ranges a Go map and a future within-ABI collision would make selection nondeterministic ([`vm/abi/abi.go:96-107`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/abi.go#L96-L107), [`vm/embedded/embedded.go:209-243`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/embedded.go#L209-L243)).

> **OPEN QUESTION — malformed ABI panic corpus.** The decoder has numerous bounds checks but also reflection/pointer paths that may panic for adversarial shapes. Module 5/8 full-VM differential fuzzing must classify panic recovery versus returned `invalid unpack method data` for each contract entry point.
