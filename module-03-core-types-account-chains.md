# Module 3 — Core types: account blocks, momentums, and account chains

## Contract and provenance

This document specifies observable behavior at go-zenon commit `667a69d9e9a418edf7580b08492ba5dcb9efd63a` (release v0.0.8). Module 2 is authoritative for protobuf and JSON. Module 4 is authoritative for the generic versioned database and commitment machinery. All integers below use unsigned 64-bit Go arithmetic unless stated otherwise; concatenated hash preimages use the fixed-width big-endian encodings from Module 1.

## Account block

### Block-type values

| Value | Name | Classification |
|---:|---|---|
| 1 | genesis receive | receive |
| 2 | user send | send |
| 3 | user receive | receive |
| 4 | contract send | send |
| 5 | contract receive | receive |

No other value is classified as send or receive by the type helpers ([`chain/nom/account_block.go:18-26`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L18-L26), [`chain/nom/account_block.go:206-217`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L206-L217)). Genesis receive is special-cased in the momentum-store mailbox processing ([`chain/momentum/ledger_store.go:94`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L94)).

### Fields and consensus status

In logical order the fields are: `Version u64`, `ChainIdentifier u64`, `BlockType u64`; `Hash Hash32`, `PreviousHash Hash32`, `Height u64`, `MomentumAcknowledged HashHeight`; `Address Address20`; send fields `ToAddress Address20`, `Amount arbitrary-precision signed integer pointer`, `TokenStandard ZTS10`; receive field `FromBlockHash Hash32`; ordered `DescendantBlocks`; `Data bytes`; `FusedPlasma u64`, `Difficulty u64`, `Nonce [8]byte`; derived `BasePlasma u64`, `TotalPlasma u64`; `ChangesHash Hash32`; cached producer, Ed25519 public key, and signature ([`chain/nom/account_block.go:83-119`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L83-L119)).

`Hash`, `BasePlasma`, `TotalPlasma`, `ChangesHash`, producer cache, public key, and signature are not included in the account-block hash. The public key and signature authenticate the computed hash during validation; `ChangesHash` authenticates the separately produced state patch through validation and the enclosing momentum ([`chain/nom/account_block.go:111-118`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L111-L118)).

### Identifier, header, and predecessor

The identifier is `(Hash, Height)`. The header is `(Address, Hash, Height)`. If `DescendantBlocks` is empty, the predecessor is `(PreviousHash, Height-1)` using wrapping `u64` subtraction. If descendants exist, the predecessor is the result of recursively asking the *first* descendant for its predecessor; the parent block’s own `PreviousHash` and `Height-1` do not define pool attachment in that case ([`chain/nom/account_block.go:121-144`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L121-L144)). Thus a zero-height block reports predecessor height `18446744073709551615`.

> **MUST REPLICATE THE BUG — first descendant controls chain attachment.** A batched parent’s effective predecessor is found through only descendant index 0. The remaining descendants do not affect `Previous()`, even if their heights or previous hashes disagree. This is observable in account-pool insertion and rollback.

### Descendant hash and account-block hash

`DescendantBlocksHash` is SHA3-256 of the direct descendants’ stored `Hash` values concatenated in slice order. It neither recursively serializes descendants nor recomputes their hashes. Empty descendants therefore hash to `a7ffc6f8bf1ed76651c14756a061d662f580ff4de43b49fa82d80a4b80f8434a` ([`chain/nom/account_block.go:169-175`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L169-L175)).

The account-block hash is SHA3-256 over this exact concatenation, with no tags or lengths:

1. `Version` as 8-byte big-endian.
2. `ChainIdentifier` as 8-byte big-endian.
3. `BlockType` as 8-byte big-endian.
4. `PreviousHash`, 32 bytes.
5. `Height`, 8-byte big-endian.
6. `MomentumAcknowledged.Bytes()`: acknowledged hash (32), then acknowledged height (8).
7. `Address`, 20 bytes.
8. `ToAddress`, 20 bytes.
9. `BigIntToBytes(Amount)`: unsigned magnitude left-padded to 32 bytes. Nil and zero both contribute 32 zero bytes. A magnitude longer than 32 bytes is not truncated and therefore contributes all of its bytes without a length prefix.
10. `TokenStandard`, 10 bytes.
11. `FromBlockHash`, 32 bytes.
12. `DescendantBlocksHash`, 32 bytes.
13. SHA3-256 of `Data`, 32 bytes.
14. `FusedPlasma`, 8-byte big-endian.
15. `Difficulty`, 8-byte big-endian.
16. nonce, exactly 8 bytes.

