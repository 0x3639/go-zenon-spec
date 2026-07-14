# Module 5 — Account-block and momentum validation

## Validation entry path

Network account blocks are passed through `Supervisor.ApplyBlock`, which rejects stand-alone contract-send blocks with exactly `can't apply BlockTypeContractSend` — the verifier sentinel `account-block type is invalid (batched blocks should not exist as stand-alone)` surfaces only when the verifier methods are invoked directly, and both network importers skip type-4 blocks without error — then runs raw account validation, executes the VM (see “VM execution between raw and transaction validation”), derives a patch, then runs transaction validation. Panics anywhere in raw validation/VM/packing are recovered as `supervisor - VM panic` (`constants.ErrVmRunPanic`) ([`vm/supervisor.go:72-77`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L72-L77), [`vm/supervisor.go:200-227`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L200-L227)). Network momentums are raw-validated, applied to a momentum context, patch-packed, then transaction-validated; panics are likewise recovered to `supervisor - VM panic` ([`vm/supervisor.go:78-103`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L78-L103)).

The public verifier methods are separable: `AccountBlockTransaction` does **not** rerun raw account checks, and `MomentumTransaction` does **not** rerun raw momentum checks ([`verifier/account_block.go:83-115`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L83-L115), [`verifier/momentum.go:45-62`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L45-L62)). Check order is observable: the first failure is returned.

## Exact error strings

