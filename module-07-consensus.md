# Module 7 — Consensus: elections, production, fork choice, and finality

## Parameters and time grid

The fixed consensus parameters are block time 10 seconds, election group size 30, random-promotion count 15, and delegation weight token ZNN ([`vm/constants/consensus.go:7-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/constants/consensus.go#L7-L20)). One election tick is `10*30 = 300` seconds, anchored exactly at the genesis momentum cached timestamp. Tick `k` covers `[genesis+300k, genesis+300(k+1))`; it contains 30 consecutive 10-second producer slots ([`consensus/context.go:10-24`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/context.go#L10-L24), [`consensus/election.go:38-57`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L38-L57)).

Ticker conversion is:

- `ToTime(k) = start + interval*time.Duration(k)` and `start + interval*time.Duration(k+1)`;
- `ToTick(t) = uint64(int64((t-start).Seconds())) / uint64(interval.Seconds())`.

Fractional seconds truncate toward zero before conversion, so times in the open interval `(genesis-1s, genesis)` yield tick **0**; only `t <= genesis-1s` wraps to a huge unsigned value (probed with genesis Unix 2000000000, 300 s interval: `ToTick(G-0.5s) = 0`, `ToTick(G-1s) = 61489146912365172`, `ToTick(G-299s) = ToTick(G-300s) = 61489146912365171`). Election-by-time rejects `t.Before(genesis)` first ([`common/ticker.go:18-32`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/ticker.go#L18-L32), [`consensus/election.go:83-93`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L83-L93)). `ElectionByTick` casts tick to `int64`; ticks at least `2^63` return `election time/tick before genesis timestamp`. Ticks below `2^63` are accepted even where `ToTime` overflows: `interval * time.Duration(tick)` is a wrapping int64-nanosecond multiply, so with 300-second ticks the tick end time wraps from tick `30744573` and the start time from tick `30744574` (probed: `ToTime(30744574)` starts at Unix `-7223371874`), producing garbage proof times with no before-genesis error ([`common/ticker.go:23-27`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/ticker.go#L23-L27)). The statistics `chainTicker` instead panics with `most probably an overflow error` for any tick above `2^62-1` ([`consensus/chain_ticker.go:24-69`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/chain_ticker.go#L24-L69)).

## Election proof snapshot

For election ticks 0 and 1, proof time is genesis time +1 second. For tick `k>=2`, proof time is the exclusive end of tick `k-2`, i.e. genesis +`300*(k-1)` seconds. The proof momentum is the latest momentum whose timestamp is strictly before that time. Missing proof returns `no block before time <Go time string>` ([`consensus/election.go:19-27`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L19-L27), [`consensus/election.go:90-109`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L90-L109), [`consensus/election.go:128-145`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L128-L145)). This is a two-tick lookback in naming, with the proof boundary one full tick before the elected tick starts.

At the proof snapshot:

1. Load active pillar registrations.
2. Load delegation records.
3. For each backer, read its mirrored ZNN balance; this entire balance is assigned to the pillar named by that backer’s delegation.
4. Create every active pillar with zero weight, attach matching backers, sum balances, and sort descending weight; equal weight sorts ascending pillar name ([`chain/momentum/embedded.go:13-27`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/embedded.go#L13-L27), [`chain/momentum/embedded.go:29-104`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/embedded.go#L29-L104), [`common/types/pillar_delegation.go:45-69`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/pillar_delegation.go#L45-L69)).

Pillars with no delegation remain eligible at weight zero. Delegations naming an inactive/missing pillar are ignored after their balance is read. The result is cached by proof momentum hash, not tick ([`consensus/election.go:147-182`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L147-L182)).

## Exact producer-selection algorithm

The deterministic PRNG is Go `math/rand` with `rand.NewSource(int64(proofHeight))`; the proof hash is not in the seed ([`consensus/election_algorithm.go:36-49`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L36-L49)). The implementation must reproduce this generator exactly; the complete algorithm is normative below so no Go source is required.

### Normative PRNG algorithm (Go 1 seeded `math/rand`)

Elections consume the seeded source only through `rand.New(rand.NewSource(seed)).Perm(n)`, one **fresh** source per call ([`consensus/election_algorithm.go:52-62`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L52-L62), [`consensus/election_algorithm.go:84-118`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L84-L118)). No other draws are taken. The generator, cited from the Go standard library at the module's declared toolchain `go 1.20`, is:

1. **State** — an additive lagged-Fibonacci generator over `vec [607]int64` with taps `rngLen = 607`, `rngTap = 273`, plus two cursors `tap`, `feed` ([`go1.20 math/rand/rng.go:14-20`](https://github.com/golang/go/blob/go1.20/src/math/rand/rng.go#L14-L20)).
2. **Seeding** (`rngSource.Seed`, [`go1.20 math/rand/rng.go:203-230`](https://github.com/golang/go/blob/go1.20/src/math/rand/rng.go#L203-L230)) — `tap = 0`, `feed = 607-273 = 334`; reduce `seed mod 2147483647` (add `2147483647` if negative; substitute `89482311` if zero); iterate the Lehmer LCG `seedrand(x) = 48271*(x mod 44488) - 3399*(x div 44488)`, adding `2147483647` when negative ([`go1.20 math/rand/rng.go:187-201`](https://github.com/golang/go/blob/go1.20/src/math/rand/rng.go#L187-L201)), for 20 warm-up steps, then for each `i` in `0..606` take three further draws `x1,x2,x3` and set `vec[i] = (int64(x1)<<40 ^ int64(x2)<<20 ^ int64(x3)) ^ rngCooked[i]`. The complete language-neutral table is bundled as [`fixtures/go1-rng-cooked-decimal.txt`](./fixtures/go1-rng-cooked-decimal.txt): exactly 607 LF-terminated signed-decimal `int64` values in index order, SHA-256 `f80ec7acd5eebd12590fc014d67af0b02dc5c18c07bc238bfbd735432055b0fa`. This file, not an external Go source tree, is normative.
3. **Output** (`Uint64`/`Int63`, [`go1.20 math/rand/rng.go:233-252`](https://github.com/golang/go/blob/go1.20/src/math/rand/rng.go#L233-L252)) — decrement `tap` and `feed` (wrapping mod 607), then `x = vec[feed] + vec[tap]` with wrapping two's-complement int64 addition, store `vec[feed] = x`, return `uint64(x)`; `Int63() = int64(Uint64() & (2^63 - 1))`.
4. **Bounded draws** — `Int31() = int32(Int63() >> 32)` ([`go1.20 math/rand/rand.go:109`](https://github.com/golang/go/blob/go1.20/src/math/rand/rand.go#L109)); `Intn(n)` for `n <= 2^31-1` delegates to `Int31n` ([`go1.20 math/rand/rand.go:177-185`](https://github.com/golang/go/blob/go1.20/src/math/rand/rand.go#L177-L185)); `Int31n(n)` returns `Int31() & (n-1)` when `n` is a power of two, else rejection-samples `v = Int31()` while `v > 2^31-1 - (2^31 mod n)` and returns `v % n` ([`go1.20 math/rand/rand.go:136-149`](https://github.com/golang/go/blob/go1.20/src/math/rand/rand.go#L136-L149)).
5. **Permutation** (`Perm(n)`, [`go1.20 math/rand/rand.go:228-241`](https://github.com/golang/go/blob/go1.20/src/math/rand/rand.go#L228-L241)) — `m := make([]int, n); for i := 0; i < n; i++ { j := Intn(i+1); m[i] = m[j]; m[j] = i }`. The loop **starts at `i = 0`** and therefore burns one `Intn(1)` draw; the stdlib comment freezes this for Go 1 compatibility.

Seeded-source output is stable across Go releases (Go 1 compatibility; the `Perm` comment explicitly preserves generator state behavior). Verified: go1.25.4 byte-identically matches the go1.20 sources for all functions above and the `rngCooked` table, and reproduces every golden vector in this module.

Normative raw vectors (first draws after `Seed`):

```text
Int63 seed=123, first 3: 5361704182646325489, 241876450138978746, 2305561650894865143
Perm(30) seed=123: [0 16 11 20 4 18 22 10 14 2 25 17 8 24 7 5 29 23 19 15 21 13 28 26 3 12 6 9 1 27]
Perm(30) seed=124: [3 12 16 18 24 13 15 11 8 6 17 7 22 2 1 10 14 23 4 9 29 21 28 5 27 20 25 0 19 26]
Perm(30) seed=7:   [10 29 16 3 1 6 9 8 18 22 24 0 17 5 11 12 26 25 15 28 7 13 20 23 19 4 21 14 2 27]
Perm(29) seed=123: [0 16 11 20 4 18 22 10 14 2 25 17 8 24 7 5 27 23 19 15 21 13 28 26 3 12 6 9 1]
Perm(20) seed=124: [3 12 16 18 0 13 15 11 8 6 17 7 19 2 1 10 14 5 4 9]
Perm(15) seed=124: [3 12 14 4 0 13 10 11 8 6 5 7 9 2 1]
Perm(5)  seed=124: [3 2 1 4 0]
Perm(2)  seed=7:   [1 0]
Perm(1)  seed=7:   [0]
```

The two branches below split at an exact boundary: `filterByWeight` keeps **all** delegations in group A (B empty, no pre-sort) when the count is `<= 30`, but `filterRandom` takes the refill path only when `len(A) != 30` ([`consensus/election_algorithm.go:64-75`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L64-L75), [`consensus/election_algorithm.go:84-96`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L84-L96)). **Exactly 30 active pillars therefore follows the top-15 + promotion path** (with an initially empty group B), not the refill path and not a plain shuffle.

### Fewer than 30 active pillars

The input slice is group A. It is sorted by descending weight/name. Repeatedly create a **fresh** PRNG at the same seed, take the same `Perm(len(A))`, and append that identical permutation until at least 30 entries; truncate to 30. The resulting 30-entry list is then shuffled by another fresh PRNG at the same seed using `Perm(30)` ([`consensus/election_algorithm.go:64-95`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L64-L95), [`consensus/election_algorithm.go:52-62`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L52-L62)). Pillars repeat and can receive multiple slots.

Golden refill vector: 29 pillars `p00..p28`, weights `1000..972`, proof height 123 (note `p00` receives two slots):

```text
p00,p27,p17,p21,p04,p19,p28,p25,p07,p11,p12,p23,p14,p03,p10,
p18,p00,p26,p15,p05,p13,p24,p01,p06,p20,p08,p22,p02,p16,p09
```

> **MUST REPLICATE THE BUG — refill repeats the same permutation.** The PRNG is recreated inside the loop, so each cycle is identical rather than a continuing random stream.

> **MUST REPLICATE THE BUG — zero pillars loops forever.** With empty group A, the refill loop can never grow. Valid genesis/mainnet state has pillars, but there is no guard.

### 30 or more active pillars

1. Sort all descending by weight/name.
2. A = first 30; B = remainder (empty when exactly 30 active pillars). Sort A and B again with the same comparator.
3. `topIndex = Perm(30)` from seed `proofHeight`.
4. Select the first 15 indexed A entries directly.
5. Append the remaining 15 indexed A entries to B.
6. From a fresh PRNG seeded `proofHeight+1`, take the first 15 indices of `Perm(len(B))`; append those promotions.
7. Shuffle the resulting 30 using a fresh PRNG at seed `proofHeight` and `Perm(30)` ([`consensus/election_algorithm.go:64-75`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L64-L75), [`consensus/election_algorithm.go:77-119`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm.go#L77-L119)). There are no duplicates in this branch if pillar names/registrations are unique.

When exactly 30 pillars are active, B starts empty, so steps 4-5 place the 15 top-indexed A entries directly and move the other 15 into B, step 6 promotes all of them back (via `Perm(15)` at seed `proofHeight+1`), and step 7 shuffles: every pillar appears exactly once but in this top/promotion/shuffle order, not a plain shuffle of A. Golden vector: 30 pillars `p00..p29`, weights `1000..971`, proof height 123 →

```text
p00,p09,p17,p01,p04,p15,p06,p25,p07,p11,p21,p27,p14,p13,p10,
p18,p29,p26,p05,p19,p12,p24,p23,p28,p20,p08,p22,p02,p16,p03
```

and proof height 124 (same set) →

```text
p18,p22,p29,p09,p19,p02,p28,p07,p08,p15,p04,p11,p21,p16,p12,
p17,p01,p23,p24,p06,p27,p05,p20,p13,p10,p00,p26,p03,p25,p14
```

> **MUST REPLICATE THE BUG — proof hash is ignored.** Forks at the same proof height with the same delegation snapshot produce the same permutation even if proof hashes differ. Hash is used only as the cache key.

Golden selection: 35 pillars `p00..p34`, weights `1000..966`, proof height 123 produces this final slot order:

```text
p00,p28,p17,p26,p04,p01,p13,p25,p07,p11,p09,p06,p14,p29,p10,
p18,p31,p19,p30,p33,p12,p24,p32,p23,p20,p08,p22,p02,p16,p27
```

With one pillar `p00`, proof height 7 returns it in all 30 slots.

## Producer validation

The elected list is expanded into exact slot start/end times. Each producer address is mapped back to a pillar name; missing mapping returns `pillar name-lookup failed. reason: can't find name for producing-address <address>` ([`consensus/election.go:111-126`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L111-L126)).

> **MUST REPLICATE THE BUG — malformed cached elections succeed with no producers.** Producer expansion returns nil unless the cached producer-address count is exactly 30. `ElectionByTick` does not reject this nil list and returns a successful election result with an empty `Producers` array; producer lookup then returns `couldn't find producer for timestamp` for every timestamp in that tick. Cleanly generated election data always has 30 entries, so this is a corrupted or legacy-cache path ([`consensus/election.go:42-44`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L42-L44), [`consensus/election.go:96-126`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L96-L126), [`consensus/consensus.go:73-84`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/consensus.go#L73-L84)).

`GetMomentumProducer(timestamp)` returns a producer only if `timestamp == slot.StartTime` using Go `time.Time` `==` equality; being inside the 10-second interval is insufficient. Go `==` on `time.Time` compares wall clock, monotonic reading, and location pointer, so two identical instants in different locations are unequal — but every consensus time here is built from `time.Unix(seconds, 0)` (location Local, no monotonic reading) or `Add` of such values, so `==` degenerates to equality of whole Unix seconds. The equivalent normative rule is: the momentum's Unix-second timestamp equals the slot-start Unix second. Otherwise it returns `couldn't find producer for timestamp`. Momentum transaction validation derives the address from its public key and requires equality with that exact producer, returning `momentum producer is invalid` on mismatch ([`consensus/consensus.go:73-94`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/consensus.go#L73-L94), [`verifier/momentum.go:266-275`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/verifier/momentum.go#L266-L275)). Since wire timestamps have whole seconds, valid momentums lie exactly on the genesis-anchored 10-second grid.

> **MUST REPLICATE THE BUG — no within-slot tolerance.** A correctly signed momentum one second after its elected start is invalid even though it precedes slot end.

## Local momentum production

On an elected event, a synced node with a configured coinbase equal to the event producer may work. Prechecks are sync complete, coinbase present, address match, now not before start, and now not after end ([`pillar/manager.go:71-93`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pillar/manager.go#L71-L93)). It locks chain insertion, selects up to 100 account blocks by Module 3 rules, and creates:

- version 1, configured chain ID;
- previous = current frontier hash, height = frontier+1;
- timestamp exactly event start Unix seconds;
- canonically sorted momentum content;
- empty data and supervisor-generated changes hash/hash/signature ([`pillar/worker_momentum.go:8-32`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pillar/worker_momentum.go#L8-L32)).

If work finishes strictly after start+3 seconds, it does not broadcast the momentum. Equality broadcasts. The worker then generates embedded auto-receives in fixed `types.EmbeddedContracts` order until a full pass creates none, and then attempts embedded update methods. The supervising task is force-stopped after event end minus 250 ms ([`pillar/worker.go:93-164`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pillar/worker.go#L93-L164), [`pillar/manager.go:94-119`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/pillar/manager.go#L94-L119)). These wall-clock limits affect liveness/which valid block is broadcast, not validity.

## Fork choice

There is no weight/work/finality-score fork choice. Incoming momentums already matching local height/hash are skipped. If the first new momentum does not extend the frontier ([`protocol/chain_bridge.go:113-154`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L113-L154)):

1. The target `store.GetMomentumByHeight(head.Height-1)` is fetched, then its predecessor must exactly equal that local momentum at `head.Height-1`.
2. Local frontier height minus fork target height must be at most 30.
3. Incoming tail height must be strictly greater than local frontier height.
4. Roll back to target, then validate/apply every incoming account block and momentum in order.

Equal-height forks never replace. Any one-block-longer valid fork within the rollback window replaces regardless of hash ordering, producer weight, number of filled slots, or arrival history ([`protocol/chain_bridge.go:153-209`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L153-L209)). If later validation fails after rollback, the function returns without automatically restoring the old branch.

> **MUST REPLICATE THE BUG — rollback precedes full fork validation.** A longer side-chain that links and is within 30 triggers rollback before its blocks are validated. Failure can leave the node at the target or a partially inserted new branch.

> **MUST REPLICATE THE BUG — nil-pointer panic when `head.Height-1` is absent locally.** Step 1 dereferences `target.Identifier()` without a nil check ([`protocol/chain_bridge.go:154-163`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L154-L163)). If the first new momentum's `Height-1` does not exist in the local store (for example a batch whose head is at `frontier+2`), `GetMomentumByHeight` returns `(nil, nil)` ([`chain/momentum/momentum.go:22-47`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum/momentum.go#L22-L47)) and the insert aborts with a nil-pointer panic instead of returning the `can't link momentums to insert` error, before any rollback. Reachability through the live downloader/fetcher paths is an OPEN QUESTION (see below).

## Finality semantics

No quorum certificate or irreversible consensus finality exists. “Cemented” means included in the current momentum ledger. Account blocks may be removed when their containing momentum is rolled back. The protocol importer refuses a fork point more than 30 momentums behind its current frontier, giving an **import-policy finality horizon** after 30 descendants, not cryptographic finality. A local database/API rollback method can still target an explicitly requested identifier subject to its caller’s controls ([`protocol/chain_bridge.go:165-178`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/protocol/chain_bridge.go#L165-L178), [`chain/momentum_pool.go:78-120`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/chain/momentum_pool.go#L78-L120)).

## Consensus points and statistics

Points do not participate in producer validity or fork choice; they drive reward/statistics APIs. Period points use 300-second election ticks; epoch points use 24-hour ticks anchored at genesis. A period contains momentums with timestamps in its interval, counts expected slots from the election and factual blocks by the derived producer name, and attaches proof-snapshot delegation weights ([`consensus/points.go:217-335`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/points.go#L217-L335)).

The RPC-facing `GetPillarWeights` source reads the frontier momentum from the reader's momentum store, converts that timestamp to a period tick, subtracts one when the tick is nonzero, and returns the `name -> Weight` map from that period point. Tick zero remains zero. This deliberately exposes the previous period's point for frontier ticks above zero; it is used by the JSON-RPC pillar cache, not producer validation, rewards, fork choice, or finality ([`consensus/api.go:18-36`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/api.go#L18-L36), [`rpc/api/embedded/consensus_cache.go:76-90`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/rpc/api/embedded/consensus_cache.go#L76-L90)).

Point retrieval, storage, and cache validity follow fixed rules for both period and compound (epoch) points ([`consensus/points.go:140-179`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/points.go#L140-L179), [`consensus/points.go:234-273`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/points.go#L234-L273)):

1. `GetPoint(tick)` returns `nil, nil` when the tick has not started, defined as the frontier momentum timestamp being before the tick start time (`HasStarted` is start-inclusive: `frontier.Timestamp >= sTime`).
2. A stored point is trusted only when its `EndHash` equals the hash of the current frontier chain's last momentum strictly before the tick end (`GetEndBlock`). On mismatch the DB entry and cache slot are deleted and the point is recomputed. This is the rollback-consistency mechanism: after any rollback that changes a completed period/epoch's content, the next read discards and rebuilds the stored point.
3. A point is persisted to the DB only when `IsFinished(tick)`, which is end-inclusive: `frontier.Timestamp >= eTime` (`After || Equal`).
4. All tick classification (`HasStarted`, `IsFinished`, `GetEndBlock`, `GetContent`) reads the **frontier** momentum store, even when the surrounding stats are obtained through `FixedPillarReader` — the fixed identifier only pins the `momentumStore` used by `GetPillarWeights`' frontier lookup, while `points` and the election reader are the shared live objects ([`consensus/consensus.go:44-50`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/consensus.go#L44-L50), [`consensus/chain_ticker.go:24-64`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/chain_ticker.go#L24-L64)). Determinism holds because a finished period/epoch below any fork point is fixed, and the `EndHash` check in rule 2 forces recomputation after a rollback.

An epoch combines lower points from right to left using hash adjacency, sums expected/factual/weight, then divides each pillar weight by the number of present lower points using truncating `big.Int.Quo` and recomputes total. Despite the comment, divisor is `numPresent`, not the fixed lower multiplier ([`consensus/points.go:181-214`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/points.go#L181-L214)).

> **MUST REPLICATE THE BUG — empty compound range can loop/underflow.** Nil lower points execute `continue` before the `i==start` break. If all are nil, unsigned `i` underflows and the loop does not terminate normally.

`ProducerDetail.ExpectedNum/FactualNum` are `u32` and merge with wrapping addition; weights are unsigned big-int magnitudes in protobuf. Point `Pillars` is a map serialized by unsorted Go iteration, so point cache bytes are nondeterministic while decoded logical values are stable ([`consensus/storage/point.go:13-43`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/point.go#L13-L43), [`consensus/storage/point.go:49-69`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/point.go#L49-L69)).

## Per-epoch delegation details (reward boundary with Module 8)

Separately from points, embedded pillar-reward distribution (Module 8) consumes per-epoch delegation details, so their computation is consensus-critical — it mints ledger state via reward deposits ([`vm/embedded/implementation/pillars.go:430-472`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/vm/embedded/implementation/pillars.go#L430-L472)).

`DelegationsByTick(tick)` recomputes `ComputePillarDelegations()` at the same proof snapshot as elections — `genProofTime(tick)` including the `tick < 2` special case of genesis +1 second — and returns full `PillarDelegationDetail` records with per-backer balance maps. It has **no** `int64(tick) < 0` guard and does not use the election cache ([`consensus/election.go:128-138`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election.go#L128-L138)).

`GetPillarDelegationsByEpoch(epoch)` uses the period-to-epoch multiplier `86400/300 = 288`. For `i` in `0..287` it fetches `DelegationsByTick(i + epoch*288)` and merges by pillar name: `Merge` adds `Weight` and adds each backer's amount, creating missing backer entries ([`common/types/pillar_delegation.go:24-34`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/pillar_delegation.go#L24-L34)). Then each merged detail is `Reduce`d by the **fixed** multiplier 288 (not the number of present ticks): the pillar `Weight` and **every** backer amount are divided by 288 with truncating `big.Int.Quo` ([`common/types/pillar_delegation.go:36-43`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/types/pillar_delegation.go#L36-L43), [`consensus/api.go:66-93`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/api.go#L66-L93)). The name-keyed and backer-keyed map iterations are commutative big-int sums, so the result is deterministic. Reward distribution then splits each pillar's payout across backers pro-rata over these truncated amounts (`toBacker = toGive * backerAmount / sumBackerAmounts`, truncating `Quo`).

Consensus-cache keys are `00||tick_u64BE` period point, `01||tick_u64BE` epoch point, and `0a||proofHash32` election data ([`consensus/storage/db.go:14-20`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/db.go#L14-L20), [`consensus/storage/db.go:141-152`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/storage/db.go#L141-L152)). These caches are not part of the ledger `ChangesHash`.

## Nondeterminism requirements

- Election randomness is deterministic but tied to the pinned Go `math/rand` algorithm and proof height.
- Wall clock drives local event scheduling and the raw momentum future check; validity producer selection uses only the momentum timestamp and historical state.
- Delegation and producer ordering is explicitly sorted before election. Backer map iteration affects only commutative big-int sums.
- Point cache serialization has unsorted map nondeterminism and must not be treated as consensus commitment.
- The election algorithm and producer selection use no floating point; `ToTick` on the validation path does use float64 (`Duration.Seconds()`), but the result equals integer floor semantics with truncation toward zero for all times within `2^62` ns of genesis, and wire timestamps are whole seconds, so pure-integer `floor((t-genesis_seconds)/300)` is a byte-exact substitute in that domain ([`common/ticker.go:28-32`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/common/ticker.go#L28-L32)). Tests use floating point only for statistical assertions ([`consensus/election_algorithm_test.go:36-48`](https://github.com/zenon-network/go-zenon/blob/667a69d9e9a418edf7580b08492ba5dcb9efd63a/consensus/election_algorithm_test.go#L36-L48)).

## Open questions

> **RESOLVED — Go PRNG version pin and constants.** `go.mod` declares `go 1.20`. Explicitly seeded `math/rand` behavior is frozen by the Go 1 compatibility guarantee; go1.25.4 reproduces the Go 1.20 functions and every golden vector. The generator is specified above and the complete 607-entry `rngCooked` table is bundled locally with a checksum, so no Go source or external corpus is required. Global-seed changes in Go 1.20 and `math/rand/v2` do not affect explicitly seeded sources.

> **OPEN QUESTION — failed-fork recovery in live sync.** The importer does not restore the old branch in its call frame. Higher protocol layers may redownload/recover. This does not change clean successful fork choice but needs an integration fault test.

> **OPEN QUESTION — reachability of the fork-choice nil-pointer panic.** The panic in fork choice (dereferencing a nil `head.Height-1` target) is proven at the `InsertChain` boundary, but whether the live downloader/fetcher ever feed it a batch whose head is above `frontier+1` (the fetcher drops blocks with unknown parents; the downloader batches from a negotiated ancestor) is unverified. Experiment: instrument a two-node harness, have the serving peer return a batch starting at `frontier+2`, and observe process panic versus peer-drop. Does not affect clean-path consensus.
