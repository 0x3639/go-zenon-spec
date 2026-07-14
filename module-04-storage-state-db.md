# Module 4 — Storage layer and state database

## Contract and the absence of a state root

go-zenon v0.0.8 does **not** maintain a Merkle tree or a consensus “state root.” Each block/momentum transition is committed by `ChangesHash = SHA3-256(Patch.Dump())`. A patch is the ordered record byte stream of the pinned goleveldb `Batch`, not a hash of the resulting full key/value set ([`common/db/patch.go:118-126`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L118-L126), [`vm/supervisor.go:239-305`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L239-L305)).

Accordingly, “byte-identical state root” means:

1. consensus requirement: identical patch dump and `ChangesHash` for every accepted account block and momentum; and
2. audit requirement: identical ordered visible key/value set after every momentum.

The full-state audit digest defined by this specification is SHA3-256 over repeated `u32BE(keyLen)||key||u32BE(valueLen)||value` in ascending raw-key order. This audit digest is **not** written by go-zenon and is not a protocol field; it exists only to make replay comparisons compact. A conforming node must retain the actual patch dump because equal resulting state does not imply equal `ChangesHash`.

## Database interface and delete representation

The visible database supports get/has/put/delete, ascending prefix iteration, prefix subsets, patch application, changes, and snapshots ([`common/db/interfaces.go:29-50`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/interfaces.go#L29-L50)). Under the delete-enabling wrapper, the physical value is:

| Visible state | Physical value in the wrapped raw DB |
|---|---|
| absent/deleted | zero bytes |
| present with visible value `V` | `00 || V` |

Thus a present empty value is the one-byte physical value `00`; a tombstone is an empty physical value. `Has` is true for any nonempty physical value. `Get` removes the first byte and treats a zero-length physical value as `leveldb.ErrNotFound`. Public `Delete` writes a tombstone; it does not invoke LevelDB delete at this layer ([`common/db/enable_delete.go:9-59`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/enable_delete.go#L9-L59)).

> **MUST REPLICATE THE BUG — marker byte value is zero, not one.** The name `existsByte` is misleading: the marker is `00`. Treating zero as tombstone without distinguishing physical length destroys every value.

Iteration strips the marker. Tombstones return nil and most consumers skip them. Historical-overlay iteration explicitly skips every raw value of length at most one, which skips tombstones and present empty values alike; point lookup still distinguishes a tombstone (`ErrNotFound`) from a present empty value, but see the rollback-overlay callout below: in reconstructed historical views, rollback delete records are themselves materialized as the present-empty encoding ([`common/db/enable_delete.go:95-110`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/enable_delete.go#L95-L110), [`common/db/skip_deleted.go:11-35`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/skip_deleted.go#L11-L35)).

> **MUST REPLICATE THE BUG — empty visible values disappear from rollback-overlay iteration.** `skipDeleted` tests `len(raw)>1`, so physical `00` is skipped even though point lookup says the key exists with an empty value.

`DisableNotFound` changes only `Get`: not-found becomes non-nil empty bytes and nil error ([`common/db/dissable_notfound.go:7-21`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/dissable_notfound.go#L7-L21)). Contract storage uses this wrapper, so absent contract storage reads as empty bytes.

## Prefix subsets and ordering

A subset with prefix `P` maps visible key `K` to parent key `P||K`. Iterators request `P||requestedPrefix` and strip exactly `len(P)` bytes from returned keys. Nested subsets concatenate prefixes. `Changes()` strips only the current subset prefix from patch keys ([`common/db/subdb.go:16-71`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/subdb.go#L16-L71)).

All LevelDB and memdb prefix iterators use unsigned lexicographic byte order ([`common/db/leveldb.go:25-49`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/leveldb.go#L25-L49), [`common/db/memdb.go:9-43`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/memdb.go#L9-L43)). A merged database is ordered lexicographically across all layers; on an equal key, the earliest layer wins and every layer’s equal-key cursor advances together ([`common/db/merged.go:18-50`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/merged.go#L18-L50), [`common/db/merged.go:110-158`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/merged.go#L110-L158)).

## Patch byte encoding

The dependency is pinned to `github.com/syndtr/goleveldb` commit `2ae1ddf74ef7` ([`go.mod:21`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/go.mod#L21)). `Batch.Dump()` contains no 12-byte database-write header. It is simply records in append order:

- put: byte `01`, unsigned LEB128 key length, key bytes, unsigned LEB128 value length, value bytes;
- delete: byte `00`, unsigned LEB128 key length, key bytes.

Lengths are encoded with Go `binary.PutUvarint` and can occupy up to 5 bytes; 5 bytes is a hard format bound, because the pinned encoder reserves exactly `binary.MaxVarintLen32` bytes per length and a key/value length of 2^35 or more would overrun the reserved buffer and panic rather than emit a longer varint. The exact dependency implementation appends and replays records without sorting ([`leveldb/batch.go:88-125`](https://github.com/syndtr/goleveldb/blob/2ae1ddf74ef7/leveldb/batch.go#L88-L125), [`leveldb/batch.go:128-155`](https://github.com/syndtr/goleveldb/blob/2ae1ddf74ef7/leveldb/batch.go#L128-L155)).

Worked vector: put `aa -> bbcc`, then delete `dd` gives dump `0101aa02bbcc0001dd` and patch hash `f088eae821606070efc0fcebf89229e8b0f6e2447446fe3314feed2e1ab65416`.

`NewPatchFromDump` delegates to the pinned batch decoder and returns its corruption error. `Replay` preserves every record including duplicate keys ([`common/db/patch.go:13-32`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L13-L32)). Applying a patch executes records in order and stops issuing operations after the first database error, returning that error ([`common/db/patch.go:65-81`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L65-L81), [`common/db/patch.go:178-197`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L178-L197)).

> **MUST REPLICATE THE BUG — patch commitment is history-sensitive.** Two patches that yield identical final key/value state can have different hashes due to record order, duplicate writes, or put-then-delete. Never canonicalize an already constructed patch.

### How ordinary state changes become canonical

An editable snapshot places a memdb overlay above its base. `Changes()` scans that overlay in ascending key order and creates one put record per raw overlay key; the delete wrapper converts physical empty values to delete records and strips the marker from present values ([`common/db/memdb.go:19-38`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/memdb.go#L19-L38), [`common/db/enable_delete.go:13-23`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/enable_delete.go#L13-L23), [`common/db/enable_delete.go:64-77`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/enable_delete.go#L64-L77)). Multiple writes to the same overlay key collapse to its final value before `Changes()`. Therefore ordinary VM changes begin key-sorted and unique. Later patch replay/appending—especially frontier records and nested account patches—can add duplicate or non-key-sorted records.

Snapshots add a fresh writable overlay; calling `Changes()` immediately on a snapshot returns an empty patch, not a dump of base state ([`common/db/enable_delete.go:78-80`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/enable_delete.go#L78-L80)).

## Rollback patches

For each record in forward-patch order, rollback construction reads the **pre-patch** database: missing creates delete; existing creates put of the old visible value. It does not simulate earlier forward records while constructing later rollback entries ([`common/db/patch.go:45-63`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L45-L63), [`common/db/patch.go:198-208`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L198-L208)). Duplicate forward keys therefore produce duplicate rollback records containing the same original value. Replaying the complete rollback still ends at that original value.

Historical views are reconstructed by overlaying rollback patches from the requested height+1 through the current frontier. `ApplyWithoutOverride` writes only the first encountered rollback for each raw key; later ones cannot override it. This makes the earliest chronological rollback in that loop win ([`common/db/versioned_db.go:248-289`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L248-L289), [`common/db/patch.go:92-116`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L92-L116)).

In that reconstruction overlay, a rollback **delete** record (meaning the key did not exist before the forward patch) is materialized as the one-byte physical value `00` — byte-identical to a present-empty marker, not a tombstone ([`common/db/patch.go:107-116`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/patch.go#L107-L116)). Through the delete-enabling wrapper stacked on top ([`common/db/versioned_db.go:281-289`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L281-L289)), such keys read as present.

> **MUST REPLICATE THE BUG — historically absent keys read as present-empty.** In a historical view returned by the disk manager, every key that was absent at that height but touched by any later transaction has `Has` = true and `Get` = (empty bytes, nil error) — never `leveldb.ErrNotFound` — while prefix iteration skips it. These views feed VM/verifier execution whenever a block acknowledges a non-frontier momentum, so existence checks against them observe this behavior. A clean-room implementation that materializes rollback deletes as tombstones diverges.

## Generic chain indices

Every versioned account chain and the momentum chain uses these visible keys inside its state namespace ([`common/db/keys.go:3-7`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/keys.go#L3-L7)):

| Key bytes | Visible value |
|---|---|
| `00` | protobuf `HashHeight` frontier identifier |
| `01 || hash32` | height as 8-byte big-endian |
| `02 || height_u64BE` | serialized commit (account block or momentum protobuf) |

`SetFrontier` writes those three in exactly that order: frontier identifier, hash index, height record ([`common/db/store.go:10-31`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/store.go#L10-L31)). Missing frontier is zero hash/height. Corrupt frontier data panics through `DealWithErr`; hash lookup reads any byte length through `BytesToUint64`, whose short-input panic behavior is part of Module 2 ([`common/db/store.go:33-64`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/store.go#L33-L64)).

> **MUST REPLICATE THE BUG — old hash indices are retained.** Setting a new frontier never deletes `01||oldHash` or `02||oldHeight`. Rollback restores prior frontier state via the rollback patch.

## Physical version-manager schema

The disk-backed manager uses raw top-level namespaces ([`common/db/versioned_db.go:16-26`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L16-L26)):

| Physical key | Physical value |
|---|---|
| `55 || visibleFrontierKey` | delete-wrapper encoded frontier state |
| `66 || height_u64BE` | forward `Patch.Dump()` for the transaction whose head has this height |
| `77 || height_u64BE` | rollback `Patch.Dump()` for that transaction |

Cache sizes are L1 400, L2 100, and the L1 height-distance threshold is strictly `<360`; these affect performance, not returned logical bytes ([`common/db/versioned_db.go:16-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L16-L20), [`common/db/versioned_db.go:269-279`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L269-L279)).

Disk-manager lookup semantics ([`common/db/versioned_db.go:221-260`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L221-L260), [`common/db/versioned_db.go:299-322`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L299-L322)):

- `Get(zero identifier)` returns a fresh empty in-memory DB (zero frontier), never nil; this is the genesis-insertion path.
- `Get(identifier)` equal to the snapshot frontier returns that snapshot subset; otherwise it requires the retained `01||hash` index to resolve to exactly `identifier`'s height (`ErrNotFound` or a height mismatch returns nil) before reconstructing.
- `GetPatch` and the rollback read key physical `66||height`/`77||height` by **height only** — the identifier's hash is ignored, so a wrong-hash/right-height identifier still returns the stored dump. The in-memory manager instead keys stored patches by the full identifier and returns nil for an unknown one.

### Add ordering

Disk-manager add performs:

1. Obtain commits; predecessor is first commit’s `Previous`, transaction head is last commit’s identifier. Empty commits panic by indexing.
2. Reconstruct predecessor DB; nil returns exactly `can't find prev`.
3. Steal transaction patch.
4. For every commit in order, serialize it; build the three frontier records in a temporary memdb; obtain their key-sorted patch; replay those records by appending them to the transaction patch.
5. Build rollback against predecessor state over the complete augmented patch.
6. Lock manager and read the frontier identifier **from the snapshot-isolated predecessor DB obtained in step 2** — not from live state. Whenever step 2 returned non-nil, that value equals the predecessor by construction: the frontier-subset case reads the frozen snapshot, the historical-reconstruction case reads the frontier record restored by the first-applied rollback, and a zero predecessor reads a fresh empty memdb.
7. The guard "predecessor equals that frontier" is therefore always satisfied: write forward dump at `66||headHeight`, rollback dump at `77||headHeight`, then apply the forward patch to the `55` namespace of the **live** database. Each write is separate and returns immediately on error.
8. Return nil ([`common/db/versioned_db.go:324-375`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L324-L375), guard at [`common/db/versioned_db.go:358-374`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L358-L374)).

> **MUST REPLICATE THE BUG — the stale-add guard is dead code; stale disk adds persist.** Because the locked check compares the predecessor against the pre-lock snapshot's frontier, it cannot detect a stale predecessor or a concurrent frontier change. A disk `Add` whose predecessor is behind the live frontier (reachable through the retained `01||oldHash` index, or trivially with a zero predecessor) returns nil **and persists**: it overwrites the `66||headHeight` and `77||headHeight` records, applies its patch — including its frontier triplet — on top of live frontier state, and moves the frontier record to its own head while leaving the displaced transaction's keys in place. It never no-ops. The reference's own `TestVersionedDBConcurrentUse` performs exactly such an add and expects success ([`common/db/versioned_db_test.go:68-105`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db_test.go#L68-L105)). Correctness in the running node relies on chain-level insert locking, not on this guard.

> **MUST REPLICATE THE BUG — persistence is not atomic.** Forward patch, rollback patch, and frontier application are separate LevelDB operations. A failure/crash can leave only a prefix of them persisted.

The in-memory manager instead rejects a predecessor mismatch against the **live** frontier (read without the lock) with `can't insert identifier <head>. previous doesn't match with current frontier <frontier>`. For multi-commit transactions it applies the growing cumulative patch once per commit; intermediate commit identifiers map to the final DB snapshot but have empty stored patches ([`common/db/versioned_db.go:101-152`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L101-L152)).

> **MUST REPLICATE THE BUG — memory and disk stale-add behavior differs.** The in-memory manager returns the exact mismatch error above; the disk manager returns nil and persists over the live frontier as described in the dead-guard callout.

### Pop ordering

Disk pop gets current frontier, loads rollback by its height, applies it to `55`, deletes `66||height`, then deletes `77||height`; missing rollback yields nil and will be dereferenced during apply. The three operations are non-atomic ([`common/db/versioned_db.go:376-390`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L376-L390)). Memory pop rejects the stable frontier with `can't rollback stable db`; a missing predecessor map entry returns the truncated exact string `can't find previous for ` ([`common/db/versioned_db.go:154-170`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L154-L170)).

## Full ledger key schema

The momentum frontier’s visible keyspace combines generic keys with:

| Key | Value |
|---|---|
| `03 || address20 || account-local-key` | account chain/state |
| `04 || address20 || mailbox-local-key` | mailbox |
| `05 || accountBlockHash32` | confirmation momentum height, u64BE |
| `08 || address20` | latest mirrored ZNN balance, 32-byte left-zero-padded big-endian magnitude via `common.BigIntToBytes`; zero is 32 zero bytes |
| `09 || accountBlockHash32` | protobuf account header |

([`chain/momentum/keys.go:5-11`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/keys.go#L5-L11)). Account-local keys are generic `00..02`, balance `03||ZTS10`, embedded storage `04||contractKey`, chain plasma `05`, received marker `06||hash`, and sequencer cursor `07` ([`chain/account/keys.go:3-13`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/keys.go#L3-L13)).

Every balance-class value — the ZNN mirror under `08||address20`, account balances under account-local `03||ZTS10`, and chain plasma under account-local `05` — is written through `common.BigIntToBytes`, which is 32-byte left-zero-padded big-endian magnitude; nil/zero encodes as 32 zero bytes, and a magnitude longer than 32 bytes passes through unpadded ([`common/bytes.go:33-39`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L33-L39), [`chain/momentum/balance.go:26-28`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/balance.go#L26-L28), [`chain/account/balance.go:30-35`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/balance.go#L30-L35), [`chain/account/plasma.go:26-36`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/plasma.go#L26-L36)). These bytes are put-record payloads inside account and momentum patches, so a minimal-magnitude encoding diverges every `ChangesHash` at the first balance write. Reads are tolerant (`big.Int.SetBytes` accepts any length), so only the patch bytes expose the difference. Mailbox-local keys are specified in Module 3. Embedded contract keys below account-local `04` are specified per contract in Module 8.

## Commitment-producing state-transition order

Account-block `ChangesHash` is computed from the account context’s sorted overlay patch before generic frontier records are appended by the manager. Momentum application processes content in stored order. The patch applied per content header is the account manager's **stored** patch (`pool.GetPatch`): the VM's sorted records plus the appended per-commit account frontier triplets (descendants first, head last) — not the block's `ChangesHash` preimage ([`vm/vm.go:285-295`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L285-L295), [`chain/account_pool.go:165-170`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account_pool.go#L165-L170), [`chain/nom/account_block.go:33-40`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/nom/account_block.go#L33-L40)). For each transaction the momentum store ([`chain/momentum/ledger_store.go:46-115`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L46-L115)):

1. skips it entirely when the stored patch dump is empty (batched/intermediate commits);
2. applies the patch under `03||address` — an application error is swallowed by `return nil`;
3. unconditionally rewrites `08||address` from the post-patch account store's ZNN balance, changed or not, so every applied nonempty transaction contributes that put record;
4. for the head block and then each descendant, in order: writes `09||blockHash` (protobuf account header) and `05||blockHash` = u64BE(context frontier momentum height + 1) — a confirmation-write error is also swallowed by `return nil`; for send blocks, marks the destination mailbox unreceived (with a sequencer push-back for embedded destinations); for non-genesis receives, marks the receiving header in the sender's mailbox and the received marker in the own mailbox (mailbox-local keys per Module 3).

Duplicate keys collapse in the momentum overlay; afterward `context.Changes()` scans the resulting top-level overlay by full key, so the initial momentum transition patch is globally lexicographically sorted and unique — it therefore contains the account frontier records `03||address||{00, 01||blockHash, 02||u64BE(height)}` of every applied transaction. `packMomentum` hashes that patch. Only when the momentum transaction enters its version manager are its frontier records appended; those appended records are **not** part of `Momentum.ChangesHash` ([`vm/vm.go:277-294`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L277-L294), [`vm/supervisor.go:275-305`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L275-L305), [`common/db/versioned_db.go:338-354`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L338-L354)).

This distinction is mandatory:

- block/momentum `ChangesHash`: VM/context patch only;
- stored forward patch at `66||height`: VM/context patch plus generic frontier records.

For a single-commit transaction the relation is byte-exact: the stored dump at `66||height` equals the `ChangesHash` preimage followed by exactly the three appended frontier records (`00`, `01||hash`, `02||u64BE(height)`, in that order), so SHA3-256 of the stored dump with its last three records removed reproduces the committed `ChangesHash` for both account blocks and momentums.

## Nondeterminism and platform behavior

- Memdb/LevelDB iteration tames map nondeterminism by lexicographic key order.
- Patch replay does not sort; callers that construct patches manually retain call order.
- Manager methods are not internally race-safe: the in-memory `Add` predecessor check reads the frontier without the lock and disk `Pop` takes no lock at all; correctness relies on chain-level insert serialization ([`common/db/versioned_db.go:101-116`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L101-L116), [`common/db/versioned_db.go:376-391`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L376-L391)).
- Historical views share the mutable L1/L2 rollback caches: later `Get` calls extend a cached overlay in place, so a *held* view is not a stable snapshot for keys first touched after it was taken — it can transition from not-found to the present-empty reading described above. All post-mutation answers match what a fresh reconstruction at the new frontier would return ([`common/db/versioned_db.go:251-279`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L251-L279)).
- No floating point, wall clock, or randomness contributes to keys, values, or hashes.
- LevelDB open-file cache is 100 on macOS and 200 elsewhere for the chain manager; consensus DB wrapper uses 20 on macOS and 200 elsewhere. This is operational only ([`common/db/versioned_db.go:35-44`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/versioned_db.go#L35-L44), [`common/db/leveldb.go:14-23`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/db/leveldb.go#L14-L23)).

## Open questions

> **OPEN QUESTION — crash consistency contract.** The reference’s multi-write persistence is observably non-atomic, but consensus replay normally assumes clean shutdown or LevelDB recovery. The Rust implementation must match clean-state behavior; byte-for-byte emulation of every crash cut point requires a separate fault-model decision.

> **OPEN QUESTION — host-size limits.** Patch uvarint lengths originate from Go `int` slice lengths. Inputs large enough to differ between 32-bit and 64-bit hosts are operationally infeasible and go-zenon is deployed as 64-bit; no explicit consensus maximum exists at this layer beyond the encoder's own 2^35 panic bound documented above.

> **OPEN QUESTION — pop after a stale add.** A stale disk add overwrites the `77||height` rollback with one built against pre-stale state, so a subsequent `Pop` at that height is expected to restore a hybrid state (stale keys removed, displaced transaction's keys retained, frontier record rewound). This composite has not been executed against the reference; pin it with a probe (add T1, T2, stale T2', then `Pop`, dump frontier state) before relying on any specific outcome.