All verifier sentinel strings are defined verbatim at [`verifier/errors.go:17-85`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/errors.go#L17-L85). The ordered rules below use exact text. Internal wrappers are `internal error while verifying - <cause>`; descendant wrappers are `account-block descendant block failed to pass verifications - <cause>` ([`verifier/errors.go:9-15`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/errors.go#L9-L15)). Preserve spelling errors such as `from-block-hash is nor provided` and `timestamp is is lower`.

## Raw account-block context checks

Before ordinary fields, a stand-alone block of type 4 returns `account-block type is invalid (batched blocks should not exist as stand-alone)`. Then context checks run in this exact order ([`verifier/account_block.go:38-99`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L38-L99)):

1. `Height==0` → `account-block height must be higher than 0`.
2. `Height==1 && PreviousHash!=0` → `account-block prevHash must be zero`.
3. `Height!=1 && PreviousHash==0` → `account-block prevHash must not be zero`.
4. zero momentum acknowledgment → `account-block momentum-acknowledged missing`.
5. acknowledged momentum snapshot absent → `account-block momentum-acknowledged points to missing momentum`.
6. account snapshot at `(Address, Previous())` exists → continue.
7. Otherwise read the globally cemented account frontier. Read errors become internal errors.
8. If global frontier height is greater than `Height-1`, look up `PreviousHash`: if found → `account-block prevHash exists but it has a cemented block on top of it`; otherwise → `account-block prevHeight is cemented but has different hash`.
9. Otherwise → `account-block previous block is missing`.

`Height-1` is wrapping `u64`, although height zero already returned.

## Raw account-block ordered predicates

After context, checks are version, chain identifier, type, amounts, PoW, previous, momentum acknowledgment, from-hash, sequencer ([`verifier/account_block.go:131-160`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L131-L160)).

### 1. Version

- zero → `account-block version is missing`;
- not 1 → `account-block version is invalid` ([`verifier/account_block.go:161-169`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L161-L169)).

### 2. Chain identifier

- zero → **`momentum chain-identifier is missing`**;
- not equal to acknowledged store chain ID → `momentum chain-identifier mismatch (belongs to another chain) - expected <expected> but received <received>` ([`verifier/account_block.go:170-178`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L170-L178)).

> **MUST REPLICATE THE BUG — account validation returns momentum errors.** The account-specific chain-ID sentinels exist but are not used here.

### 3. Block type

In order ([`verifier/account_block.go:179-203`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L179-L203)):

1. zero → `account-block type is missing`;
2. genesis receive → `account-block type must not be genesis`;
3. not one of values 1–5 classified send/receive → `account-block type is not supported`;
4. embedded address with a non-contract type → `account-block type is not suitable for contracts`;
5. non-embedded address with a non-user type → `account-block type is not suitable for user-blocks`.

### 4. Amount/address direction fields

For a send, dereference `Amount` and check ([`verifier/account_block.go:204-235`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L204-L235)):

1. negative → `account-block amount can't be negative`;
2. bit length greater than 255 → `account-block amount is too big`; maximum accepted is `2^255-1`;
3. positive with zero token standard → `account-block zts is missing (non-zero amount)`;
4. `FromBlockHash!=0` → `account-block from-block-hash must be zero`.

`ToAddress` may be zero. A nil send amount panics and the supervisor maps it to `supervisor - VM panic`.

For a receive:

1. nonnil/nonzero amount → `account-block amount must be zero`;
2. nonzero token standard → `account-block zts must be zero`;
3. nonzero `ToAddress` → `account-block to-address must be zero`;
4. zero `FromBlockHash` → `account-block from-block-hash is nor provided`.

### 5. PoW syntax

Difficulty zero bypasses nonce validation entirely. Nonzero difficulty on an embedded source address returns `account-block nonce/difficulty is invalid`; otherwise failure of Module 6’s nonce predicate returns the same error ([`verifier/account_block.go:237-247`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L237-L247)). Fused plasma is not checked here.

### 6. Previous block

The height/hash syntactic checks repeat. Height 1 then succeeds. Any embedded address then succeeds without verifying its account frontier. For a non-embedded address, frontier read error is internal; nil frontier is `internal error while verifying - empty frontier account-block`; identifier mismatch is `account-block previous block is missing` ([`verifier/account_block.go:248-281`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L248-L281)).

> **MUST REPLICATE THE BUG — embedded previous continuity is skipped.** Context selection must find the requested historical snapshot, but this predicate does not require that snapshot’s frontier match the new embedded block.

### 7. Momentum acknowledgment

First, acknowledged store frontier must equal the block’s full `HashHeight`; mismatch is an internal error with exact cause `impossible scenario. verifier momentum-store exists but frontier is different. Expected MomentumAcknowledged <x> but got <y> from MomentumStore` ([`verifier/account_block.go:282-289`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L282-L289)).

- Batched block (send from embedded address): return success immediately.
- Contract receive: each descendant acknowledgment must equal parent or return `account-block momentum-acknowledged must have the same value for batched blocks`; then the send block confirmation height must equal acknowledged height or return `account-block momentum-acknowledged points to invalid momentum for auto-generated blocks`.
- Other block with nonzero predecessor: load previous by height. If previous acknowledgment height is greater than current → `account-block momentum-acknowledged points to an older momentum than previous`. Equality is accepted ([`verifier/account_block.go:291-325`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L291-L325)).

The previous block is dereferenced without nil check in the last branch.

### 8. Receive source

Sends skip. Receives load `FromBlockHash`; read error is internal, missing returns `account-block from-block doesn't exist`. If receiver differs from the send’s `ToAddress`, reject with `account-block from-block receiver mismatch` only when the **current global frontier** height is at least `10109240`. Before that height, mismatch is accepted. Finally, an existing account received marker returns `account-block from-block already received` ([`verifier/account_block.go:17-19`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L17-L19), [`verifier/account_block.go:327-354`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L327-L354)).

> **MUST REPLICATE THE BUG — enforcement uses node frontier, not acknowledgment.** The fork switch is `frontierStore.Identifier().Height`, making validation dependent on the ledger state at evaluation time rather than the block’s acknowledged height.

### 9. Embedded receive sequencer

Non-embedded or non-receive succeeds. Otherwise obtain sequencer front: nil → `account-block failed to pass sequencer checks. Nothing to receive`. Reload send block; read error is internal. If its complete header differs from the sequencer header → `account-block failed to pass sequencer checks. Not next in line to receive` ([`verifier/account_block.go:355-375`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L355-L375)).

## Account-block transaction predicates

Context checks and the stand-alone type-4 rejection run first. Then order is hash, signature, producer, descendants ([`verifier/account_block.go:100-115`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L100-L115), [`verifier/account_block.go:383-398`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L383-L398)).

1. Compute hash first. Stored hash zero → `account-block hash must not be zero`; unequal → `account-block hash is different than the one computed` ([`verifier/account_block.go:426-438`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L426-L438)).
2. Embedded source: nonempty public key → `account-block publicKey must be zero`; then nonempty signature → `account-block signature must be zero`; otherwise success. User source: empty signature is checked before empty public key, returning `account-block signature is missing` or `account-block publicKey is missing`; verification error or false returns `account-block signature is invalid` ([`verifier/account_block.go:399-425`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L399-L425)).
3. Embedded source skips producer. User source requires `PubKeyToAddress(PublicKey)==Address` or `account-block publicKey doesn't correspond to the address` ([`verifier/account_block.go:439-450`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L439-L450)).
4. Any descendants on a parent that is not an embedded receive → `account-block descendant blocks must be empty`. Otherwise raw-validate each descendant in order using the parent’s account and momentum stores; first failure is wrapped as descendant verification ([`verifier/account_block.go:451-466`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L451-L466)). Descendant hashes/signatures/producers are not transaction-validated here.

> **MUST REPLICATE THE BUG — descendant validation has no frontier store.** The descendant verifier is constructed without the `frontierStore` used by the receive-source check ([`verifier/account_block.go:451-466`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L451-L466)). A descendant receive whose address differs from its send’s `ToAddress` reaches the receiver-mismatch branch ([`verifier/account_block.go:340-345`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L340-L345)) and dereferences nil: `supervisor - VM panic` through the supervisor, an unrecovered panic through a direct `AccountBlockTransaction` call. Do not return the mismatch sentinel there. In the supervisor path the VM’s contract-receive regeneration comparison rejects forged descendants first, so this panic is reachable mainly through the separable verifier API.

> **MUST REPLICATE THE BUG — user-block `ChangesHash` is unauthenticated.** No account transaction predicate compares the VM patch hash with `AccountBlock.ChangesHash`; the account hash and signature also exclude it. User blocks may carry arbitrary `ChangesHash` and still validate end to end. Contract receives are the exception: the VM regeneration comparison (see “VM execution between raw and transaction validation”) authenticates theirs. The enclosing momentum’s patch commitment is what authenticates cemented state.

> **MUST REPLICATE THE BUG — declared data-size error is not a verifier result.** No verifier predicate returns `account-block data field is too big`. Base-plasma calculation does return it for non-contract sends above 16 KiB, but the normal network apply path immediately panics through `DealWithErr`, so supervisor exposes `supervisor - VM panic`; template generation can return the underlying error earlier.

## VM execution between raw and transaction validation

The VM stage runs after raw validation and before transaction validation, so its failures surface even when hash/signature/producer are also invalid: a user send with insufficient total plasma and a garbage signature returns `not enough TotalPlasma provided for account-block (PoW + Fused)`, and only after plasma passes does the same block return `account-block signature is invalid` ([`vm/supervisor.go:200-227`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L200-L227), [`vm/vm.go:90-117`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L90-L117)). Plasma accounting order and its errors are Module 6.

For a send, after plasma, `applySend` proceeds in this order ([`vm/vm.go:118-140`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L118-L140), [`vm/vm.go:74-86`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L74-L86)):

1. Resolve an embedded method for `ToAddress`+`Data`; unless resolution returns `not a contract address`, any resolution error is returned and the resolved method’s `ValidateSendBlock` runs next (Module 8). Through the network apply path, a send to an embedded address whose data resolves to no method already panicked inside Module 6’s base-plasma calculation and surfaces as `supervisor - VM panic`.
2. With a nonzero token standard, balance lower than `Amount` returns exactly `insufficient balance for transfer`. A zero token standard skips the funds check entirely (raw amount checks already forced such sends to amount zero).
3. Only then is the balance subtracted.

For a network contract receive, the VM re-executes the embedded receive from `FromBlockHash` and compares the regenerated block with the received one, in this order ([`vm/vm.go:101-113`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L101-L113)):

1. regenerated `ChangesHash` differs → `auto-received block has different changes-hash expected <regenerated> but got <received>`;
2. regenerated block’s computed hash differs from the received `Hash` → `auto-received block has different hash expected <computed> but got <regenerated block>`.

Contract-receive `ChangesHash` is therefore authenticated by regeneration even though no verifier predicate compares it.

> **MUST REPLICATE THE BUG — hash-mismatch message dumps the regenerated block.** The second operand of the hash-mismatch error formats the entire regenerated `AccountBlock` with Go `%v` (a struct dump such as `&{1 100 5 f16e31dc… …}`), not the received hash, which never appears in the message ([`vm/vm.go:109-112`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L109-L112)).

## Raw momentum context and ordered predicates

Context runs first: `Height==1` → `momentum is not genesis-momentum`; zero previous hash → `momentum prevHash must not be zero`; missing previous snapshot → `momentum previous momentum is missing` ([`verifier/momentum.go:31-44`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L31-L44)). There is no direct height-zero check; height zero with nonzero previous requests predecessor height `MaxUint64` and normally returns previous missing.

Then order is chain ID, version, timestamp, previous, data, content ([`verifier/momentum.go:78-98`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L78-L98)).

### 1. Chain ID

- zero → **`account-block chain-identifier is missing`**;
- mismatch → `account-block chain-identifier mismatch (belongs to another chain) - expected <expected> but received <received>` ([`verifier/momentum.go:99-107`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L99-L107)).

> **MUST REPLICATE THE BUG — momentum validation returns account errors.** This is the inverse of the account-chain-ID bug.

### 2. Version

Zero → `momentum version is missing`; not 1 → `momentum version is invalid` ([`verifier/momentum.go:108-116`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L108-L116)).

### 3. Timestamp

The cached `Timestamp` pointer is used for the first two checks, while `TimestampUnix` is used for monotonicity:

1. `Timestamp.Unix()==0` → `momentum timestamp is missing`;
2. `Timestamp.After(time.Now()+10s)` → `momentum timestamp is in the future (more than 10 seconds)`;
3. previous-store read error → internal;
4. `previous.TimestampUnix >= current.TimestampUnix` → `momentum timestamp is is lower than previous timestamp` ([`verifier/momentum.go:117-133`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L117-L133)).

> **MUST REPLICATE THE BUG — split timestamp representations.** A manually constructed momentum can make cached time disagree with `TimestampUnix`; missing/future and increasing checks then observe different values. Nil cached timestamp panics. Deserialization normally calls `EnsureCache`.

The 10-second check is wall-clock nondeterminism. Equality with `now+10s` is accepted because `After` is strict; scheduling time between constructing the boundary and checking it is observable.

### 4–5. Previous and data

Height-1 and nonzero previous checks repeat. Previous store frontier must exactly equal `momentum.Previous()` or `momentum previous momentum is missing`. Store error is internal ([`verifier/momentum.go:134-151`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L134-L151)). Any nonempty data returns `momentum data must be zero`; nil and nonnil-empty are both accepted ([`verifier/momentum.go:152-157`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L152-L157)). Genesis is the only normal momentum allowed nonempty data.

### 6. Content

Ordered behavior ([`verifier/momentum.go:158-210`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L158-L210)):

1. More than 100 headers → `momentum content is too big`.
2. Build a map from each prefetched block identifier to that block. Nil block panics.
3. If number of distinct prefetched identifiers differs from header count → `momentum content size is different than the size of the prefetched account-blocks`.
4. Iterate headers in stored order. Per address, expected predecessor begins at the cemented account frontier or zero.
5. Lookup block by header `HashHeight`.
6. **Before testing lookup success**, test whether the block is batched; a missing block therefore nil-dereferences.
7. Batched embedded sends are skipped without updating the address head.
8. Intended-but-unreachable-after-nil lookup error is `momentum content header is not present in prefetched account-blocks`.
9. Block effective predecessor mismatch → `gap in previous Expected <expected> but got <actual>`.
10. Update head under the **header’s address** to the block identifier.

> **MUST REPLICATE THE BUG — missing content header panics.** `isBatched(block)` runs before `!ok`; through the supervisor this becomes `supervisor - VM panic`, not the intended error.

> **MUST REPLICATE THE BUG — batched sends do not advance heads.** They are accepted and skipped in continuity accounting.

> **MUST REPLICATE THE BUG — header address is not compared with block address.** The map key is only `HashHeight`; continuity head selection uses header address while block predecessor/identifier come from the prefetched block.

The raw content validator does not require lexicographic canonical header order, unique headers directly, or validity of each account block. Duplicate prefetched identifiers collapse in the map and normally trigger the size error. Full sync first independently applies non-contract-send blocks through account validation ([`protocol/chain_bridge.go:181-209`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L181-L209)).

Both network importers loop over blocks, skip a block whose patch already exists (`GetPatch != nil`), skip stand-alone contract-send (type 4) blocks, call `Supervisor.ApplyBlock`, then add the transaction; the first apply or add error aborts the batch and is returned. They differ in insertion disposition:

- Gossiped account blocks use the non-force pool path `AddAccountBlockTransaction`, so a conflicting block at the same height is subject to the plasma-ratio / hash-tie-break replacement contest (Module 3) and can return `plasma ratio is smaller for current block` or `hash tie-break is worse for current block` ([`protocol/chain_bridge.go:33-55`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L33-L55)).
- Momentum-content blocks during side-chain insertion use `ForceAddAccountBlockTransaction`, which skips the priority contest so a cemented block always replaces a conflicting uncommitted one; the returned block index is `index + start` ([`protocol/chain_bridge.go:182-209`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L182-L209)).

## Momentum application between raw and transaction validation

After raw momentum validation and before packing/transaction validation, `ApplyMomentum` applies each content header to the momentum VM context in stored order. For each header the patch is fetched from the account pool keyed by `(header.Address, header.Identifier())` — header address, matching the content continuity bug — and applied via the momentum store’s `AddAccountBlockTransaction` ([`vm/vm.go:285-295`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L285-L295)). A patch whose dump is empty is silently skipped as batched; any other write error propagates. The mailbox/sequencer/confirmation writes performed here (including their swallowed-error bugs) are Module 3 ([`chain/momentum/ledger_store.go:46-50`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L46-L50)).

> **MUST REPLICATE THE BUG — missing pool patch panics.** A content block that was not previously applied yields a nil `db.Patch`; the first operation is `patch.Dump()`, a nil-interface method call that panics and is recovered by `ApplyMomentum` to `supervisor - VM panic`, not a descriptive error ([`chain/momentum/ledger_store.go:46-50`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/ledger_store.go#L46-L50), [`vm/supervisor.go:78-103`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L78-L103)).

## Momentum transaction predicates

Order is changes hash, momentum hash, signature, producer ([`verifier/momentum.go:217-231`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L217-L231)):

1. `SHA3(Patch.Dump()) != ChangesHash` → `momentum changes-hash is different than the one computed`.
2. `ComputeHash()!=Hash` → `momentum hash is different than the one computed`. There is no separate missing-hash error.
3. Empty signature → `momentum signature is missing`; then empty public key → `momentum publicKey is missing`. Signature verifier error is wrapped `internal error while verifying - <wallet error>`; false → `momentum signature is invalid` ([`verifier/momentum.go:232-265`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L232-L265)).
4. Consensus producer check error is internal; false → `momentum producer is invalid` ([`verifier/momentum.go:266-275`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L266-L275)). Producer election details are Module 7.

## Fork insertion checks outside the verifier

Incoming chain batches assume nonempty input and index first/last. Already matching prefix momentums are skipped. A side chain must link to the local block at `head.Height-1`, be at most 30 momentums behind the local frontier, and have tail height strictly greater than local frontier. Exact errors are:

- `can't link momentums to insert. First momentum Prev is <x> but he have <y>`;
- `can't rollback to <target>. Too far. Frontier is <frontier>. Wanted to be able to insert <head>`;
- `won't insert side-chain which is not longer`;
- rollback failure `unable to rollback to <target>. Reason:<cause>` ([`protocol/chain_bridge.go:113-179`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L113-L179)). There is no cumulative-work comparison; Module 7 specifies fork choice/finality implications.

The `target` returned by `GetMomentumByHeight(head.Height-1)` is dereferenced without a nil check ([`protocol/chain_bridge.go:156-160`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L156-L160)): a detached head whose parent height exceeds the local frontier nil-panics `InsertChain` (no recovery here). Callers guarantee the parent is known — the fetcher checks `getBlock(PreviousHash) != nil` before importing and the downloader anchors batches to a found ancestor — so this is a defensive difference, not a normal-input path. The `<cause>` inside the rollback-failure wrapper can itself be the momentum-pool rollback-target hash mismatch `can't rollback momentums. Expected <x> but got <y> instead` ([`chain/momentum_pool.go:91-93`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum_pool.go#L91-L93)).

## Momentum-pool spork gate after insertion

After a momentum transaction is committed to the chain manager and the insert-momentum event has been broadcast, the pool enumerates the sporks defined at the new frontier. If any spork is activated with enforcement height at or below the frontier height and its ID is absent from the implemented-spork set, the node prints a fixed stdout notice (`===== Error =====` … `Please upgrade your znnd binary` / `znnd is terminating`) and exits the process with status 2; the momentum remains inserted. A spork whose enforcement height equals the frontier height exactly prints a congratulation banner instead. Errors reading spork state propagate as the insertion error ([`chain/momentum_pool.go:28-77`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum_pool.go#L28-L77), [`chain/momentum_pool.go:123-152`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum_pool.go#L123-L152)).

> **MUST REPLICATE — unimplemented active spork terminates the node, after insertion.** There is no rejection path: the check runs only once the momentum is inserted, and the disposition is process exit (status 2), not an error return. Rejecting the momentum or continuing to run diverges from the reference forward-compatibility behavior.

## Nondeterminism and overflow requirements

- Only raw momentum future-time validation depends on wall clock.
- Content maps are used only for lookup/count; no map iteration affects the decision.
- Amount bounds use `big.Int.Sign` and `BitLen`; nil send amount panics.
- Heights and confirmation comparisons are unsigned. Receiver enforcement constant is exactly `10109240`.
- No floating point or random value is used.

## Open questions

> **OPEN QUESTION — historical receiver switch intent.** The code comment dates the height to 2025-04-16. This specification pins the code behavior, but a mainnet replay fixture crossing 10109240 is still required to establish the exact first affected momentum and any pre-existing mismatched receives.

> **OPEN QUESTION — sequencer nil send-block dereference.** The sequencer check reloads the send block and dereferences it as `sendBlock.Header()` with only a read-error guard, no nil-miss guard ([`verifier/account_block.go:355-375`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/account_block.go#L355-L375)). The earlier receive-source check appears to establish existence via the same store, making a nil miss here unreachable on normal input, but this was not exercised by a probe. A Rust port must not introduce a distinct error at this point; whether any input reaches the nil dereference (yielding `supervisor - VM panic`) needs a targeted experiment with a store returning nil-without-error for the from-hash.

> **OPEN QUESTION — direct verifier API compatibility.** Normal network acceptance uses supervisor sequencing. External integrations could invoke transaction verifiers alone and observe the omitted raw checks; the Rust public API should expose equivalent separable stages if compatibility extends beyond node networking.