This is the complete preimage ([`chain/nom/account_block.go:176-195`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L176-L195)). A fully zero-valued block whose `Amount` is numeric zero hashes to `d154d9b3d6027655e2225bf3b200e15944af0143753358fd584c319071673c19`.

> **MUST REPLICATE THE BUG — signed amounts hash as magnitude.** `BigIntToBytes` uses `big.Int.Bytes()`, which discards the sign, then left-pads. Equal-magnitude positive and negative amounts have identical account-block hash preimages. Validation normally rejects negative transfers, but hashing itself does not distinguish them ([`common/bytes.go:33-39`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L33-L39)).

> **MUST REPLICATE THE BUG — oversized amount is unframed.** Normal amounts occupy exactly 32 bytes, but a magnitude longer than 32 bytes is returned untruncated and has no length prefix before the following TokenStandard. Preserve this primitive behavior even though normal validation rejects such values ([`common/bytes.go:33-39`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L33-L39)).

### Producer and copy behavior

Producer is `PubKeyToAddress(PublicKey)` and is cached on first access. Mutating `PublicKey` afterward does not invalidate the cached producer. Copy deep-copies amount, data, nonce, and descendants; the signature is deep-copied only when nonempty. A nil `Data` or nil `DescendantBlocks` becomes a non-nil empty slice in the copy, which is observable through Module 2's nil-versus-empty JSON encoding. The cached producer pointer and the public-key slice are shallow-copied ([`chain/nom/account_block.go:145-167`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L145-L167), [`chain/nom/account_block.go:197-204`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L197-L204)).

## Account-block transaction

