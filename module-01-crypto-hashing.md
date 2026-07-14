# Module 1 — Cryptography and hashing primitives

## 1. Contract scope and source pin

This document specifies observable cryptographic behavior in `go-zenon` version `v0.0.8`, pinned to commit [`667a69d9e9a418edf7580b08492ba5dcb9efd63a`](https://github.com/zenon-network/go-zenon/commit/667a69d9e9a418edf7580b08492ba5dcb9efd63a). The version literal is defined at [`metadata/version.go:5-7`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/metadata/version.go#L5-L7), and the module pins `go-ethereum v1.10.22`, `go-bip39 v1.1.0`, `golang.org/x/crypto v0.1.0`, and `btcsuite/btcd/btcutil v1.1.3` (the Bech32 encoder used for addresses and token standards) at [`go.mod:5-25`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/go.mod#L5-L25).

The consensus contract in this module comprises:

- the three 256-bit hash functions and their exact concatenation behavior;
- the 32-byte hash value type;
- public-key-to-address and token-standard derivation;
- Ed25519 signing, verification, and deterministic key derivation;
- recoverable secp256k1 signatures used by Swap and Bridge;
- the exact cryptographic portions of PoW, HTLC, ABI selectors, and Bridge messages.

Wallet encryption and P2P cryptographic primitives are also recorded, but are marked non-consensus. Their enclosing JSON and network wire formats are completed in modules 2 and 10. Ledger object preimages are completed in module 3, storage commitment preimages in module 4, PoW validation in module 6, and contract-specific message preimages in module 8.

Unless a subsection explicitly says otherwise, all byte strings are raw bytes, not hex text; concatenation has no delimiter; slices are taken from byte offset zero; and displayed hex is lowercase with no `0x` prefix.

## 2. Primitive hash functions

### 2.1 SHA3-256: the default Zenon hash

`Hash(parts...)` is FIPS 202 SHA3-256, with a 32-byte digest. It creates a fresh SHA3-256 state, writes each supplied byte slice in argument order, and returns the final digest. There is no length prefix, type tag, domain separator, terminator, or distinction between a nil slice, an empty slice, and an omitted slice. Consequently:

`Hash(A, B) = SHA3-256(A || B) = Hash(A || B)`.

The definition is [`common/crypto/hash.go:9-15`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/crypto/hash.go#L9-L15). Its empty-input test vector is fixed by [`common/crypto/hash_test.go:9-12`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/crypto/hash_test.go#L9-L12).

| Input bytes | Digest |
|---|---|
| empty | `a7ffc6f8bf1ed76651c14756a061d662f580ff4de43b49fa82d80a4b80f8434a` |
| UTF-8/ASCII `abc` (`616263`) | `3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532` |
| parts `61`, empty, `6263` | `3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532` |

> **MUST REPLICATE THE BUG — no framing or domain separation.** Composite preimages are merely concatenated. Do not add field lengths, tags, structure identifiers, or domain separation, even where two logical sequences could concatenate to the same bytes. The behavior follows both the hash writer loop and the generic byte joiner at [`common/bytes.go:10-16`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L10-L16).

### 2.2 SHA-256

`HashSHA256(parts...)` is ordinary SHA-256 with the same unframed, ordered concatenation semantics as `Hash`. It returns 32 bytes. Definition: [`common/crypto/hash.go:17-23`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/crypto/hash.go#L17-L23). Empty vector: [`common/crypto/hash_test.go:14-17`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/crypto/hash_test.go#L14-L17).

| Input bytes | Digest |
|---|---|
| empty | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `616263` | `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad` |

Consensus use in this revision is the HTLC hash type `1` and legacy-swap construction. HTLC maps type `0` to SHA3-256 and type `1` to SHA-256; both digest sizes are exactly 32 bytes ([`vm/embedded/definition/htlc.go:73-81`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/definition/htlc.go#L73-L81)). Unlock hashes the submitted preimage with exactly the selected primitive ([`vm/embedded/implementation/htlc.go:246-263`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/htlc.go#L246-L263)).

### 2.3 Legacy Keccak-256

`Keccak256(parts...)` is pre-FIPS/legacy Keccak-256, not SHA3-256. It has the same unframed ordered concatenation behavior and returns 32 bytes. Definition: [`common/crypto/hash.go:25-32`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/crypto/hash.go#L25-L32).

| Input bytes | Digest |
|---|---|
| empty | `c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470` |
| `616263` | `4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45` |

Keccak-256 is used for EVM-class Bridge messages and P2P discovery/RLPx. It is not the ledger hash.

> **MUST REPLICATE THE BUG — SHA3 and Keccak are deliberately mixed.** Ledger hashes, addresses, token standards, method selectors, NoM-class Bridge messages, and most embedded-contract parameter hashes use SHA3-256. Only the explicitly identified EVM/P2P paths use legacy Keccak-256. Substituting Ethereum's Keccak for the default hash forks immediately.

### 2.4 Primitive selection table

| Observable value | Primitive and truncation | Source |
|---|---|---|
| `types.NewHash(data)` | SHA3-256 of the single byte slice | [`common/types/hash.go:18-21`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash.go#L18-L21) |
| User address core | first 19 bytes of SHA3-256(public-key bytes) | [`common/types/address.go:110-118`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L110-L118) |
| New token standard | first 10 bytes of SHA3-256(concatenated parts) | [`common/types/tokenstandard.go:23-25`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/tokenstandard.go#L23-L25) |
| ABI method selector | first 4 bytes of SHA3-256(canonical method signature text) | [`vm/abi/method.go:16-30`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/method.go#L16-L30) |
| Patch commitment | SHA3-256(patch dump) | [`common/db/patch.go:124-126`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L124-L126) |
| PoW data hash | SHA3-256(address20 || previous-hash32) | [`pow/pow.go:14-16`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L14-L16) |
| PoW trial | first 8 bytes of SHA3-256(nonce8 || data-hash32) | [`pow/pow.go:74-79`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L74-L79) |
| HTLC type 0 | SHA3-256(preimage) | [`vm/embedded/implementation/htlc.go:251-255`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/htlc.go#L251-L255) |
| HTLC type 1 | SHA-256(preimage) | same |
| Legacy swap message | SHA-256(SHA-256(serialized text)) | [`vm/embedded/implementation/swap_utils.go:81-93`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L81-L93) |
| Legacy swap key ID | RIPEMD-160(SHA-256(compressed secp256k1 public key)) | [`vm/embedded/implementation/swap_utils.go:37-46`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L37-L46) |
| Legacy swap key-ID hash | SHA-256(key-ID20) | [`vm/embedded/implementation/swap_utils.go:48-53`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L48-L53) |
| Bridge NoM class (`1`) | SHA3-256(ABI message bytes) | [`vm/embedded/implementation/bridge.go:236-245`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L236-L245) |
| Bridge EVM class (`2`) | Keccak-256(`0x19 || "Ethereum Signed Message:\n32" || Keccak-256(ABI message bytes)`) | [`vm/embedded/implementation/bridge.go:228-243`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L228-L243) |
| Bridge TSS key-change message | SHA3-256(ABI message bytes) for **every** network class — never class-routed; see §7.3a | [`vm/embedded/implementation/bridge.go:1069-1099`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L1069-L1099) |
| P2P node-distance hash | Keccak-256(node-ID64) | [`p2p/discover/node.go:54-64`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/discover/node.go#L54-L64) |

## 3. The 32-byte `Hash` value

### 3.1 Representation

`Hash` is exactly an array of 32 unsigned 8-bit bytes: `HashSize = 32`. `ZeroHash` is 32 zero bytes. No numeric endianness is attached to ledger hashes; they are compared as byte arrays and serialized in stored order. Definition: [`common/types/hash.go:10-16`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash.go#L10-L16).

`Bytes()` exposes the 32 bytes in index order. `String()` is exactly 64 lowercase hexadecimal characters without `0x` ([`common/types/hash.go:30-38`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash.go#L30-L38)). JSON text encoding uses that same string ([`common/types/hash.go:70-79`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash.go#L70-L79)). Protobuf carries exactly the same 32 raw bytes; invalid protobuf length panics with `invalid DeProto - wanted hash size 32 but got N` ([`common/types/hash.go:81-93`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash.go#L81-L93)).

### 3.2 Ordered validation and exact errors

Raw-byte construction:

1. If input length is not 32, return a zero hash and error text `error hash size N`.
2. Otherwise copy all 32 bytes and return success.

Hex construction:

1. If text length is not exactly 64 bytes/characters, return zero hash and `error hex hash size N`.
2. Decode using ordinary Go hexadecimal decoding. Uppercase A–F is accepted; `0x` is not accepted because it makes the length 66. Because the 64-character gate precedes decoding and 64 is even, the decoder's odd-length error is unreachable here; the only reachable decoder failure is its exact invalid-byte error, e.g. `encoding/hex: invalid byte: U+0067 'g'`.
3. Apply the raw 32-byte check.

These checks and ordering are observable at [`common/types/hash.go:23-29`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash.go#L23-L29) and [`common/types/hash.go:40-67`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/hash.go#L40-L67). Panic variants panic with the returned error object.

> **MUST REPLICATE THE BUG — no prefix normalization.** A 64-character uppercase hex hash is valid and normalizes to lowercase on output; the same hash prefixed with `0x` is invalid due to length. Do not trim whitespace or prefixes.

## 4. Identity derivation

### 4.1 Public key to user address

The raw user address is exactly 20 bytes:

| Offset | Length | Value |
|---:|---:|---|
| 0 | 1 | `00`, the user-address discriminator |
| 1 | 19 | SHA3-256(public-key bytes)[0:19] |

`AddressSize = 20`, `AddressCoreSize = 19`, user discriminator `0`, contract discriminator `1`, and human-readable prefix `z` are fixed at [`common/types/address.go:11-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L11-L20). Bech32 formatting is the original Bech32 checksum, HRP `z`, and 8-to-5-bit conversion with padding enabled ([`common/types/address.go:161-171`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L161-L171)). Full address parsing belongs to module 2.

Worked vector from the Go unit test ([`common/types/address_test.go:55-74`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address_test.go#L55-L74)):

- public key: `e93a02c39b08022e0d05e2653568754a687a25b879419358f1a3a02829a51d3e`
- raw address: `00c911ea75eb44ef9003deb2a81ee2ad9292f05b`
- Bech32: `z1qry3r6n4adzwlyqrm6e2s8hz4kff9uzmkqjnqy`
- empty public-key input produces `z1qznll3hchu0dwej3c9r4dgrp6e30tq8l7qv2em`.

> **MUST REPLICATE THE BUG — address derivation accepts every public-key length.** The derivation routine does not require 32 bytes or a valid Ed25519 point. It hashes an empty, short, long, or malformed byte string and returns an address without error ([`common/types/address.go:110-118`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L110-L118)). Ledger verification normally checks an Ed25519 signature before checking the derived address, but direct derivation remains observable.

### 4.2 Zenon Token Standard derivation

A token standard is exactly the first 10 bytes of SHA3-256 over all input parts concatenated without framing. The value is an opaque 10-byte array; it has no numeric endianness. Constants are size `10` and human prefix `zts` ([`common/types/tokenstandard.go:12-25`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/tokenstandard.go#L12-L25)). Its Bech32 conversion is shared with addresses and uses padding.

The hardcoded standards are `ZnnTokenStandard = zts1znnxxxxxxxxxxxxx9z4ulx`, `QsrTokenStandard = zts1qsrxxxxxxxxxxxxxmrhjll`, and `ZeroTokenStandard = 00000000000000000000`, whose text form is `zts1qqqqqqqqqqqqqqqqtq587y` ([`common/types/tokenstandard.go:17-21`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/tokenstandard.go#L17-L21), [`common/types/tokenstandard_test.go:15-22`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/tokenstandard_test.go#L15-L22)).

Worked vector:

- input `616263`;
- full SHA3-256 `3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532`;
- token-standard bytes `3a985da74fe225b2045c`;
- text `zts182v9mf60ugjmypzumthxu2`.

> **MUST REPLICATE THE BUG — 80-bit truncation and unframed variadic input.** Take the leading digest bytes, not the trailing bytes, and do not frame multiple input slices.

### 4.3 ABI selector derivation

The selector is the first four bytes of SHA3-256 over the UTF-8 bytes of `name(type1,type2,...)`, with no spaces. Type strings come from the Zenon ABI type system. This is not Ethereum's Keccak selector. The construction and exact signature formatting are at [`vm/abi/method.go:16-30`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/abi/method.go#L16-L30). For `RetrieveAssets(string,string)`, the selector is `47f12c81`, visible as the first four bytes of the unit-test encoding at [`vm/embedded/tests/swap_test.go:129-143`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/swap_test.go#L129-L143).

## 5. Ed25519 ledger keys and signatures

### 5.1 Key and signature types

| Value | Exact representation |
|---|---|
| Ed25519 seed | 32 bytes |
| public key | 32 bytes |
| private key | 64 bytes, standard Go/RFC 8032 `seed32 || public32` form |
| signature | 64 bytes, standard Ed25519 `R32 || S32` |
| signed ledger message | the stored 32-byte block or momentum hash, unmodified |

`KeyPair` has fields in this order: `Public` (Ed25519 public-key byte slice), `Private` (Ed25519 private-key byte slice), and `Address` (20-byte Zenon address) ([`wallet/keypair.go:9-13`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keypair.go#L9-L13)). Its signer applies plain Ed25519 directly to the supplied message; it performs no prehash, context binding, serialization, or randomness ([`wallet/keypair.go:15-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keypair.go#L15-L20)). Account blocks and momentums pass their 32 raw hash bytes to verification ([`verifier/account_block.go:411-423`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L411-L423), [`verifier/momentum.go:235-247`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L235-L247)).

Signing is deterministic. For the same 64-byte private key and message, the signature must be byte-identical.

### 5.2 Primitive verification behavior

`VerifySignature(public, message, signature)` evaluates checks in this order:

1. If public-key length is not 32, return `(false, error)` where the exact error is `ed25519: bad public key length; length=N`.
2. Otherwise invoke standard Ed25519 verification. A signature whose length is not 64 returns `(false, nil)`; an invalid/corrupt 64-byte signature also returns `(false, nil)`; a valid signature returns `(true, nil)`.

This wrapper and error text are at [`wallet/crypto.go:59-64`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/crypto.go#L59-L64). Higher layers deliberately map these primitive results to different ledger errors; module 5 specifies that ordered mapping.

### 5.3 Deterministic derivation: SLIP-0010-style hardened Ed25519

The standard account path format is the exact ASCII string `m/44'/73404'/%d'`. Coin type is `73404`; every component is hardened. `FirstHardenedIndex = 0x80000000`. The master HMAC key is ASCII `ed25519 seed` ([`wallet/derivation.go:18-25`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/derivation.go#L18-L25)).

Master derivation:

- `I64 = HMAC-SHA512(key = ASCII("ed25519 seed"), message = seed)`;
- master secret `K = I64[0:32]`;
- master chain code `C = I64[32:64]`.

This is fixed at [`wallet/derivation.go:79-91`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/derivation.go#L79-L91).

For each path segment containing decimal `n`:

- parse `n` as unsigned 32-bit;
- compute `i = uint32(n) + 0x80000000` using 32-bit unsigned wraparound;
- reject if `i < 0x80000000` with `no public derivation for ed25519`;
- encode `i` as four-byte unsigned big-endian;
- `I64 = HMAC-SHA512(key = parent C, message = 00 || parent K32 || i_be32)`;
- child `K = I64[0:32]`, child `C = I64[32:64]`.

The loop and child derivation are at [`wallet/derivation.go:48-72`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/derivation.go#L48-L72) and [`wallet/derivation.go:92-112`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/derivation.go#L92-L112). The final `K` is used as the 32-byte Ed25519 seed, and its public key and private `seed || public` form are generated deterministically; the public key is then converted to a Zenon address ([`wallet/derivation.go:33-44`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/derivation.go#L33-L44)).

Path validation is exact:

1. The full string must match `^m(\/[0-9]+')+$`; there must be at least one segment, every segment must be decimal digits followed by `'`, and no signs, spaces, or unhardened components are accepted.
2. Every decimal segment must parse in the full unsigned 32-bit range `0..4294967295`.
3. Failure of either rule returns `invalid derivation path`.
4. Values `2147483648..4294967295` pass syntax validation but wrap when hardened; child derivation then returns `no public derivation for ed25519`.

Validation is at [`wallet/derivation.go:114-129`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/derivation.go#L114-L129); exact error literals are at [`wallet/errors.go:22-25`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/errors.go#L22-L25).

Worked derivation vector:

- input seed: `01234567890123456789012345678902`
- path: `m/44'/73404'/1'`
- final Ed25519 seed/private first half: `5128e60b486a18f68c66b85650758b28e6960cd66bacf8f445787983e39f780c`
- public key: `198ca7efb3974cbdf5ccf6c30427bf78a8abf95085de1bfe2f188e505dd77096`
- 64-byte private key: `5128e60b486a18f68c66b85650758b28e6960cd66bacf8f445787983e39f780c198ca7efb3974cbdf5ccf6c30427bf78a8abf95085de1bfe2f188e505dd77096`
- raw address: `00bbfd629028e53999aa179ac6de460ef72aa76e`
- Bech32 address: `z1qzal6c5s9rjnnxd2z7dvdhjxpmmj4fmw56a0mz`
- signature of the empty message: `8ea76053e316b25a7ab21f86fdc5c306e8245de2299cc4260ef5c7ff06caa81b85b7c0b09cf4d58c7f4e9380567813aeb8086cffb2ddbce59c51767e169fb606`

The seed and index are taken from the Go genesis-test fixtures at [`chain/genesis/mock/embedded_genesis.go:36-55`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/mock/embedded_genesis.go#L36-L55); outputs above were derived by executing the pinned implementation.

> **MUST REPLICATE THE BUG — hardened-index overflow is observable.** Do not reject values above `0x7fffffff` during the regex/range validation step, and do not widen the addition. They pass initial validation, wrap in 32 bits, then fail with the different `no public derivation for ed25519` error.

> **MUST REPLICATE THE BUG — full-path return string is empty.** The keystore wrapper successfully derives the key but returns its named `path` result without assigning it, so the returned path string is `""`, not the input path ([`wallet/keystore.go:53-59`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keystore.go#L53-L59)). This is wallet API behavior, not consensus.

Address discovery derives only indices `0` through `127`: `maxSearchIndex = 128`. It stops at the first matching address; any derivation error returns immediately, and exhaustion returns `the provided address could not be derived from the key store` ([`wallet/keystore.go:12-14`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keystore.go#L12-L14), [`wallet/keystore.go:64-75`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keystore.go#L64-L75)).

### 5.4 Mnemonic-to-seed

When constructing a keystore from entropy, the pinned BIP-39 library converts entropy to its canonical English mnemonic and derives the BIP-39 seed with an empty passphrase. No user-supplied mnemonic passphrase is used ([`wallet/keystore.go:24-43`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keystore.go#L24-L43)). The resulting BIP-39 seed, not raw entropy, is the input to the derivation above. Direct `DeriveWithIndex` calls in tests pass their byte slice directly as the derivation seed and do not perform BIP-39.

Worked vector, produced by executing the pinned implementation (non-consensus, but fixes wallet interoperability):

- entropy `000102030405060708090a0b0c0d0e0f`;
- mnemonic `abandon amount liar amount expire adjust cage candy arch gather drum buyer`;
- BIP-39 seed `3779b041fab425e9c0fd55846b2a03e9a388fb12784067bd8ebdb464c2574a05bcc7a8eb54d7b2a2c8420ff60f630722ea5132d28605dbc996c8ca7d7a8311c0`;
- base address (index 0 of that seed) `z1qzpkdr59cawah6aq5588pfqhx4nhxg57s5j065`.

## 6. Legacy Swap secp256k1

### 6.1 Constants and byte formats

The curve is secp256k1. Public keys accepted by Swap are 65-byte uncompressed keys, ordinarily `04 || X32 || Y32`, encoded as padded standard Base64. The stored signature string is padded standard Base64 of 65 bytes in the legacy layout:

`header1 || R32 || S32`, where `header = recovery_id + 31`.

The two exact operation constants are:

- message header: `Zenon secp256k1 signature:`
- operation code `1`: `ZNN swap retrieve assets`
- operation code `2`: `ZNN swap retrieve legacy pillar`

They are fixed at [`vm/embedded/implementation/swap_utils.go:20-27`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L20-L27).

The underlying `go-ethereum v1.10.22` recoverable signature layout is `R32 || S32 || V1`, with `V` equal to 0 or 1. Signing is deterministic secp256k1 ECDSA and uses canonical low-S output. Swap transforms it to the legacy layout by reading byte 64, adding 31 in one unsigned byte, prepending that byte, and keeping only original bytes 0 through 63 ([`vm/embedded/implementation/swap_utils.go:29-35`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L29-L35)).

### 6.2 Exact message preimage

`serializeString(S)` is one byte `byte(len(S))`, followed by the raw bytes of `S`. `len` is the UTF-8 byte length because Go strings are byte strings; conversion to one byte is modulo 256.

The swap preimage is:

`serializeString("Zenon secp256k1 signature:") || serializeString(operation || " " || original_public_key_base64_text || " " || address_bech32)`.

The signing digest is SHA-256(SHA-256(preimage)). Construction is at [`vm/embedded/implementation/swap_utils.go:81-93`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L81-L93). The original Base64 text is signed, not a canonical re-encoding of its decoded public-key bytes.

> **MUST REPLICATE THE BUG — one-byte string lengths wrap.** `byte(len(text))` keeps only the low eight bits. A 256-byte string receives length prefix `00`; a 257-byte string receives `01`. Do not reject or use a multi-byte length.

> **MUST REPLICATE THE BUG — Base64 spelling is part of the signed message.** The decoder ignores CR/LF accepted by Go's standard Base64 decoder, but the message contains the exact original string, including those bytes. Do not decode and re-encode before constructing the message.

### 6.3 Public-key ID

For a 65-byte public key, bytes `[1:33]` are parsed as unsigned big-endian X and bytes `[33:]` as unsigned big-endian Y. The point is compressed to `02/03 || X32` according to Y parity. Then:

- `key_id20 = RIPEMD-160(SHA-256(compressed33))`;
- `key_id_hash32 = SHA-256(key_id20)`.

No SHA3 function participates. The exact operations are at [`vm/embedded/implementation/swap_utils.go:37-53`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L37-L53).

Worked Go-test vector ([`chain/genesis/mock/embedded_genesis.go:29-34`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/mock/embedded_genesis.go#L29-L34), [`vm/embedded/tests/swap_test.go:179-184`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/swap_test.go#L179-L184)):

- private key: `7e412f0a36c21518519013a0f9b498f6bbd36b4c9861573e0662680d06cd2a40`
- uncompressed public key: `047306c325fa7216723bee068c0f2ba1438217c22a0736df41434ac32ba38c04f55c8e3ef9be61377f191016df05ab0fcca8a0b9b505371101c460c59aeede6ab6`
- public-key Base64: `BHMGwyX6chZyO+4GjA8roUOCF8IqBzbfQUNKwyujjAT1XI4++b5hN38ZEBbfBasPzKigubUFNxEBxGDFmu7earY=`
- key-ID hash: `c955c2b650452d670179068995a51132463e2d13f7519d64ff283af99dd14b43`
- address: `z1qzal6c5s9rjnnxd2z7dvdhjxpmmj4fmw56a0mz`
- retrieve-assets digest: `205ada59ae0f7ab9902c84adc484b92928f42dfa35a802fdb2662ad9da392146`
- legacy signature: `H69GQoKobYElK9HC356X9ot+t8TEoUmHcbIqUkWpk7mpDtuy8PvQtNLArKuYp+eu8giJZneBLM4h1AoxTgwl5g0=`

The signature is independently asserted by [`vm/embedded/tests/swap_test.go:135-139`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/swap_test.go#L135-L139).

### 6.4 Ordered Swap verification and exact errors

`CheckSwapSignature(messageType, address, publicKeyText, signatureText)` performs these checks in this exact order ([`vm/embedded/implementation/swap_utils.go:95-146`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/swap_utils.go#L95-L146)):

1. Standard-Base64 decode `publicKeyText`; decode failure returns `(false, "invalid b64 decode")`.
2. If decoded public-key length is not 65, return `(false, "invalid b64 decode")`—the same error as malformed Base64.
3. Standard-Base64 decode `signatureText`; decode failure returns `(false, "invalid b64 decode")`.
4. If decoded signature length is not 65, return `(false, "invalid secp256k1 signature")`.
5. Resolve operation: `1` selects retrieve-assets; `2` selects retrieve-legacy-pillar; any other integer returns `(false, "invalid swap code")`. Notice that malformed key/signature errors win over an invalid operation code.
6. Construct the digest from the exact original public-key text and supplied address.
7. Convert legacy signature to recoverable layout: `V = uint8(sig[0] - 31)` with byte wraparound; append `V`; discard the original first byte. Result is `R32 || S32 || V1`.
8. Recover the uncompressed public key. Any recovery error is normalized to `(false, "invalid secp256k1 signature")`.
9. Compare all 65 recovered bytes to all 65 decoded public-key bytes. Inequality returns the same invalid-signature error.
10. Equality returns `(true, nil)`.

Exact shared error strings are defined at [`vm/constants/errors.go:8-21`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/errors.go#L8-L21) and [`vm/constants/errors.go:52-54`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/errors.go#L52-L54).

> **MUST REPLICATE THE BUG — legacy header subtraction wraps.** The first signature byte is unsigned. Values below 31 underflow modulo 256 before recovery. Do not pre-reject the header or use signed arithmetic; recovery decides validity. Observed with the pinned implementation: only headers 31–34 map to the recoverable `V` values 0–3, so every underflowed header fails recovery (internal dependency reason `invalid signature recovery id`) and is normalized to the same `invalid secp256k1 signature`; the wrap is therefore not distinguishable from pre-rejection through `CheckSwapSignature`'s return values, but the wrapping arithmetic is still the reference construction.

## 7. Bridge secp256k1 and hash classes

### 7.1 Types and constants

Bridge public keys are strings containing standard padded Base64. Stored decompressed keys must decode to exactly 65 bytes and are expected to be `04 || X32 || Y32`. Compressed replacement keys must decode to exactly 33 bytes. Signatures must decode to exactly 65 bytes in recoverable `R32 || S32 || V1` layout; unlike Swap, there is no `+31` legacy header. These sizes are constants at [`vm/constants/embedded.go:94-105`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/embedded.go#L94-L105).

Network/hash class constants are `NoMClass = 1` and `EvmClass = 2` ([`vm/embedded/definition/bridge.go:256-257`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/definition/bridge.go#L256-L257)).

### 7.2 Ordered signature verification and errors

`CheckECDSASignature(message, publicKeyText, signatureText)` checks ([`vm/embedded/implementation/bridge.go:30-56`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L30-L56)):

1. Decode public key with standard Base64. Failure: `invalid b64 decode`.
2. Require exactly 65 decoded bytes. Failure: `invalid decompressed secp256k1 public key length`.
3. Decode signature with standard Base64. Failure: `invalid b64 decode`.
4. Require exactly 65 decoded bytes. Failure: `invalid secp256k1 signature`.
5. Recover the public key from `message` and `R || S || V`. A recovery failure is returned directly from the pinned secp256k1 dependency, not normalized inside this function. Observed pinned-dependency strings: a 65-byte signature whose `V` byte is not 0–3 (for example 27) returns exactly `invalid signature recovery id`; an all-zero 65-byte signature returns exactly `recovery failed`.
6. Compare the 65 bytes. Mismatch: `invalid secp256k1 signature`.
7. Match: `(true, nil)`.

Most contract call sites normalize either a false result or any returned recovery error to `invalid secp256k1 signature`, for example wrap update at [`vm/embedded/implementation/bridge.go:330-338`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L330-L338) and unwrap at [`vm/embedded/implementation/bridge.go:449-457`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L449-L457).

### 7.3 Hash class algorithms

For class `1`, the signing digest is SHA3-256 of the ABI-packed message bytes.

For class `2`, first calculate `inner = Keccak-256(ABI-packed message bytes)`. The outer preimage is exactly 60 bytes:

`19 || 457468657265756d205369676e6564204d6573736167653a0a3332 || inner32`

where the middle bytes are ASCII `Ethereum Signed Message:\n32`. The result is Keccak-256 of that 60-byte preimage. The helper rejects an input other than 32 bytes with exact error `data len is not 32`; an unsupported class returns `network type not supported` ([`vm/embedded/implementation/bridge.go:228-245`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L228-L245)).

> **MUST REPLICATE THE BUG — the EVM prefix contains raw digest bytes.** The 32-byte inner Keccak digest is appended as raw bytes through string formatting; it is not hex-encoded. The length text is the literal decimal `32`.

The surrounding Bridge ABI layouts are module 8. One fully concrete basic-method vector uses ABI values `(string "Halt", uint256 class, uint256 chainId=1, uint256 tssNonce=0)` as constructed at [`vm/embedded/implementation/bridge.go:883-900`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L883-L900):

| Class | Digest |
|---:|---|
| 1 (NoM) | `fecc315e4e0a996614d8a0a9c18fdd6f16dcb22f52de90f246934e0ca1002382` |
| 2 (EVM) | `0ddf924e0e2b78999c2c6f31afcd1cfeb4a8ea9ef3760d2742ea239d6ce9a49e` |

Using private key Base64 `tuSwrTEUyJI1/3y5J8L8DSjzT/AQG2IK3JG+93qhhhI=` gives decompressed public key Base64 `BMAQx1M3LVXCuozDOqO5b9adj/PItYgwZFG/xTDBiZzTnQAT1qOPAkuPzu6yoewss9XbnTmZmb9JQNGXmkPYtK4=` and signatures:

| Class | Signature Base64 (`R || S || V`) |
|---:|---|
| 1 | `bpWHfhYcz9d2djVsm1gzpu4mhcj7xL3gPVbi/cZChPlR6vX6sMUjPV+V950WCvoAPLs3sxB39rQE/fsNrRXh1QE=` |
| 2 | `WV1LxvMNzAan9u6xGv0BOYaR53tMHA/iDDNCSgfM34k71TP3sS48Yr6btZgZ58H2xovjydGNOFahmoWscB4cPgA=` |

The key material originates in bridge unit tests ([`vm/embedded/tests/z_bridge_test.go:173-180`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/z_bridge_test.go#L173-L180); the tests' recoverable-signing helper is at [`vm/embedded/tests/z_bridge_test.go:3677-3696`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/z_bridge_test.go#L3677-L3696)); these outputs were produced by the pinned implementation.

### 7.3a TSS key-change message hashing

`GetChangePubKeyMessage(methodName, networkClass, chainId, tssNonce, pubKeyText)` builds the digest signed to authorize a TSS key change ([`vm/embedded/implementation/bridge.go:1069-1099`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L1069-L1099)). It does **not** use `HashByNetworkClass`:

1. The ABI argument list is `(string, uint256, uint256, uint256, uint256)`; the packed values are `methodName`, `networkClass`, `chainId`, `tssNonce`, then one method-dependent fifth value.
2. `pubKeyText` is standard-Base64 decoded; a decode failure is returned raw from the Go Base64 decoder, not normalized to `invalid b64 decode`.
3. For method name `ChangeTssECDSAPubKey`, the fifth value is the unsigned big-endian integer of `pubKeyBytes[1:]` — the compressed key's leading `02`/`03` tag byte is **excluded**, so two compressed keys sharing an X coordinate produce the same message. For method name `ChangeAdministrator`, the fifth value is the unsigned big-endian integer of all decoded bytes. Any other method name appends no fifth value, and ABI packing fails on the four-values-for-five-arguments mismatch; no consensus path reaches this.
4. The digest is unconditionally `SHA3-256(packed message bytes)` ([`vm/embedded/implementation/bridge.go:1098`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L1098)).

The only consensus call site passes network class `NoMClass` hardcoded, the momentum chain identifier, and the current `TssNonce` ([`vm/embedded/implementation/bridge.go:1170`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L1170)).

Worked vectors, produced by executing the pinned implementation with compressed key Base64 `AhOiqdjx002Cj8o1jxTM5LqywbgNFZwUPJuR9ffdQwFP`, chain ID `1`, nonce `0`, method `ChangeTssECDSAPubKey`:

| Network class | Digest |
|---:|---|
| 1 (NoM) | `ebe5f9289daf389e9b7c11afb89f3c4adf0920f443aced23b63c1f67cf05937a` |
| 2 (EVM) | `dcd94b94d8e9d95c9b903bed79eba8f7399efdc843ef2e1cc3aca3edcb3fa4e5` |

The class-2 digest equals plain SHA3-256 of the repacked payload and does **not** equal `HashByNetworkClass(payload, 2)`.

> **MUST REPLICATE THE BUG — key-change hashing ignores the network class and drops the tag byte.** The `networkClass` argument alters only the packed uint256 payload word, never the hash algorithm; the digest is always plain SHA3-256 with no EVM prefix. The compressed key's first byte is not part of the preimage. Do not route this message through the class-based hashing of §7.3, do not include the `02`/`03` byte, and do not normalize the Base64 decode error.

### 7.4 Compressed-key decompression defect

When accepting a new compressed TSS key, static validation checks only Base64 decoding and decoded length 33; it does not validate prefix or curve membership ([`vm/embedded/implementation/bridge.go:1108-1127`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L1108-L1127)). Receive processing then:

1. decompresses the 33 bytes;
2. starts output with byte `04`;
3. appends the minimal unsigned big-endian byte representation of X;
4. appends the minimal unsigned big-endian byte representation of Y;
5. Base64-encodes the result.

This is exactly [`vm/embedded/implementation/bridge.go:1152-1160`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/bridge.go#L1152-L1160).

> **MUST REPLICATE THE BUG — coordinates are not left-padded.** X and Y are appended in minimal-length form rather than padded to 32 bytes. A valid point with a leading zero byte in either coordinate produces a stored decompressed key shorter than 65 bytes, which later fails the exact-length check. Do not repair the padding.

> **MUST REPLICATE THE BUG — invalid 33-byte compressed points can panic.** Length is the only static point check. Decompression may return nil coordinates; the receive path dereferences them without checking. The enclosing VM's panic behavior, including the resulting error/rollback, is specified in modules 5 and 8. Do not add early curve validation unless the reference path does so.

## 8. PoW hash primitive boundary

The full accounting algorithm belongs to module 6, but the cryptographic contract is fixed here.

- Data hash is SHA3-256(raw address20 || previous hash32).
- A trial preimage is nonce bytes followed by data hash in a fresh 40-byte buffer.
- The trial value is the first eight digest bytes of SHA3-256(trial preimage).
- Those eight bytes are interpreted for comparison as an unsigned 64-bit little-endian number.
- Target encoding is also unsigned little-endian.
- Equality passes: the comparison implements `trial >= target`, despite being named `greaterDifficulty` ([`pow/pow.go:94-108`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L94-L108)).

The test fixture fixes one data hash to `5b52014cd1d1fad1e7528f1450847f56341728bc59316d35ac6582904d659ff6` and a valid nonce to `135759ef94039b2e` at [`vm/embedded/tests/plasma_test.go:142-159`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/plasma_test.go#L142-L159).

> **MUST REPLICATE THE BUG — digest truncation is little-endian.** Do not treat the first eight digest bytes as the usual big-endian integer, and do not take the last eight bytes.

## 9. Wallet encryption (non-consensus but externally observable)

### 9.1 Types, constants, and derivation

The password hash holds `password [32]byte` and `salt []byte`. Encryption generates a 16-byte CSPRNG salt and derives 32 bytes with Argon2id using exactly: time `1`, memory `64*1024` KiB, parallelism `4`, output length `32`. Decryption takes the salt from JSON but hardcodes all other parameters to the same values ([`wallet/password.go:8-27`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/password.go#L8-L27)).

Encryption is AES-256-GCM with:

- key: all 32 Argon2id output bytes;
- nonce: 12 CSPRNG bytes;
- plaintext: raw BIP-39 entropy;
- additional authenticated data: exact ASCII `zenon` (`7a656e6f6e`);
- ciphertext output: GCM ciphertext followed by the standard 16-byte authentication tag.

Definition: [`wallet/crypto.go:13-49`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/crypto.go#L13-L49).

Deterministic test-seam vector, produced with the pinned Argon2 implementation and fixed randomness:

- password UTF-8 `test` (`74657374`);
- salt `000102030405060708090a0b0c0d0e0f`;
- derived key `d739534d1780f093a7f0ee7976b4ea517092e858347bf02cb5f110acc8fd1ae4`;
- nonce `101112131415161718191a1b`;
- plaintext entropy `000102030405060708090a0b0c0d0e0f`;
- AAD `7a656e6f6e`;
- GCM output, including the trailing 16-byte tag, `244cc82c66f12f5dac609de16da9c2fa8bb26079a919e3911046ed959cc28666`.

The keyfile constants are version integer `1`, cipher name `aes-256-gcm`, and KDF name `argon2.IDKey` ([`wallet/keyfile.go:12-16`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keyfile.go#L12-L16)). `KeyFile` fields, in JSON emission order, are:

1. exported `Path string`, with default JSON key `Path` because it has no tag;
2. `baseAddress`, a Bech32 address string;
3. `crypto`, containing `cipherName`, `kdf`, `cipherData`, `nonce`, `argon2Params` in that order;
4. `version`, JSON number;
5. `timestamp`, signed 64-bit Unix seconds.

Inside `argon2Params`, the sole field is `salt`. `cipherData`, `nonce`, and `salt` use `0x`-prefixed hexadecimal JSON strings through `hexutil.Bytes`. Types and order are at [`wallet/keyfile.go:18-39`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keyfile.go#L18-L39). Writing uses four-space indentation, no extra newline, and file mode `0700` ([`wallet/keyfile.go:67-73`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keyfile.go#L67-L73)). Timestamp is `time.Now().UTC().Unix()` ([`wallet/keystore.go:89-102`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keystore.go#L89-L102)).

### 9.2 Ordered keyfile validation/errors

After JSON decoding, validation order is:

1. version must equal `1`, else `unable to read KeyFile. Invalid version`;
2. cipher name must equal `aes-256-gcm`, else `unable to read KeyFile. Invalid cipherName`;
3. KDF must equal `argon2.IDKey`, else `unable to read KeyFile. Invalid key derivation function (KDF)`.

This ordering is at [`wallet/keyfile.go:41-65`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keyfile.go#L41-L65). On decryption, any ordinary GCM authentication/open error is normalized to `the key store could not be decrypted with the provided password`; successfully decrypted bytes are then validated as BIP-39 entropy ([`wallet/keyfile.go:75-87`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/keyfile.go#L75-L87)). Error literals are at [`wallet/errors.go:5-15`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/errors.go#L5-L15).

> **MUST REPLICATE THE BUG — algorithm parameters are absent from JSON.** Only salt is serialized. Time, memory, parallelism, and output length are implicit hardcoded values. Do not honor alternative Argon2 parameters supplied as extra JSON fields.

> **MUST REPLICATE THE BUG — `Path` is serialized and can overwrite the read path.** `Path` is exported without `json:"-"`. JSON unmarshal can replace the path initially supplied to `ReadKeyFile`; JSON marshal emits it as `Path`.

> **OPEN QUESTION — malformed GCM nonce crash surface.** Go's GCM `Open` panics rather than returns an error when nonce length is not 12. The wrapper does not validate nonce length. Confirm the exact top-level node/RPC recovery behavior before declaring the externally visible error; this is not a consensus path.

## 10. P2P cryptographic suite boundary (non-consensus)

Exact packets and handshake state machines are module 10. The primitive suite that must not be substituted is:

- persistent node identity: secp256k1 ECDSA; node ID is the 64 bytes `X32 || Y32` without `04` ([`p2p/discover/node.go:196-217`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/discover/node.go#L196-L217));
- discovery signature: recoverable `R32 || S32 || V1` over Keccak-256(packet type byte || RLP body); packet MAC/hash is Keccak-256(signature || signed data) ([`p2p/discover/udp.go:444-463`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/discover/udp.go#L444-L463));
- encrypted handshake: secp256k1 ECIES, 32-byte random nonces, ephemeral secp256k1 ECDH, recoverable signatures, and the fixed legacy non-EIP-8 message lengths in [`p2p/rlpx.go:45-68`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/rlpx.go#L45-L68);
- session secrets: `shared = Keccak(ecdhe || Keccak(respNonce || initNonce))`, `AES = Keccak(ecdhe || shared)`, `MAC = Keccak(ecdhe || AES)`, `token = Keccak(shared)` ([`p2p/rlpx.go:218-249`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/rlpx.go#L218-L249));
- frame encryption: AES-256-CTR with all-zero 16-byte IV; MAC mixing uses AES-256 and a running SHA3-256 state, truncating MACs to 16 bytes ([`p2p/rlpx.go:509-529`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/rlpx.go#L509-L529), [`p2p/rlpx.go:622-631`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/rlpx.go#L622-L631)).

Cryptographic length constants are: shared-key half length `16`, signature `65`, uncompressed public key without prefix `64`, nonce/hash `32`, plaintext auth message `194`, plaintext auth response `97`, fixed ECIES overhead `113`, encrypted auth message `307`, and encrypted auth response `210` bytes ([`p2p/rlpx.go:45-58`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/rlpx.go#L45-L58)). Discovery version is `4`; its envelope is hash `32` plus signature `65`, followed by one packet-type byte and RLP payload ([`p2p/discover/udp.go:37-38`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/discover/udp.go#L37-L38), [`p2p/discover/udp.go:400-407`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/discover/udp.go#L400-L407)).

Note the RLPx MAC state uses FIPS SHA3-256 (`sha3.New256`), while secret derivation and discovery use legacy Keccak. This unusual mixture is explicit at [`p2p/rlpx.go:227-242`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/p2p/rlpx.go#L227-L242).

## 11. Nondeterminism, arithmetic, and state effects

### 11.1 Deterministic consensus paths

- SHA3-256, SHA-256, Keccak-256, RIPEMD-160, Ed25519 signatures, and the pinned secp256k1 signer are deterministic for fixed bytes.
- No floating-point arithmetic occurs in this module.
- No consensus hash iterates a Go map. HTLC's digest-size map is accessed by explicit key; it is not iterated ([`vm/embedded/definition/htlc.go:78-81`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/definition/htlc.go#L78-L81)).
- Arbitrary-precision integers in public-key ID construction parse X/Y as unsigned big-endian. PoW target arithmetic is arbitrary precision until explicitly narrowed to 64 bits; module 6 specifies its edge cases.
- Required wraparound: hardened index addition is unsigned 32-bit; swap string length and legacy signature-header arithmetic are unsigned 8-bit.

### 11.2 Randomness and time

`GetEntropyCSPRNG(n)` allocates exactly `n` bytes and fills all bytes from the operating-system CSPRNG. Failure panics with `reading from crypto/rand failed: ` followed by the underlying error ([`wallet/crypto.go:50-57`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/wallet/crypto.go#L50-L57)). It is used for:

- wallet salt (16 bytes) and AES-GCM nonce (12 bytes);
- PoW search starting nonce (8 bytes), which affects which valid nonce is found but not acceptance ([`pow/pow.go:25-37`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L25-L37));
- P2P identity generation, ECIES ephemeral keys, and 32-byte handshake nonces.

Wallet timestamp uses wall-clock Unix seconds. None of this randomness or wallet time enters ledger validation or a state commitment.

### 11.3 State transitions

The pure primitives in sections 2–8 perform no state reads or writes. Their consensus-visible outputs become keys, hashes, signatures, or validation inputs in later modules. Wallet encryption reads no chain state and writes one JSON keyfile as specified in section 9. P2P primitives alter only connection/session state. There is therefore no consensus DB key/value write ordering to specify for module 1.

## 12. Mainnet anchors

The embedded mainnet configuration fixes chain identifier `1`, timestamp `1637755200`, spork address `z1qpxswrfnlll355wrx868xh58j7e2gu2n2u5czv`, and extra data exactly `000000000000000000004dd040595540d43ce8ff5946eeaa403fb13d0e582d8f#We are all Satoshi#Don't trust. Verify` at [`chain/genesis/embedded_genesis_string.go:4-9`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/embedded_genesis_string.go#L4-L9). The mainnet genesis momentum hash is `9e204601d1b7b1427fe12bc82622e610d8a6ad43c40abf020eb66e538bb8eeb0`, asserted at [`chain/genesis/embedded_genesis_test.go:10-12`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/embedded_genesis_test.go#L10-L12) and checked against the generated genesis at [`chain/genesis/embedded_genesis_test.go:44-46`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/embedded_genesis_test.go#L44-L46).

The canonical mainnet genesis input is the byte sequence between the raw-string backticks in `chain/genesis/embedded_genesis_string.go`. At the pinned commit it is exactly **3,110,907 bytes** and its ordinary file-integrity SHA-256 (not a Zenon consensus hash) is `be1ea67ecc33f1effe3bac86c7b23f94916bdc654cbf7db0a80e3244e6038206`. The containing Go source file is 3,110,957 bytes and has SHA-256 `e93eed28a65182ddbf997499704f01de6654a652a147bff83c5beb95123a8fe8`. The exact raw payload is bundled at [`fixtures/mainnet-genesis.json`](./fixtures/mainnet-genesis.json); a conforming distribution MUST ship those bytes without JSON normalization. The literal begins at [`chain/genesis/embedded_genesis_string.go:4`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/embedded_genesis_string.go#L4) and ends at line 110,364.

This hash is an end-to-end anchor, not a primitive-only vector: reproducing its full preimage requires modules 2–4 and 8.

## 13. Open questions

> **OPEN QUESTION — secp256k1 backend equivalence.** The source pins `go-ethereum v1.10.22` and invokes its recoverable signing/recovery APIs. The concrete vectors in this document fix normal behavior, but malformed `(R,S,V)` error strings and any backend-specific edge behavior should be exhaustively differential-tested against the exact pinned dependency. Consensus call sites generally normalize those errors; direct helper exposure does not always do so.

Invalid 33-byte compressed Bridge keys pass static length validation. If decompression returns nil coordinates, receive execution panics; supervisor recovers this as exactly `supervisor - VM panic`, and the account-context snapshot is not committed (`vm/embedded/implementation/bridge.go:1108-1160`; `vm/supervisor.go:150-160`; `vm/constants/errors.go:5-7`).

> **OPEN QUESTION — mainnet signature corpus.** The repository contains deterministic unit vectors and the mainnet genesis anchor but no checked-in corpus of signed mainnet blocks. The separately checksummed first-10,000-momentum artifact required by `conformance-tests.md` must include every `(preimage, hash, public key, signature, address)` tuple; until published, this evidence is external to the source tree.

> **RESOLVED (was OPEN QUESTION) — `BigIntToBytes` ownership.** Module 2 now states these exact semantics (32-byte left-pad, nil = zero = 32 zero bytes, unsigned magnitude so the sign is dropped, >32-byte magnitudes pass through untruncated) in its fixed-width helpers section, and module 3 applies them to balance and chain-plasma values. Residual nit: the >32-byte pass-through and sign drop are stated as normative prose rather than a `MUST REPLICATE THE BUG` callout. Original question retained below for the record. `common/bytes.go` also defines the fixed-width big-integer conversion used in ledger hash preimages: `BigIntToBytes` maps nil to 32 zero bytes and otherwise left-pads `int.Bytes()` to 32 — so a negative value contributes its absolute-value magnitude (the sign is silently dropped) and a magnitude wider than 32 bytes passes through unpadded and untruncated; `BytesToBigInt` maps empty to zero ([`common/bytes.go:33-46`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L33-L46)). This module defers ledger preimages to module 3; confirm module 3 states these exact semantics (with MUST REPLICATE markers for the sign drop and the 33-byte pass-through) — if it does not, that is a consensus-critical specification gap.

> **RESOLVED (was OPEN QUESTION) — address DeProto panic text ownership.** Module 2's protobuf wrapper section now reproduces the misleading text: deserializing a present address wrapper with the wrong byte length panics, and the panic text incorrectly says `wanted hash size 32` even though it checks address size 20, citing [`common/types/address.go:137-143`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L137-L143). Original question retained below for the record. `DeProtoAddress` panics with the hash-flavored, wrong-number message `invalid DeProto - wanted hash size 32 but got N` for malformed protobuf addresses, because the format string reuses `HashSize` even though the wanted address size is 20 ([`common/types/address.go:137-144`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/address.go#L137-L144)). Protobuf decoding belongs to module 2; confirm module 2 reproduces this exact misleading text rather than a corrected `address size 20` wording.
