# Module 6 — Plasma and proof-of-work accounting

## Constants

All values are exact integers despite the source’s `2.5`, `3.5`, and `4.5` constant expressions; Go evaluates these at compile time with exact untyped-number semantics, so no runtime floating point occurs ([`vm/constants/plasma.go:27-55`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/plasma.go#L27-L55)).

| Constant | Value |
|---|---:|
| base account block | 21,000 plasma |
| non-contract data byte | 68 plasma |
| embedded simple | 52,500 |
| embedded with withdrawal | 73,500 |
| embedded with double withdrawal | 94,500 |
| fusion units for base plasma | 10 |
| plasma per fusion unit | 2,100 |
| QSR base units per fusion unit | 100,000,000 |
| PoW difficulty per plasma | 1,500 |
| maximum non-contract data | 16,384 bytes |
| maximum fusion units/account | 5,000 |
| maximum fusion plasma/account and total block plasma | 10,500,000 |
| maximum fused QSR base units counted | 500,000,000,000 |
| maximum credited PoW plasma | 94,500 |
| maximum ordinary difficulty | 141,750,000 |

Network block time is 10 seconds. There are 360 momentums/hour; fusion expiry is 3,600 momentums. Minimum fuse is 1,000,000,000 QSR base units (10 QSR) ([`vm/constants/consensus.go:14-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/consensus.go#L14-L20), [`vm/constants/embedded.go:10-24`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/embedded.go#L10-L24), [`vm/constants/embedded.go:64-68`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/embedded.go#L64-L68)).

## Base-plasma calculation

`GetBasePlasmaForAccountBlock` returns in this order ([`vm/plasma.go:85-104`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/plasma.go#L85-L104)):

1. Source address embedded → 0, regardless of type/data/destination.
2. Any receive → 21,000.
3. Send to a non-contract address: if data length >16,384 return `account-block data field is too big`; otherwise `21,000 + 68*len(data)`.
4. Send to embedded contract: resolve ABI method. Resolution error passes through; otherwise return that method’s fixed plasma cost. Module 8 assigns each method its cost class; the class values are the constants above, and composite costs exist — Pillar `Register` and `RegisterLegacy` charge `2 * EmbeddedSimple` = 105,000 ([`vm/embedded/implementation/pillars.go:144-147`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/pillars.go#L144-L147), [`vm/embedded/implementation/pillars.go:206-209`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/pillars.go#L206-L209)).

> **MUST REPLICATE THE BUG — embedded sends are never size-checked.** The 16,384-byte limit is applied only inside the `not a contract address` branch; `MaxDataLength` is referenced nowhere else in the codebase. A send to an embedded contract resolves its method from the leading selector bytes and returns the fixed method cost regardless of data length, so oversized data reaches ABI decoding (Modules 2 and 8) without any size error. Applying the limit to all sends rejects blocks the reference accepts ([`vm/plasma.go:93-102`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/plasma.go#L93-L102), [`vm/constants/plasma.go:41-42`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/plasma.go#L41-L42)).

The network apply path calls this inside `enoughPlasma` and panics on its error via `DealWithErr`; supervisor recovery therefore exposes `supervisor - VM panic`, not the underlying size/ABI error. Template generation may call it earlier and return the underlying error when both supplied fused plasma and difficulty are zero ([`vm/vm.go:47-72`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L47-L72), [`vm/supervisor.go:308-316`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L308-L316)).

> **MUST REPLICATE THE BUG — embedded blocks bypass all accounting.** An embedded source returns before setting `BasePlasma`, computing `TotalPlasma`, checking limits, or adding chain plasma. Caller-supplied/cache values remain untouched and are excluded from the block hash.

## Fusion conversion

`FussedAmountToPlasma` (spelling preserved) maps a `big.Int` amount as follows ([`vm/plasma.go:39-51`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/plasma.go#L39-L51)):

- nil, zero, or negative → 0;
- amount at least 500,000,000,000 → 10,500,000;
- otherwise `floor(amount / 100,000,000) * 2,100`.

Fractional fusion units do not contribute plasma. The cap comparison is inclusive.

The Plasma contract accepts `Fuse(address beneficiary)` only with QSR, amount at least 1,000,000,000, and amount divisible by 100,000,000; ABI/unpack failure is `invalid unpack method data`, token/amount failures are `invalid token or amount`. It canonical-repacks data ([`vm/embedded/implementation/plasma.go:22-46`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/plasma.go#L22-L46)). On receive it stores:

- fusion key `01 || owner20 || sendHash32` → ABI words `(amount uint256, expirationHeight uint64, beneficiary address)`;
- aggregate key `02 || beneficiary20` → ABI word `amount uint256`.

Expiration is current frontier momentum height +3,600 using `u64` addition. Aggregate amount is incremented in place ([`vm/embedded/definition/plasma.go:47-77`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/definition/plasma.go#L47-L77), [`vm/embedded/definition/plasma.go:149-170`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/definition/plasma.go#L149-L170), [`vm/embedded/implementation/plasma.go:47-74`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/plasma.go#L47-L74)).

`CancelFuse(hash id)` requires zero sent amount and canonical data. Lookup key uses caller as owner. Missing → `data non existent`; expiration greater than current height → `staking period still active`. At equality it succeeds: subtract aggregate, delete aggregate if exactly zero otherwise save, delete fusion entry, then emit a contract-send refund of the original QSR amount to owner ([`vm/embedded/implementation/plasma.go:81-143`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/plasma.go#L81-L143)).

## Available plasma across unconfirmed blocks

Account-local key `05` stores cumulative fused plasma consumed by that account chain. Reads decode any stored length as an unsigned magnitude `big.Int`; missing is zero. Writes encode the sum as a 32-byte left-zero-padded big-endian magnitude via `common.BigIntToBytes`; zero is 32 zero bytes, and the sign is discarded, so a negative sum (reachable only through the narrowing bug below) persists and re-reads as its magnitude. Addition converts the `u64` increment to `int64` before constructing the big integer ([`chain/account/plasma.go:11-36`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/plasma.go#L11-L36), [`common/bytes.go:33-39`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/bytes.go#L33-L39)).

For an account block acknowledging momentum `M`, available plasma is ([`vm/plasma.go:53-83`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/plasma.go#L53-L83)):

```text
fusionPlasma(fused QSR recorded in M)
+ chainPlasma in the account state cemented at M
- chainPlasma in the selected uncommitted account snapshot
```

All three are arbitrary-precision during this computation. Negative result returns `got negative available plasma`. Otherwise the result normally converts to `u64`. This model means fused capacity is reusable after a momentum cements the account chain: both committed and uncommitted counters advance to the same cumulative value.

> **MUST REPLICATE THE BUG — wrong-unit cap in `AvailablePlasma`.** The result is compared against `MaxFussedAmountForAccountBig` (500,000,000,000 QSR base units), not 10,500,000 plasma. If greater, it returns the integer 500,000,000,000 as plasma. Normal state cannot reach this because fusion conversion is capped, but corrupt/injected counters can.

> **MUST REPLICATE THE BUG — `AddChainPlasma` narrows through signed int64.** An increment above `MaxInt64` becomes negative before addition. Normal non-embedded validation prevents such fused values, but the primitive behavior is exact.

## Block plasma acceptance order

Raw verification first checks only the PoW nonce when difficulty is nonzero (Module 5). VM `enoughPlasma` then ([`vm/vm.go:47-73`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L47-L73)):

1. Embedded source → success immediately.
2. Compute available; any calculation error panics through `DealWithErr` and surfaces as `supervisor - VM panic`.
3. `available < FusedPlasma` → `not enough plasma on account`.
4. `powPlasma = DifficultyToPlasma(Difficulty)`.
5. Set `TotalPlasma = powPlasma + FusedPlasma` with wrapping `u64` addition.
6. Total >10,500,000 → `plasma limit for account-block reached`.
7. Compute and assign base plasma; errors panic.
8. Total < base → `not enough TotalPlasma provided for account-block (PoW + Fused)`.
9. Add only `FusedPlasma` to cumulative chain plasma. PoW plasma is not recorded there. This step executes unconditionally, including when `FusedPlasma` is zero.

> **MUST REPLICATE — every non-embedded apply re-writes key `05`.** Step 9 puts the full 32-byte left-zero-padded encoded sum even when the increment is zero and the value is unchanged. That put record appears in the account patch and is therefore committed by the account-block `ChangesHash` and, through momentum application of account patches, by `Momentum.ChangesHash` (Module 4). Skipping the zero-increment write, or storing a minimal-length value instead of the 32-byte padding, changes both hashes ([`vm/vm.go:72`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/vm.go#L72), [`chain/account/plasma.go:26-36`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/account/plasma.go#L26-L36), [`vm/supervisor.go:239-264`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L239-L264)).

`BasePlasma` and `TotalPlasma` are output/cache fields and are not hashed. Account-pool priority later trusts them.

Template generation has an additional default: only when both difficulty and fused plasma are zero, it sets fused plasma to base. Supplying either nonzero disables the default entirely ([`vm/supervisor.go:308-316`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/supervisor.go#L308-L316)).

## Difficulty/plasma conversion

`GetDifficultyForPlasma(p)` returns ([`vm/plasma.go:17-24`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/plasma.go#L17-L24)):

- `p>94,500` → `(0, forbidden parameter)`;
- `p==0` → `(0,nil)`;
- otherwise `p*1,500`.

`DifficultyToPlasma(d)` returns zero for zero, 94,500 when `d>141,750,000`, otherwise floor `d/1,500` ([`vm/plasma.go:25-37`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/plasma.go#L25-L37)). Nonmultiples of 1,500 still make PoW harder while receiving only floored plasma.

## PoW preimage and target

The PoW data hash is:

```text
dataHash = SHA3-256(block.Address20 || block.PreviousHash32)
```

It excludes every other block field, including height, acknowledgment, destination, amount, data, and difficulty ([`pow/pow.go:14-16`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L14-L16)). Trial is the first eight bytes of `SHA3-256(nonce8 || dataHash32)`, interpreted as an unsigned **little-endian** 64-bit integer ([`pow/pow.go:74-79`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L74-L79)).

For ordinary difficulty `d`, target arithmetic intends:

```text
T = 2^64 - floor(2^64 / d)
```

and encodes `T mod 2^64` as eight little-endian bytes. Acceptance compares bytes from index 7 down to 0 and returns true on complete equality: trial integer **greater than or equal to** target ([`pow/pow.go:81-108`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L81-L108)). Difficulty zero is never passed by the verifier to this function; its internal target is all zero.

> **MUST REPLICATE THE BUG — equality passes.** The predicate is `trial >= target`, not strict greater-than despite its name.

> **MUST REPLICATE THE BUG — difficulty is narrowed to signed int64 for division.** `getTargetByDifficulty` constructs the divisor with `big.NewInt(int64(difficulty))`. Values above `2^63-1` become negative. For `d=2^64-1`, divisor is `-1`, the arbitrary-precision result is `2^65`, `Uint64()` yields target zero, and every nonce passes ([`pow/pow.go:81-91`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L81-L91)). The VM separately caps credited PoW plasma at 94,500; it does not reject this difficulty.

Examples:

| Difficulty | Target integer | Target LE bytes | Acceptance probability |
|---:|---:|---|---|
| 1 | 0 | `0000000000000000` | 1 |
| 2 | `2^63` | `0000000000000080` | approximately 1/2, including equality |
| 62,250,000 | `18446743777376313485` | `8da02901bbffffff` | approximately 1/62,250,000 |
| `2^64-1` | 0 after signed-wrap bug | `0000000000000000` | 1 |

Golden fixture: data hash `5b52014cd1d1fad1e7528f1450847f56341728bc59316d35ac6582904d659ff6`, nonce `135759ef94039b2e`, difficulty 62,250,000. Full trial digest is `d17635efbbffffff3763419a50ddb320a690fff746412c7dca692f92666d6828`; trial bytes `d17635efbbffffff` are LE integer `18446743781370066641`, hence accepted against target `8da02901bbffffff` ([`vm/embedded/tests/plasma_test.go:142-159`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/tests/plasma_test.go#L142-L159)).

## Mining behavior and nondeterminism

Mining starts from eight CSPRNG bytes, constructs mutable `nonce || dataHash`, hashes, and increments the whole 40-byte buffer as one little-endian integer until accepted; it returns only the first eight bytes ([`pow/pow.go:25-45`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L25-L45), [`pow/pow.go:54-62`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L54-L62)). Starting randomness changes which valid nonce is returned, never acceptance.

> **MUST REPLICATE THE BUG — nonce wrap increments the data hash.** After `2^64` failed trials, carry propagates into byte 8 and mutates the copied data hash. If mining then succeeds, returning only the wrapped nonce may fail normal verification against the original data hash. This is practically unreachable but exact.

The exported arbitrary-precision threshold helper panics `No difficulty supplied to compute PoW` on nil and divides by zero/panics on numeric zero; it does not use the signed narrowing of the block verifier path ([`pow/pow.go:64-72`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pow/pow.go#L64-L72)).

## Open questions

> **OPEN QUESTION — historical oversized difficulty.** Mainnet replay must search for difficulty values above 141,750,000 and especially above `MaxInt64`. The behavior is fully specified, but whether the signed-target defect has appeared on-chain is not yet established.

The JSON-RPC surface does not invoke the miner. `embedded.plasma.getRequiredPoWForAccountBlock` returns `{availablePlasma, basePlasma, requiredDifficulty}` computed with the same functions specified above; mining is a wallet/client responsibility (`rpc/api/embedded/plasma.go:220-280`). The pure local miner still has no cancellation and can run indefinitely if called directly.