An account-block transaction contains a parent block and a database patch. Its commit sequence is every direct descendant in slice order followed by the parent. `StealChanges` returns the patch and sets the transaction’s patch field to nil; a second call returns nil ([`chain/nom/account_block.go:28-45`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L28-L45)). This ordering determines the height/hash indices installed by the generic manager. A momentum transaction commits exactly the momentum itself and has the same steal-changes semantics ([`chain/nom/momentum.go:18-30`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum.go#L18-L30)).

## Momentum and momentum content

### Fields and identities

A momentum contains `Version u64`, `ChainIdentifier u64`; `Hash Hash32`, `PreviousHash Hash32`, `Height u64`; `TimestampUnix u64`; cached `*time.Time`; `Data bytes`; `Content` as an ordered list of account headers; `ChangesHash Hash32`; cached producer, Ed25519 public key, and signature. `DetailedMomentum` is a momentum plus account blocks corresponding positionally to its content ([`chain/nom/momentum.go:32-56`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum.go#L32-L56)).

Identifier is `(Hash, Height)` and predecessor is `(PreviousHash, Height-1)` with wrapping subtraction. Producer caching behaves exactly as for account blocks. Cache initialization maps `TimestampUnix` to `time.Unix(int64(TimestampUnix),0)`, so values above `MaxInt64` reinterpret as negative signed seconds. It computes a producer only when the public key is not equal to the nil/empty Ed25519 key ([`chain/nom/momentum.go:71-100`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum.go#L71-L100)). Protobuf deserialization always invokes this cache initialization, so decoded momentums carry a populated timestamp cache; momentums built literally or through JSON leave the cache nil ([`chain/nom/momentum.go:117-133`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum.go#L117-L133)).

### Content bytes, sorting, and hash

Each content item is the 60-byte raw account header `Address20 || Height_u64BE || Hash32` ([`common/types/account_header.go:41-46`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/account_header.go#L41-L46)). Content bytes are the items concatenated in stored order; content hash is SHA3-256 of those bytes. Empty content has the standard empty SHA3-256 digest. Construction from blocks takes each block header and sorts ascending by lexicographic comparison of the complete 60 bytes ([`chain/nom/momentum_content.go:10-49`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum_content.go#L10-L49)). Address dominates height, and height dominates hash.

> **MUST REPLICATE THE BUG — non-strict sort predicate.** The comparator returns true for equality (`compare <= 0`), violating the strict-order contract required by Go’s sort. Equal headers may be presented in either order but are byte-identical, so final content bytes remain identical. Preserve duplicates; do not deduplicate ([`chain/nom/momentum_content.go:51-55`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum_content.go#L51-L55)).

Worked unsorted content: zero address/hash at height 2 followed by the same at height 1 has bytes

```text
0000000000000000000000000000000000000000
0000000000000002
0000000000000000000000000000000000000000000000000000000000000000
0000000000000000000000000000000000000000
0000000000000001
0000000000000000000000000000000000000000000000000000000000000000
```

and hashes to `e7214b900f312df974b53f617d4e488a9fede71f2a87de90e9857c65c378b8b6`. `Bytes()` itself never sorts; only `NewMomentumContent` sorts.

### Momentum hash

The momentum hash is SHA3-256 of `Version_u64BE || ChainIdentifier_u64BE || PreviousHash32 || Height_u64BE || TimestampUnix_u64BE || SHA3(Data) || ContentHash || ChangesHash` ([`chain/nom/momentum.go:58-69`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/momentum.go#L58-L69)). `Hash`, cached timestamp, producer, public key, and signature are excluded. The all-zero momentum hashes to `eee4da2b58f91b4ec9ac46ea9b8562e1914d752e21f11038d1482449d083cb4f`.

## Stable account-chain view

An account store is scoped to one address. Its identifier is the frontier block identifier, or zero hash/height when no frontier exists. It exposes a storage sub-database under local prefix `04`; a snapshot is read-only state at that instant ([`chain/account/store.go:10-45`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/store.go#L10-L45)).

Setting the frontier serializes the block and installs it through generic height/hash/frontier indices. Lookup returns nil on `leveldb.ErrNotFound`; other errors pass through; malformed bytes return `failed to deserialize account-block; reason: <error>`. `MoreByHeight(h,n)` performs exactly `n` lookups at `h..h+n-1`, appending nil for holes and using `int(count)` as its loop bound ([`chain/account/account_block.go:12-55`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/account_block.go#L12-L55)).

Balances use key `03 || ZTS10`; values are the 32-byte left-zero-padded big-endian magnitude via `common.BigIntToBytes` (a magnitude longer than 32 bytes is stored untruncated); zero is 32 zero bytes, written rather than deleted. Missing means zero; reads decode any stored bytes as unsigned magnitude. These value bytes enter the account patch and therefore the block `ChangesHash`. Iteration over prefix `03` is database-key order and skips nil values ([`chain/account/balance.go:12-59`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/balance.go#L12-L59), [`common/bytes.go:33-39`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L33-L39)). Received markers use `06 || sendHash32` with value `u64BE(1)`; any existing value is true ([`chain/account/received.go:10-24`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/received.go#L10-L24)).

Cumulative fused (chain) plasma uses key `05`; the value is likewise the 32-byte left-zero-padded `common.BigIntToBytes` magnitude, and missing reads as zero. The VM adds `FusedPlasma` and rewrites this value on every applied non-embedded block, including when `FusedPlasma` is zero, so the write appears in every such block's patch and `ChangesHash`; accumulation semantics and the signed-int64 narrowing bug are Module 6 ([`chain/account/plasma.go:11-36`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/plasma.go#L11-L36), [`chain/account/keys.go:3-9`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/keys.go#L3-L9), [`vm/vm.go:47-73`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L47-L73)).

Embedded receive sequencing stores the last consumed index at key `07`; absent is zero. A mailbox address mismatch panics `not my mailbox`. If consumed equals inserted, front is nil; otherwise it asks for item `last+1`, even if `last > total` ([`chain/account/sequencer.go:11-33`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/sequencer.go#L11-L33)).

> **MUST REPLICATE THE BUG — sequencer read errors become short-slice panics.** The account sequencer-front and mailbox sequencer-size readers special-case only `leveldb.ErrNotFound`. Any other database error falls through with the returned data and calls `BytesToUint64(data)`, which indexes `data[0:8]`. An error accompanied by nil or fewer than eight bytes therefore panics with the Go slice-bounds failure rather than returning or propagating the database error ([`chain/account/sequencer.go:11-17`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/sequencer.go#L11-L17), [`chain/account/mailbox/mailbox.go:114-120`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/mailbox/mailbox.go#L114-L120), [`common/bytes.go:29-31`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L29-L31)).

## Mailboxes

A mailbox is scoped under the recipient address and uses these local keys:

| Key | Value |
|---|---|
| `04 || sendHash32` | historical unreceived marker, `u64BE(1)`; never deleted on receive |
| `05 || sendHash32` | pending marker, `u64BE(1)`; deleted on receive |
| `06 || sendHash32` | protobuf account header of the receiving block |
| `07` | total sequencer inserts, `u64BE` |
| `08 || sequence_u64BE` | protobuf account header |

Mark-unreceived writes historical then pending marker. If the second write fails, the first remains in the current patch. Mark-received deletes only pending. Marking a receive serializes its header and stores it by send hash. Sequencer push increments/writes total before serializing and writing the item ([`chain/account/mailbox/keys.go:3-9`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/mailbox/keys.go#L3-L9), [`chain/account/mailbox/mailbox.go:41-79`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/mailbox/mailbox.go#L41-L79), [`chain/account/mailbox/mailbox.go:114-130`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/mailbox/mailbox.go#L114-L130)).

Pending enumeration iterates lexicographically by full key, hence ascending send hash. It decrements unsigned `atMost` after each append and returns when it reaches zero ([`chain/account/mailbox/mailbox.go:84-112`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/mailbox/mailbox.go#L84-L112)).

> **MUST REPLICATE THE BUG — `atMost == 0` means effectively unlimited.** The first result decrements zero to `MaxUint64`, so a zero limit walks the entire mailbox unless it contains `2^64` entries.

Malformed stored headers cause a panic, not a returned error. The wrapper is `m.Deserialize failed, Error: <error>`; non-not-found database errors panic directly ([`chain/account/mailbox/mailbox.go:14-27`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/mailbox/mailbox.go#L14-L27)).

## Applying account transactions to a momentum

The stable momentum store nests account state under `03 || address20` and mailboxes under `04 || address20`. Applying an account patch follows this order ([`chain/momentum/ledger_store.go:21-53`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L21-L53)):

1. If `patch.Dump()` is empty, return success and do nothing. This skips batched descendant entries.
2. Capture the current momentum identifier.
3. Apply the patch to `03 || header.address`. **If apply returns an error, return nil/success**.
4. Read the account ZNN balance and mirror it into the momentum-level balance index.
5. Load the block by header address and height. Header hash is not checked. Nil returns `can't find block for header <header>`.
6. Process the parent, then each direct descendant in order.
7. For each, write global `hash -> header`; write confirmation height as current momentum height plus one.
8. Send (types 2 and 4 only): mark recipient mailbox unreceived; if recipient is embedded, append header to its sequencer.
9. Every other block type except genesis receive (type 1): load the send by `FromBlockHash`; nil returns `Impossible. Can't find from-block in store`; write the receive header into the sender mailbox and delete the recipient pending marker.

> **MUST REPLICATE THE BUG — the receive path is the else-branch, not a receive-type check.** Dispatch is `IsSendBlock` (types 2, 4) versus `BlockType != 1`. Unclassified block types (0, 6, ...) fall into the receive path and dereference `FromBlockHash`; with a zero from-hash this surfaces `Impossible. Can't find from-block in store` ([`chain/momentum/ledger_store.go:85-111`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L85-L111)).

Global account-header key is `09 || hash32`. Confirmation is `05 || hash32 -> u64BE(momentumHeight+1)`; reading the confirmation height of an unknown hash returns height 0 with no error ([`chain/momentum/keys.go:5-11`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/keys.go#L5-L11), [`chain/momentum/account_block.go:11-49`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/account_block.go#L11-L49), [`chain/momentum/confirmed.go:10-26`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/confirmed.go#L10-L26)).

> **MUST REPLICATE THE BUG — swallowed database failures.** Failure applying the account patch returns success at line 53; failure writing confirmation height also returns success at line 82. These paths can leave a partial patch ([`chain/momentum/ledger_store.go:46-83`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L46-L83)).

> **MUST REPLICATE THE BUG — header hash ignored on primary lookup.** `GetAccountBlock(header)` retrieves only `address,height`; it does not compare the returned hash with `header.Hash` ([`chain/momentum/account_block.go:15-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/account_block.go#L15-L20)).

## Uncommitted account pool and fork replacement

Each address has an in-memory version manager layered over stable state ([`chain/account_pool.go:32-45`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L32-L45)). Insertion order is observable:

1. Reject nil locker with `insertLocker can't be nil`, then lock pool changes.
2. If effective predecessor equals current frontier, fast-forward add.
3. Otherwise look up the current block at candidate height; wrap database errors.
4. If the same identifier exists, return success.
5. Reject when stable height is at least candidate height; reason `older than stable identifier`.
6. Look up height `candidateHeight-1`; error is wrapped, nil and identifier mismatch both report reason `missing previous`.
7. Unless force-add, compare priority with the incumbent.
8. Pop until the manager frontier equals the effective predecessor, then add.

The common sentinel text is `failed to insert account-block-transaction`; wrappers use `%w` ([`chain/account_pool.go:19-22`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L19-L22), [`chain/account_pool.go:48-82`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L48-L82), [`chain/account_pool.go:94-163`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L94-L163)).

Priority compares `candidate.TotalPlasma * incumbent.BasePlasma` and `incumbent.TotalPlasma * candidate.BasePlasma`. Smaller loses. Equal products lose when candidate hash is lexicographically greater than **or equal to** incumbent. Errors are exactly `plasma ratio is smaller for current block` and `hash tie-break is worse for current block` ([`chain/account_pool.go:84-92`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L84-L92)).

> **MUST REPLICATE THE BUG — wrapping priority products.** Cross-products are `u64` and overflow modulo `2^64`. Do not widen them.

> **MUST REPLICATE THE BUG — equal hash loses.** The tie breaker uses `compare > -1`; equality is worse. The earlier identical-identifier check normally masks this.

After momentum insertion the pool gathers manager addresses from an unsorted Go map, reconstructs each independently, and re-applies remaining blocks by ascending height. Momentum deletion discards all managers ([`chain/account_pool.go:207-269`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L207-L269)).

Pool reads are serialized by the pool mutex. `GetPatch(address,identifier)` returns the version manager's patch for the exact identifier, or nil if that version has no retained patch. `GetAccountStore(address,identifier)` returns the stable account store when its identifier is exactly equal; returns nil and logs reason `older than most stable account` when the requested height is below the stable height; otherwise it asks the uncommitted version manager for that exact identifier and returns a snapshot-backed account store. A missing version returns nil and logs reason `missing-db`. Equality is full `HashHeight` equality, while the too-old rejection compares height only ([`chain/account_pool.go:165-205`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L165-L205), [`common/db/versioned_db.go:96-100`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L96-L100), [`common/db/versioned_db.go:291-309`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L291-L309)).

> **MUST REPLICATE THE BUG — rebuild failures are swallowed and partial.** `InsertMomentum` logs any rebuild error and returns normally. Each address's manager is deleted before its blocks are re-applied, so on a re-apply failure that address loses its uncommitted chain entirely, and every address not yet processed keeps its stale pre-momentum manager ([`chain/account_pool.go:207-214`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L207-L214), [`chain/account_pool.go:243-260`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L243-L260)).

Candidate content is capped at 100 blocks including descendants. The scan accumulates through consecutive contract-send blocks and commits a batch only upon a non-contract-send. If the batch would exceed 100, scanning stops; a trailing all-contract-send batch is omitted ([`chain/account_pool.go:24-26`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L24-L26), [`chain/account_pool.go:271-318`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L271-L318)).

> **MUST REPLICATE THE BUG — producer selection begins in map order.** Uncommitted address chains are collected by unsorted map iteration before the 100-block cap. Canonical content sorting fixes final order, not which blocks were selected.

## Momentum lookup semantics

Momentum frontier/by-hash/by-height return nil on not-found. Higher range is `[height,height+count)`; lower returns up to count ending at height and clamps to genesis height 1. Holes append nil. By-hash dereferences a missing result before reading height ([`chain/momentum/momentum.go:22-61`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/momentum.go#L22-L61), [`chain/momentum/momentum.go:80-89`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/momentum.go#L80-L89)). Prefetch preserves content order and retrieves by address/height without comparing hash ([`chain/momentum/momentum.go:64-78`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/momentum.go#L64-L78)).

The momentum store identifier is zero hash/height when the frontier is nil or the frontier lookup returns `leveldb.ErrNotFound`; any other error panics through the common error handler. `GetBlockWhichReceives(sendHash)` first resolves the send block through the global hash-to-header index, returns `(nil,nil)` if the send is unknown, then reads that sender's mailbox receive-header index and again returns `(nil,nil)` if absent; otherwise it loads the receiving account block by the stored address and height. Errors from the global send lookup or final account-block lookup are returned ([`chain/momentum/ledger_store.go:116-127`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L116-L127), [`chain/momentum/unreceived.go:8-19`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/unreceived.go#L8-L19), [`chain/momentum/account_block.go:35-49`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/account_block.go#L35-L49)).

Time lookup returns the latest momentum strictly before the query. At or before genesis returns nil; after frontier returns frontier. It estimates one height per second and binary-searches nanosecond timestamps ([`chain/momentum/range.go:12-80`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/range.go#L12-L80)). It assumes nondecreasing timestamps. Fallback uses `start.Height + uint64(i-1)`, so unexpected `i=0` wraps ([`chain/momentum/range.go:82-118`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/range.go#L82-L118)).

## Genesis construction relevant to core types

Every genesis account block is version 1, configured chain ID, genesis-receive, height 1, configured address. State is populated first, `ChangesHash` is patch hash, then block hash is computed ([`chain/genesis/account_block.go:51-80`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/account_block.go#L51-L80)). Genesis momentum is version 1, height 1, configured ID/timestamp/extra-data and sorted content; it bypasses normal verification ([`chain/genesis/momentum.go:12-31`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/momentum.go#L12-L31)).

The genesis block set is exactly: one block each for the Pillar, Token, Plasma, and Swap contracts; a Spork contract block only when `SporkConfig` is non-nil; then one block per `GenesisBlocks.Blocks` entry in configuration slice order, skipping addresses already covered by those contract blocks ([`chain/genesis/account_block.go:23-49`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/account_block.go#L23-L49), [`chain/genesis/account_block.go:162-174`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/account_block.go#L162-L174)). Wrapping also applies every `BalanceList` entry whose configured address matches the block being wrapped into the same patch, so contract blocks can carry balances alongside their storage ([`chain/genesis/account_block.go:61-69`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/account_block.go#L61-L69)). Plasma fusion amounts are aggregated per beneficiary in a Go map and saved in map-iteration order; determinism of the resulting `ChangesHash` relies entirely on Module 4 patch canonicalization ([`chain/genesis/account_block.go:118-141`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/account_block.go#L118-L141)).

The genesis momentum has an all-zero `PreviousHash`, `Data` equal to the raw `ExtraData` string bytes, empty public key and signature, and a `ChangesHash` produced by genesis momentum packing; its content is `NewMomentumContent` over all uncommitted genesis pool blocks ([`chain/genesis/momentum.go:12-31`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/momentum.go#L12-L31), [`vm/supervisor.go:177-198`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L177-L198)). Materializing the embedded mainnet configuration reproduces genesis momentum hash `9e204601d1b7b1427fe12bc82622e610d8a6ad43c40abf020eb66e538bb8eeb0` with chain identifier 1, timestamp 1637755200, 103 data bytes, 14094 content headers, and `ChangesHash` `fe37ddbea9fc05b16cd91e8b50d6aa74c1754f00f3339c3512717fe92fdb3d78` ([`chain/genesis/config.go:18-23`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/config.go#L18-L23), [`chain/genesis/shared_tests.go:158-166`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/shared_tests.go#L158-L166), [`chain/genesis/embedded_genesis_test.go:10-12`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/genesis/embedded_genesis_test.go#L10-L12)).

## Nondeterminism and arithmetic requirements

- Hashing is deterministic for a fixed ordered object graph.
- Map iteration affects producer candidate selection and rebuild order; canonical sorting fixes only included-header order.
- `big.Int` is unbounded signed in memory but unsigned magnitude in hashes/storage.
- Height arithmetic and priority multiplication wrap as `u64`.
- Timestamp caching converts through signed `int64`. No floating point and no randomness occurs.
- Mutexes serialize mutation, but momentum event callbacks run with the pool mutex temporarily released ([`chain/momentum_pool.go:28-76`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum_pool.go#L28-L76)).

## Open questions

> **OPEN QUESTION — reachability of corrupt-state paths.** The exact defensive outcomes known from source, including swallowed errors, nil dereferences, and short-slice panics, are specified above. What remains unknown is whether valid network input can induce the required LevelDB corruption or injected-failure conditions.

> **OPEN QUESTION — equal-item sort runtime.** Equal-header pointer order depends on the pinned Go sort implementation, but consensus bytes cannot distinguish equal items.
