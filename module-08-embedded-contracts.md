# Module 8 — Embedded contracts

## Contract and version boundary

This document specifies the embedded-contract behavior at go-zenon commit `667a69d9e9a418edf7580b08492ba5dcb9efd63a` (release v0.0.8). Method arguments and stored variables use the ABI encoding specified in module 2. In every method below, “canonicalize” means decode with that permissive ABI decoder and replace `Data` with a fresh ABI packing of the decoded values. Wrong selector, insufficient head/tail bytes, invalid reflected type, or another actual decoder failure is wrapped as `invalid unpack method data` before later predicates; noncanonical padding, overlapping/unsorted tails, and trailing bytes can be accepted and then normalized exactly as module 2 specifies. Exceptions: Spork methods and Liquidity `Fund`/`BurnZnn` check the sender before decoding, and Spork `CreateSpork` additionally wraps decoder failure as `forbidden parameter` after its sender and amount checks (`vm/embedded/implementation/spork.go:45-62`; `vm/embedded/implementation/liquidity.go:121-131,192-202`). The VM rolls back all contract storage, balances, and descendants when `ReceiveBlock` returns an error (`vm/embedded/embedded.go:13-26`; representative wrapper `vm/embedded/implementation/token.go:81-88`).

The exact addresses are:

| contract | address |
|---|---|
| Pillar | `z1qxemdeddedxpyllarxxxxxxxxxxxxxxxsy3fmg` |
| Sentinel | `z1qxemdeddedxsentynelxxxxxxxxxxxxxwy0r2r` |
| Stake | `z1qxemdeddedxstakexxxxxxxxxxxxxxxxjv8v62` |
| Token | `z1qxemdeddedxt0kenxxxxxxxxxxxxxxxxh9amk0` |
| Accelerator | `z1qxemdeddedxaccelerat0rxxxxxxxxxxp4tk22` |
| Swap | `z1qxemdeddedxswapxxxxxxxxxxxxxxxxxxl4yww` |
| HTLC | `z1qxemdeddedxhtlcxxxxxxxxxxxxxxxxxygecvw` |
| Bridge | `z1qxemdeddedxdrydgexxxxxxxxxxxxxxxmqgr0d` |
| Liquidity | `z1qxemdeddedxlyquydytyxxxxxxxxxxxxflaaae` |

Their decoded 20-byte address is authoritative; these spellings and the complete embedded-address list appear at `common/types/address.go:23-36`. Plasma is specified in module 6. The Spork contract, at `z1qxemdeddedxsp0rkxxxxxxxxxxxxxxxx956u48`, is a fully dispatched embedded contract in every dispatch era and is specified in the Spork section below. Its authorized senders are the genesis-configured spork governor `types.SporkAddress` (a per-network configuration value, nil unless configured — not a chain-universal constant) and the fixed community authority `z1qqvwzz2xq7q5gwk6uhcddgrpxlfcyzc8rsu82s` (`common/types/address.go:26,38-43`).

### Dispatch and activation

Method resolution first requires byte 0 of the destination address to equal `1`; otherwise return `not a contract address`. It then chooses exactly one cumulative dispatch table: HTLC spork, else bridge/liquidity spork, else accelerator spork, else origin. An absent address returns `contract doesn't exist`; an ABI selector which is absent, undecodable, or names an ABI function not installed in the dispatch map returns `method not found in the abi` (`vm/embedded/embedded.go:209-243`). The tables are cumulative: accelerator adds Accelerator plus reward methods; bridge/liquidity adds both; HTLC adds HTLC (`vm/embedded/embedded.go:41-121`).

A dispatch spork is enforced iff some stored Spork-contract record satisfies `activated == true` **and** `enforcementHeight <= frontierHeight` (inclusive at the enforcement height) **and** its id equals the hard-coded implemented spork ID; a frontier height of exactly 1 is always unenforced (`chain/momentum/embedded.go:134-155`; `vm/vm_context/spork.go:8-24`). The enforcement height is fixed at activation to the activation frontier height plus `SporkMinHeightDelay = 6` (`vm/embedded/implementation/spork.go:159-163`; `vm/constants/embedded.go:80`). The implemented spork IDs are consensus constants (`common/types/spork.go:3-13`):

| spork | id |
|---|---|
| accelerator | `6d2b1e6cb4025f2f45533f0fe22e9b7ce2014d91cc960471045fa64eee5a6ba3` |
| HTLC | `ceb7e3808ef17ea910adda2f3ab547be4cdfb54de8400ce3683258d06be1354b` |
| bridge/liquidity | `ddd43466769461c5b5d109c639da0f50a7eeb96ad6e7274b1928a35c431d7b1b` |

Receive generation re-resolves the method against the dispatch table at the receive-time frontier; a selector not dispatched in that era returns `method not found in the abi`, rolling back state and refunding any attached amount (`vm/vm.go:167-173,195-225`).

> **MUST REPLICATE THE BUG — ABI declaration is not dispatch.** Bridge declares `SetRedeemDelay(uint64)` but never installs it. Calls always return `method not found in the abi` (`vm/embedded/definition/bridge.go:101-103`; `vm/embedded/embedded.go:58-80`).

### Common records and operations

All integer values in ABI values occupy 32-byte big-endian words, including signed two's-complement values and booleans, as specified in module 2. Common storage is namespaced only by the owning embedded account:

| key bytes | ABI variable/value fields, in order |
|---|---|
| `80 || address20` | `rewardDeposit(uint256 znn,uint256 qsr)` |
| `81` | `lastUpdate(uint64 height)` |
| `82 || address20` | `qsrDeposit(uint256 qsr)` |
| `83` | `lastEpochUpdate(int64 lastEpoch)` |
| `84 || address20 || epoch_u64LE` | `rewardDepositHistory(uint256 znn,uint256 qsr)` |
| `85 || id32 || SHA3-256(UTF8(name))[0..20)` | `pillarVote(hash id,string name,uint8 vote)` |
| `86 || id32` | `votableHash(bool exists)` |
| `87 || SHA3-256(methodName)` | `timeChallengeInfo(string methodName,hash paramsHash,uint64 challengeStartHeight)` |
| `88` | `securityInfo(address[] guardians,address[] guardiansVotes,uint64 administratorDelay,uint64 softDelay)` |

Prefixes are `128..136` (`vm/embedded/definition/common.go:104-113`); field declarations are at `vm/embedded/definition/common.go:25-75`. The history key places the 20-byte address first, then the little-endian epoch (`vm/embedded/definition/common.go:393-400`; 29 bytes total). The vote key uses only the FIRST 20 BYTES of the SHA3-256 of the UTF-8 name (`nameHash := crypto.Hash(name)[:20]`, key length 53) (`vm/embedded/definition/common.go:462-465`). The remaining key constructors are at `vm/embedded/definition/common.go:174-176,292-294,526-528,629-646,663-678`. A missing `88` record parses as empty guardian and vote arrays with `administratorDelay = 17280` and `softDelay = 8640` (`vm/embedded/definition/common.go:679-694`).

`DepositQsr`: decode empty; require QSR and amount > 0 or `invalid token or amount`; canonicalize; add amount to key `82||sender` (`vm/embedded/implementation/common.go:196-227`). `WithdrawQsr`: decode empty; require amount zero; canonicalize; require stored QSR nonzero or `nothing to withdraw`; delete key, emit one contract-send to its owner with that amount/QSR and empty data (`vm/embedded/implementation/common.go:230-275`). `CollectReward`: decode empty, amount zero; require at least one reward nonzero or `nothing to withdraw`; emit ZNN mint first and QSR mint second, omitting zero legs, then delete reward key (`vm/embedded/implementation/common.go:107-171`). `Donate`: decode empty, require nonzero amount, canonicalize, and retain the transferred token without storage changes (`vm/embedded/implementation/common.go:277-303`).

An Update is allowed iff `lastHeight + 300 <= frontierHeight`; otherwise `last update was too recent`; success writes frontier height before contract work. Epoch `e=lastEpoch+1` is due iff frontier Unix time is at least `epochEnd(e)+3600`; success increments/saves before reward computation (`vm/constants/embedded.go:18-24`; `vm/embedded/implementation/common.go:19-81`). One Update receive then loops over EVERY due epoch for Pillar, Sentinel, and Stake, with no epoch cap (`vm/embedded/implementation/pillars.go:559-576`; `vm/embedded/implementation/sentinel.go:255-273`; `vm/embedded/implementation/stake.go:236-254`); Liquidity's per-era behavior is in its section. A missing `83` record parses as `lastEpoch = -1` (`vm/embedded/definition/common.go:359-373`).

> **MUST REPLICATE THE BUG — strict time-challenge boundary.** Equal parameters execute only when `challengeStartHeight + delay < frontierHeight`; equality returns `time challenge not due`. Different parameters overwrite and save the challenge, return success with a nonzero hash, and the caller returns without applying the requested setting. Completion clears only the hash, not the start height (`vm/embedded/implementation/common.go:439-473`).

Votes are `Yes=0, No=1, Abstain=2`; values >=3 return `forbidden parameter`. ValidateSendBlock order for both vote methods is decode, then the vote-value check (`forbidden parameter`), then the zero-amount check (`invalid token or amount`) (`vm/embedded/implementation/common.go:316-334,382-400`). A vote requires an existing votable hash, then either an active pillar with matching name/stake address or matching producer address. Failure is respectively `data non existent` then `forbidden parameter`; save key is deterministic (`vm/embedded/definition/common.go:19-23`; `vm/embedded/implementation/common.go:306-437`).

### Network reward schedule

Every embedded reward total derives from two per-epoch base tables indexed by `tick = epoch / 30` (integer division; `RewardTickDurationInEpochs = 30`); a tick beyond the last table entry is clamped to the final entry (`vm/constants/embedded.go:107-135,152-168`). All values are base units per epoch and all arithmetic below is Go `int64` with truncation after every division; `MomentumsPerEpoch = 8640` (360 momentums/hour × 24, `vm/constants/embedded.go:18-19`).

| epochs | ZNN base/epoch | | epochs | QSR base/epoch |
|---|---|---|---|---|
| 0..29 | 1,440,000,000,000 | | 0..119 | 2,000,000,000,000 |
| 30..59 | 864,000,000,000 | | 120..209 | 1,500,000,000,000 |
| 60..89 | 720,000,000,000 | | >=210 | 500,000,000,000 |
| 90..119 | 1,008,000,000,000 | | | |
| 120..149 | 720,000,000,000 | | | |
| 150..179 | 576,000,000,000 | | | |
| 180..209 | 1,008,000,000,000 | | | |
| 210..239 | 576,000,000,000 | | | |
| 240..269 | 432,000,000,000 | | | |
| 270..299 | 1,008,000,000,000 | | | |
| >=300 | 432,000,000,000 | | | |

Derived totals (`vm/constants/embedded.go:137-149,170-195`), each computed as `value*pct` then `/100` (then `/8640` for per-momentum values), truncating at each step before conversion to `big.Int`:

- Pillar delegation per momentum: `Znn(e)*24/100/8640`; producing per momentum: `Znn(e)*50/100/8640`. Epoch 0: delegation `40,000,000`, producing exactly `83,333,333` (truncated).
- Sentinel per epoch: ZNN `Znn(e)*13/100`, QSR `Qsr(e)*25/100` (epoch 0: `187,200,000,000` / `500,000,000,000`).
- Liquidity per epoch: ZNN `Znn(e)*13/100`, QSR `Qsr(e)*25/100`.
- Staking QSR per epoch: `Qsr(e)*50/100` (epoch 0: `1,000,000,000,000`; epoch 120: `750,000,000,000`).

## Spork

The Spork contract is present in the origin dispatch table, hence in every era (`vm/embedded/embedded.go:186-192`). Both methods use simple plasma. Its two authorized senders are checked BEFORE decoding: the genesis-configured `types.SporkAddress` and the fixed `types.CommunitySporkAddress` (`common/types/address.go:38-43`). Constants: name length 5..40 bytes, description <=400 bytes, `SporkMinHeightDelay = 6` (`vm/constants/embedded.go:78-83`).

Storage: key `01||id32` stores `sporkInfo(hash id,string name,string description,bool activated,uint64 enforcementHeight)` in ABI declaration order (`vm/embedded/definition/spork.go:13-70`).

- `CreateSpork(string name,string description)`: sender must be an authorized spork address or `address cannot call this method`; amount zero or `invalid token or amount`; ABI decode failure returns **`forbidden parameter`** (not `invalid unpack method data`); canonicalize; then name length 5..40 and description <=400 or `forbidden parameter` (`vm/embedded/implementation/spork.go:45-71`). At receive, a community-address sender additionally requires `10109240 <= frontierHeight < 13243712` (start inclusive, end exclusive) or `address cannot call this method` (`vm/embedded/implementation/spork.go:30-40,78-83`; `vm/embedded/definition/spork.go:37-38`); then save `sporkInfo{Id=send hash, name, description, activated=false, enforcementHeight=0}` (`vm/embedded/implementation/spork.go:85-104`).
- `ActivateSpork(hash id)`: sender check as above; ABI decode failure returns `invalid unpack method data`; amount zero or `invalid token or amount`; canonicalize (`vm/embedded/implementation/spork.go:113-130`). At receive, the same community window applies; a missing record returns `data non existent`; an already-activated record returns `spork is already activated`; otherwise set `activated=true`, `enforcementHeight = frontierHeight + 6`, save (`vm/embedded/implementation/spork.go:131-166`).

## Pillar

Constants: stake `1,500,000,000,000` ZNN base units; QSR base `15,000,000,000,000`, plus `1,000,000,000,000` for every active normal pillar; name maximum 40 bytes; lock/revoke cycle 83/7 days (`vm/constants/embedded.go:39-47`; `vm/embedded/implementation/pillars.go:111-123`). Names match `^([a-zA-Z0-9]+[-._]?)*[a-zA-Z0-9]$`. Percentages are uint8 and must be <=100; the `<0` source checks are unreachable (`vm/embedded/implementation/pillars.go:24-60`). Types are Any=0, Legacy=1, Normal=2 (`vm/embedded/definition/pillars.go:101-110`).

Storage values are ABI packed in the shown order:

| key | value |
|---|---|
| `01||SHA3-256(UTF8(name))` | `pillarInfo(string name,address producer,address reward,address stake,uint256 amount,int64 registration,int64 revoke,uint8 blockPct,uint8 delegatePct,uint8 type)` |
| `02||producer20` | `producingPillarName(string name)` |
| `03||legacyKeyIdHash32` | `LegacyPillarEntry(uint8 pillarCount)` |
| `04||backer20` | `delegationInfo(string name)` |
| `05||epoch_u64LE||UTF8(name)` | `pillarEpochHistory(uint8 blockPct,uint8 delegatePct,int32 produced,int32 expected,uint256 weight)` |

See `vm/embedded/definition/pillars.go:19-109,125-163,208-286,349-472`.

Methods and ordered checks/transitions:

- `Register(name,producer,reward,blockPct,delegatePct)`: unpack; name; percentages; require exact ZNN stake. At receive, derive QSR cost from active normal count, reject existing name or producer assigned to another name with `name or producing address not unique`, save pillar then producer, then consume QSR or `not enough deposited Qsr`; emit QSR transfer to Token/Burn (`vm/embedded/implementation/pillars.go:140-200`).
- `RegisterLegacy(...,publicKey,signature)`: unpack; name; percentages; validate legacy secp signature; exact stake. Decode base64 (`invalid b64 decode` only at receive), locate legacy slot or `not enough slots left`, decrement/delete slot, register Legacy, consume base QSR, emit burn (`vm/embedded/implementation/pillars.go:202-285`). Signature format is module 1.
- `Revoke(name)`: unpack; name; zero amount; require record, active, sender=stake, then the cycle position at frontier time must be in the 7-day window or `staking period still active`. Save `revokeTime=frontierUnix, amount=0`; emit exact stake back (`vm/embedded/implementation/pillars.go:287-354`).
- `UpdatePillar`: unpack/name/percentages/zero amount; require record, sender=stake, active; if producer changes, require it unused or historically assigned to this same name and save the new `02` entry; update reward and percentages; save pillar (`vm/embedded/implementation/pillars.go:578-660`).
- `Delegate(name)`: unpack/name/zero amount; require existing active pillar; overwrite `04||sender` with name. `Undelegate`: unpack empty/zero, require and delete sender entry (`vm/embedded/implementation/pillars.go:663-757`).
- `Update`, QSR and rewards use common behavior. Per-momentum rewards come from the Network reward schedule above. Reward calculation truncates after each integer division: producing reward is per-momentum reward × produced; delegation reward is `perBlock * produced * pillarWeight * totalExpected / pillarExpected / totalWeight`. The configured give portions are summed then divided by 100; each backer receives `toBackers*backerWeight/totalBackerWeight`. Remainders are not redistributed (`vm/embedded/implementation/pillars.go:399-470,488-575`).

> **MUST REPLICATE THE BUG — producer keys are permanent reservations.** Updating a producer saves the new `02` key but does not delete the old key; an old address remains usable only by that same pillar name (`vm/embedded/implementation/pillars.go:36-50,630-642`).

> **MUST REPLICATE THE BUG — mutation precedes later checks.** Register saves pillar/producer before QSR consumption, Legacy decrements the slot before registration, AddPhase/UpdatePhase below save before fund checks. VM rollback makes this atomic on an error. A reimplementation must not expose partial writes in either commitment or descendant generation (`vm/embedded/implementation/pillars.go:180-188,246-272`).

## Sentinel

ABI methods are `DepositQsr, WithdrawQsr, Register, Revoke, Update, CollectReward`. Key `01||owner20` stores `sentinelInfo(address owner,int64 registration,int64 revoke,uint256 znn,uint256 qsr)` (`vm/embedded/definition/sentinel.go:14-74`). Constants are exact `500,000,000,000` ZNN and `5,000,000,000,000` QSR; cycle is 27 locked days then 3 revoke days (`vm/constants/embedded.go:49-54`).

`Register`: empty unpack, exact ZNN amount/token; reject existing owner `sentinel is already registered`; consume exact QSR; store frontier Unix time, revoke=0 and amounts (`vm/embedded/implementation/sentinel.go:30-83`). `Revoke`: empty, zero amount; require entry, unrevoke (`sentinel is already revoked`), and 3-day window (`staking period still active`); zero both stored amounts, set revoke time, save; emit ZNN then QSR descendants in that order (`vm/embedded/implementation/sentinel.go:85-150`).

For each due epoch a sentinel has weight 1 only if its active intersection is strictly greater than 90% of the full epoch: the test is `epochDuration*90 < activeDuration*100`; exactly 90% has weight 0. Equal ZNN/QSR shares are integer divisions and remainders vanish (`vm/embedded/implementation/sentinel.go:190-252`). Zero-weight sentinels are skipped before any reward write: no `80` deposit or `84` history record is created for them (`vm/embedded/implementation/sentinel.go:226-231`) — unlike Stake and Liquidity below, which do write zero-value records.

## Stake

ABI: `Stake(int64 durationInSec)`, `Cancel(hash id)`, `CollectReward`, `Update`; key `01||owner20||id32` stores `(uint256 amount,uint256 weightedAmount,int64 start,int64 revoke,int64 expiration)` (`vm/embedded/definition/stake.go:16-72`). Duration is 30..360 days in exact 30-day multiples; minimum is `100,000,000` ZNN (`vm/constants/embedded.go:56-62`).

`Stake`: unpack; require amount >= minimum and ZNN; then validate duration; canonicalize. Store id=send hash and `weighted=floor(amount*(9+duration/30days)/10)`, start=frontier Unix, expiration=start+duration (`vm/embedded/implementation/stake.go:22-73`). `Cancel`: unpack; zero amount; require `owner,id`; expiration must be <= frontier time or `staking period still active`; set revoke time and amount=0, retain entry, emit original ZNN (`vm/embedded/implementation/stake.go:76-138`).

Epoch weight is `weightedAmount * seconds(active intersection with epoch)`. Reward is `epochQSR * entryWeight / totalWeight` (epoch QSR total from the Network reward schedule); a revoked entry is deleted only when `revokeTime < epochEnd` (not equality) (`vm/embedded/implementation/stake.go:175-253`).

> **MUST REPLICATE THE BUG — zero-weight entries still write reward records.** When the epoch's cumulated weight is nonzero, `addReward` runs for EVERY stored entry, including zero-weight ones (created after the epoch or revoked before it): keys `80||owner` and `84||owner||epochLE` are written even for a (0,0) addition (`vm/embedded/implementation/stake.go:210-228`; `vm/embedded/implementation/common.go:92-105`). When the cumulated weight is zero, the epoch returns early: no reward records are written and revoked entries are NOT deleted that epoch (`vm/embedded/implementation/stake.go:206-208`).

## Token

Key `01||zts10` stores `(address owner,string name,string symbol,string domain,uint256 total,uint256 max,uint8 decimals,bool mintable,bool burnable,bool utility)`; ZTS is derived from the Issue send hash exactly as in module 1 (`vm/embedded/definition/token.go:16-49,74-151`; `vm/embedded/implementation/token.go:70-72`). Constants: issue payment `100,000,000` ZNN; max byte lengths 40/10/128; supply max `2^255-1`; decimals <=18 (`vm/constants/embedded.go:69-76`).

`IssueToken` checks, in order: ABI; nonempty name <=40; symbol nonempty <=10; domain <=128; name regex `^([a-zA-Z0-9]+[-._]?)*[a-zA-Z0-9]$`; symbol `^[A-Z0-9]+$`; empty domain or domain regex `^([A-Za-z0-9][A-Za-z0-9-]{0,61}[A-Za-z0-9]\\.)+[A-Za-z]{2,}$`; symbol not ZNN/QSR; decimals; max<=2^255-1; max!=0; max>=total; if nonmintable max==total; then token and payment. Text failures return `invalid token name/symbol/domain/decimals`, supply failures `invalid token total/max supply`, payment failures `invalid token or amount` (`vm/embedded/implementation/token.go:23-106`). Receive rejects an existing derived ZTS with `there is another token with the same id`, saves, adds total to Token balance and emits total supply to issuer (`vm/embedded/implementation/token.go:108-153`).

`Mint`: unpack; requested amount >0; attached amount zero; require token; mintable; capacity; for ZNN/QSR sender must be any embedded address, otherwise sender must owner. Add supply/balance and emit requested token. If receiver is embedded, descendant data is canonical `Donate()`; otherwise data is nil (`vm/embedded/implementation/token.go:156-237`). `Burn`: empty; attached amount >0 of any token; require token; allow owner or globally burnable; if nonmintable subtract amount from both max and total, else total only; subtract contract balance; no descendant (`vm/embedded/implementation/token.go:239-285`). `UpdateToken`: unpack; rejects only attached amount with positive sign; require owner; mintable may change true→false only and then max=total; owner and burnable can change freely (`vm/embedded/implementation/token.go:288-350`).

> **MUST REPLICATE THE BUG — negative amount predicate.** `UpdateToken` tests `Amount.Sign()>0`, not `!=0`; although normal block validation excludes negative amounts, direct method conformance must preserve this ordered predicate (`vm/embedded/implementation/token.go:295-305`).

## Accelerator

Status numbers: Voting=0, Active=1, Paid=2, Closed=3, Completed=4. Keys `01||id32` and `02||id32` store Project and Phase fields exactly in ABI declaration order: Project `(id,owner,name,description,url,znn,qsr,creation,lastUpdate,status,phaseIds[])`; Phase `(id,projectId,name,description,url,znn,qsr,creation,accepted,status)` (`vm/embedded/definition/accelerator.go:15-115,127-177`). Limits: name 1..30 bytes; description 1..240; URL matches `^([Hh][Tt][Tt][Pp][Ss]?://)?[a-zA-Z0-9]{2,60}\\.[a-zA-Z]{1,6}([-a-zA-Z0-9()@:%_+.~#?&/=]{0,100})$`; requested ZNN <=500,000,000,000 and QSR <=5,000,000,000,000. Creation costs exactly 100,000,000 ZNN. Contract expires only when `genesisUnix + 622080000 < frontierUnix` (20×12×30 days) (`vm/constants/embedded.go:26-37`; `vm/embedded/implementation/accelerator.go:20-50`).

`CreateProject`: ABI, metadata, exact payment; running check; save Voting project id=send hash and votable key (`vm/embedded/implementation/accelerator.go:103-165`). `AddPhase`: ABI and metadata only; running; project exists, sender owner, project Active, previous phase absent or Paid; save new Voting phase, append id/save project, add votable key, then ensure sum phase funds does not exceed project (`vm/embedded/implementation/accelerator.go:167-251`). `UpdatePhase`: ABI and metadata only; running; project exists/owner; current phase exists and Voting; save replacement id=send hash, replace final id, check funds, delete every old vote, delete the old votable, add the new votable, then delete the old phase (`vm/embedded/implementation/accelerator.go:427-517`).

`Update`: empty/zero; running; 300-momentum gate; read projects and active pillar count, stable-sort by current phase creation timestamp (missing phase uses frontier time), then process. A vote passes iff Yes>No and `Total*100 > numPillars*33`. Voting projects are activated if the time condition below and vote passes; otherwise eventually Closed. Active Voting phases are paid only if votes pass, both balances suffice, and current descendant count <40. It appends ZNN then QSR descendants, even when either amount is zero; both descendants are addressed to `project.Owner` and carry `Data` equal to the raw 32-byte phase id (not ABI-encoded, not empty). It sets phase Paid/accepted time and project Completed iff phase sums exactly exhaust both requested totals (`vm/embedded/implementation/accelerator.go:253-424`, descendant construction at `375-405`).

> **MUST REPLICATE THE BUG — inverted voting-period test.** While `creation + 14 days >= now`, Update checks votes and can activate. Once `now` is later, it closes without checking votes (`vm/embedded/implementation/accelerator.go:347-361`).

> **MUST REPLICATE THE BUG — attached funds accepted.** `AddPhase` and `UpdatePhase` never test `block.Amount`; any otherwise valid transferred token is retained by Accelerator (`vm/embedded/implementation/accelerator.go:177-190,434-447`).

## Swap

ABI is `RetrieveAssets(string publicKey,string signature)`; a raw 32-byte `keyIdHash` is the entire storage key, with value `swapEntry(uint256 znn,uint256 qsr)`—there is no prefix (`vm/embedded/definition/swap.go:13-76`). Signature verification and `PubKeyToKeyIdHash` are specified in module 1.

Validation order is ABI, signature, zero attached amount. Receive base64-decodes public key (failure is `forbidden parameter` here), requires a nonzero existing deposit, computes current epoch, applies decay, emits ZNN mint then QSR mint for positive legs, and saves both deposit amounts as zero rather than deleting (`vm/embedded/implementation/swap.go:39-131`). Decay is 100% before epoch 90; thereafter `ticks=(epoch-90+1)/30`, loss=10×ticks capped only when >100, and each asset becomes `floor(asset*(100-loss)/100)` (`vm/embedded/implementation/swap.go:19-37`; `vm/constants/embedded.go:85-92`). Thus epochs 90..118 still have zero ticks/no decay, epoch119 loses 10%, and a loss exactly 100 produces zero.

## HTLC

Available only after HTLC spork. ABI and storage:

| key | value |
|---|---|
| `01||id32` | `(address timeLocked,address hashLocked,tokenStandard zts,uint256 amount,int64 expiration,uint8 hashType,uint8 keyMaxSize,bytes hashLock)` |
| `02||address20` | `(bool allowed)` |

HashType 0 is SHA3-256 and 1 is SHA-256; both digest lengths are 32 (`vm/embedded/definition/htlc.go:19-108,119-144,241-260`).

`Create`: ABI; hash type valid; hash lock exactly 32; attached amount nonzero; then frontier Unix must be strictly less than expiration or `invalid expiration time`. Save id=send hash, timeLocked=sender, token/amount from send (`vm/embedded/implementation/htlc.go:37-118`). `Reclaim`: ABI; rejects only positive attached amount; require entry; sender=timeLocked; frontier Unix >= expiration; delete and emit asset to timeLocked (`vm/embedded/implementation/htlc.go:121-188`). `Unlock`: ABI; rejects only positive attached amount; require entry; if hashLocked has explicitly denied proxy, sender must hashLocked; frontier must be strictly before expiration; preimage length <= uint8 keyMaxSize; hash with selected function and exact-compare; delete and emit to hashLocked (`vm/embedded/implementation/htlc.go:190-278`). `DenyProxyUnlock`/`AllowProxyUnlock`: empty/zero, overwrite key `02||sender` false/true (`vm/embedded/implementation/htlc.go:280-356`).

> **MUST REPLICATE THE BUG — default allow and sticky explicit state.** Missing proxy record means allow. Both methods save a record; neither can restore the missing/default state (`vm/embedded/implementation/htlc.go:20-35`).

> **MUST REPLICATE THE BUG — negative amount predicate.** Reclaim and Unlock test `Sign()>0`, not nonzero (`vm/embedded/implementation/htlc.go:128-140,197-210`).

## Bridge

Available after bridge/liquidity spork. Constants: administrator `z1qr9vtwsfr2n0nsxl2nfh6l5esqjh2wfj85cfq9`; fee denominator/max 10000; post-unhalt blockade 2160 momentums; administrator delay 17280; soft delay 8640; minimum guardians 5; uncompressed/compressed secp keys 65/33 bytes and recoverable signature 65 (`vm/constants/embedded.go:94-105`). Network classes are NoM=1 and EVM=2 (`vm/embedded/definition/bridge.go:245-257`).

Persistent records (ABI field order is authoritative):

| key | value fields |
|---|---|
| `01||ASCII(decimal(MaxInt64-creationHeight))||id32` | wrap `(u32 class,u32 chain,string to,zts,string token,u256 amount,u256 fee,string signature,u64 creationHeight)` |
| `02||txHash32||logIndex_u32BE` | unwrap `(u64 registration,u32 class,u32 chain,address to,string token,zts,u256 amount,string signature,u8 redeemed,u8 revoked)` |
| `03` | bridge `(administrator,compressedKey,decompressedKey,allowKeyGen,halted,unhaltedAt,unhaltDuration,tssNonce,metadata)` |
| `04` | orchestrator `(windowSize,keyGenThreshold,confirmationsToFinality,estimatedMomentumTime,allowKeyGenHeight)` |
| `05||class_u32BE||chain_u32BE` | network `(class,id,name,contractAddress,metadata,bytes[] packedTokenPairs)` |
| `06||id32` | request pair `(creationHeight)` |
| `07||zts10` | accumulated fee `(uint256)` |

Definitions and encoders are at `vm/embedded/definition/bridge.go:141-213,245-257,284-326,446-539,638-718,837-865,993-1042`.

> **MUST REPLICATE THE BUG — variable-length wrap key.** The reverse height is unpadded decimal ASCII. Lexicographic iteration is therefore not a numeric reverse-height ordering across changes in decimal digit length (`vm/embedded/definition/bridge.go:689-718,750-781`). Saving a wrap also saves `06||id`; updates rewrite both.

Operational precondition `CanPerformAction` checks in order: initialized Bridge (nonempty compressed key and nonzero administrator), security has at least five guardians, not halted and `unhaltedAt+duration < frontierHeight`, initialized orchestrator (all four configuration fields nonzero). Exact failures are `bridge info is not initialized`, `security not initialized`, `bridge is halted`, `orchestrator info is not initialized` (`vm/embedded/implementation/bridge.go:58-113`).

Core asset methods:

- `WrapToken(u32 class,u32 chain,string to)`: ABI; `go-ethereum IsHexAddress(to)` or `forbidden parameter`; positive attached amount. Preconditions; find network/pair by exact ZTS string; bridgeable; amount>=minimum. Store lowercased destination and the token address copied byte-exactly from the matched pair (only `ToAddress` is lowercased; `TokenAddress = tokenPair.TokenAddress`, `vm/embedded/implementation/bridge.go:193-195`), fee=floor(amount*feePct/10000), add fee record, save request. If `owned`, emit `amount-fee` of the received token to Token/Burn; otherwise retain all (`vm/embedded/implementation/bridge.go:139-225`).
- `UpdateWrapRequest(hash id,string signature)`: ABI; attached amount zero else **`invalid token total/max supply`**; preconditions; request/network/pair exact match; verify signature; set signature and save (`vm/embedded/implementation/bridge.go:270-344`).
- `UnwrapToken(class,chain,txHash,logIndex,to,tokenAddress,amount,signature)`: ABI; tokenAddress must be hex or `invalid destination address`; amount positive; attached zero. Preconditions; pair key must not exist (`invalid transaction hash`); network; lowercase token pair redeemable; verify; save unreedeemed/unrevoked request at frontier height (`vm/embedded/implementation/bridge.go:346-480`).
- `RevokeUnwrapRequest`: ABI/zero; load bridge then request; administrator only; set revoked=1 even if already redeemed/revoked (`vm/embedded/implementation/bridge.go:1459-1508`).
- `Redeem`: ABI/zero; operational preconditions; request exists and neither flag; network; pair match uses **ZTS OR token address**; require `frontierHeight-registration >= redeemDelay`; set redeemed before constructing descendant. Owned pair emits zero-value call to Token/Mint; nonowned requires balance and sends asset directly (`vm/embedded/implementation/bridge.go:1511-1617`). VM rollback restores the redeemed flag if balance/mint construction fails.

EVM wrap-signature message is Ethereum ABI packing of seven words `(class,chain,contractAddress,id,to,token,amount-fee)`, Keccak-256, Ethereum personal-message prefix `\x19Ethereum Signed Message:\n32`, then Keccak. NoM uses SHA3-256 of packed values. Unwrap packs `(class,chain,txHash,logIndex,toAddressBytes-as-uint256,tokenAddress,amount)` and applies the same class hash (`vm/embedded/implementation/bridge.go:228-268,346-367`). Signature verification base64-decodes a 65-byte uncompressed public key and 65-byte recoverable signature, recovers the key, and byte-compares it (`vm/embedded/implementation/bridge.go:30-56`).

Administration methods, in observable order:

- `SetNetwork`: ABI, amount zero, name length 3..32, class/chain >=1, hex contract, syntactically valid JSON; administrator only; overwrites the network and **clears all token pairs** (`vm/embedded/implementation/bridge.go:483-559`). `RemoveNetwork` administrator-only requires nonempty name then deletes (`vm/embedded/implementation/bridge.go:561-616`). `SetNetworkMetadata` validates JSON and replaces metadata (`vm/embedded/implementation/bridge.go:618-678`). JSON accepts any JSON scalar/array/object, not just objects (`vm/embedded/implementation/bridge.go:680-683`).
- `SetTokenPair`: ABI/zero; owned forbidden for ZNN/QSR; token hex; ZTS nonzero; fee<=10000; redeemDelay nonzero; JSON. Administrator/network/security; perform soft time challenge over parameter hash. Then replace every pair whose ZTS **or** address matches; a second match returns `forbidden parameter`; append if none (`vm/embedded/implementation/bridge.go:685-806`). `RemoveTokenPair` requires an exact ZTS **and** exact-case token address match, with no lowercasing (`vm/embedded/implementation/bridge.go:808-881`).
- `Halt(signature)`: ABI/zero; reject already halted. Administrator needs no signature and does not increment nonce; any other sender must validate TSS signature over ABI `(method,class=1,chainIdentifier,tssNonce)` then increments nonce. Save halted (`vm/embedded/implementation/bridge.go:883-961`). `Unhalt`: require currently halted then administrator; save `unhaltedAt=frontierHeight, halted=false`; action remains blocked through equality at +2160 (`vm/embedded/implementation/bridge.go:964-1013`).
- `Emergency`: ABI/zero; bridge and security record; administrator; set administrator zero, both TSS keys empty, halted true (`vm/embedded/implementation/bridge.go:1016-1067`).
- `ChangeTssECDSAPubKey`: ABI; base64 compressed key exactly33; zero amount; security and orchestrator initialized. Decompression constructs `04||X.Bytes()||Y.Bytes()` without left-padding X or Y. Nonadministrator requires allowKeyGen and old+new TSS signatures over SHA3 of ABI `(method,1,chain,tssNonce,newKeyWithoutPrefix)` and increments nonce. Administrator instead completes a soft time challenge over SHA3 of decompressed bytes. Save keys and allowKeyGen=false (`vm/embedded/implementation/bridge.go:1069-1207`).
- `ChangeAdministrator`: valid nonzero address/zero amount; current admin, security; administrator-delay challenge over SHA3(address bytes), then save (`vm/embedded/implementation/bridge.go:1210-1278`). The SetBytes failure branch incorrectly returns the previous `err`, normally nil, but the ABI-sized address makes failure unreachable.
- `SetAllowKeyGen`: ABI/zero; bridge, security, not halted, orchestrator, administrator; save flag; when true also save allowKeyGenHeight=frontier (`vm/embedded/implementation/bridge.go:1281-1346`). `SetOrchestratorInfo`: four nonzero values/zero amount; administrator; overwrite four fields, preserve allow height (`vm/embedded/implementation/bridge.go:1348-1405`). `SetBridgeMetadata`: zero/JSON/admin, direct save (`vm/embedded/implementation/bridge.go:1408-1457`).
- `NominateGuardians`: ABI/zero; at least5, each nonzero valid address; administrator; sort addresses by their Bech32 string, challenge SHA3(concatenated 20-byte addresses) for administrator delay; replace guardians and parallel zero-vote array (`vm/embedded/implementation/bridge.go:1619-1706`). Duplicates are not rejected.
- `ProposeAdministrator`: ABI/nonzero address/zero amount; allowed only while administrator is zero. Sender must be guardian; overwrite its indexed vote. Scan votes in guardian order, count by address string, and on count >floor(n/2) set administrator and clear every vote; save security in all cases (`vm/embedded/implementation/bridge.go:1709-1803`).

> **MUST REPLICATE THE BUG — short coordinate encoding.** TSS decompression does not pad X/Y to 32 bytes before concatenation. A leading-zero coordinate produces a decompressed key shorter than 65 bytes, which later fails normal signature validation (`vm/embedded/implementation/bridge.go:1155-1160`; `vm/embedded/implementation/bridge.go:35-37`).

> **MUST REPLICATE THE BUG — invalid compressed points panic at receive.** Static validation checks only successful Base64 decoding and decoded length 33; it does not validate the compressed tag or curve membership. If decompression returns nil coordinates, receive dereferences them and panics. The supervisor converts this to exactly `supervisor - VM panic`; the account-context snapshot and all intermediate Bridge writes are discarded. A clean curve-validation error is a divergence (`vm/embedded/implementation/bridge.go:1108-1127,1152-1160`; `vm/supervisor.go:150-160`; `vm/constants/errors.go:5-7`).

> **MUST REPLICATE THE BUG — case asymmetry.** Token addresses are lowercased on pair save and unwrap/wrap request creation, but `RemoveTokenPair` compares the caller's original string exactly. A checksummed/mixed-case spelling can validate as hex yet return `token not found` (`vm/embedded/implementation/bridge.go:773-783,861-872`).

## Liquidity

Available method set changes twice: origin has `Update,Donate`; accelerator adds privileged `Fund,BurnZnn`; bridge/liquidity replaces Update behavior and adds all staking/security methods (`vm/embedded/embedded.go:84-95,118-120,193-199`). Key `01` stores `(administrator,isHalted,znnReward,qsrReward,bytes[] tokenTuples)`; a missing record defaults to the Bridge initial administrator, false, zero, zero, nil. Each tuple is `(string tokenStandard,u32 znnPercentage,u32 qsrPercentage,u256 minAmount)`. Key `02||owner20||id32` stores `(amount,zts,weighted,start,revoke,expiration)` (`vm/embedded/definition/liquidity.go:17-122,168-242,245-339`).

Origin Update mints epoch liquidity ZNN then QSR to Liquidity, processing due epochs until the result already contains at least 20 descendants; since each epoch adds two, at most 10 epochs emit descendants (`vm/embedded/implementation/liquidity.go:22-109`). After the bridge/liquidity spork, Update processes exactly one due epoch of stake rewards (`vm/embedded/implementation/liquidity.go:490-523,721-741`).

> **MUST REPLICATE THE BUG — origin Update advances the epoch counter past the descendant cap without minting.** The loop condition `checkAndPerformUpdateEpoch(...) == ErrEpochUpdateTooRecent || len(result) >= 20` evaluates the init call first: when an 11th epoch is due, `checkAndPerformUpdateEpoch` increments and SAVES `lastEpochUpdate` (`83`) before the `len(result) >= 20` term returns. That 11th epoch's counter is consumed with NO mint descendants emitted, and its liquidity mints are never produced by any later call (subsequent calls resume from the advanced counter) (`vm/embedded/implementation/liquidity.go:95-108`; `vm/embedded/implementation/common.go:75-82`).

`Fund(znn,qsr)` and `BurnZnn(amount)` validate sender against the configured Spork address **before ABI decoding**, do not check attached amount, and before accelerator activation return success/no descendants. After activation Fund requires both balances and emits ZNN then QSR donations to Accelerator; Burn requires ZNN balance and emits Token/Burn (`vm/embedded/implementation/liquidity.go:111-238`).

`SetTokenTuple`: ABI/zero; array lengths equal; if nonempty, every ZTS parses/nonzero/unique and uint32 running ZNN/QSR sums must each equal10000. A ZTS parse failure propagates the raw `types.ParseZTS` error rather than normalizing it; for example `"not-a-zts"` returns exactly `invalid separator index -1`. Zero or duplicate ZTS returns `forbidden parameter`; bad final sums return `invalid percentages`. The uint32 sums wrap, so percentage vectors whose modular sums equal 10000 are accepted. Security, administrator; build tuple order exactly as input, soft-delay challenge over SHA3 of concatenated individually ABI-packed tuples, then save (`vm/embedded/implementation/liquidity.go:240-351`; `common/types/tokenstandard.go:54-69`).

> **MUST REPLICATE THE BUG — uint32 percentage wrap.** Totals use uint32 addition. Arrays whose mathematical sum exceeds `2^32-1` can wrap to 10000 and pass (`vm/embedded/implementation/liquidity.go:264-289`).

`LiquidityStake(duration)`: ABI and duration only (30..360 days in 30-day units); receive finds exact ZTS string in configured tuples and then enforces amount>=minimum. Store id=send hash; weighted=`amount * weights[duration/30days]`, where weights are `[0,1,...,12]` (`vm/constants/embedded.go:147-149`; `vm/embedded/implementation/liquidity.go:353-425`). `CancelLiquidityStake` mirrors Stake Cancel and returns the staked token (`vm/embedded/implementation/liquidity.go:427-488`).

> **MUST REPLICATE THE BUG — no static token/amount check.** LiquidityStake accepts any token and amount during static validation; semantic receipt performs tuple/minimum checks. `UnlockLiquidityStakeEntries` uses the call block's `TokenStandard` even though attached amount must be zero; it shortens expiration of all entries having that ZTS to frontier time (`vm/embedded/implementation/liquidity.go:367-409,793-839`).

Per epoch, if halted, mint the base ZNN/QSR rewards back to Liquidity and give stakers none. Otherwise, if contract balances cover both configured additional rewards, append burn descendants for each positive additional amount and add them to distributable totals; if either balance is insufficient, silently add neither. Split each total by tuple percentages, then each tuple share by time-weighted stake using truncating integer division. For every stake entry whose token has a configured tuple, `addReward` writes keys `80||owner` and `84||owner||epochLE` even when the computed share is zero (e.g. an entry whose per-token cumulated weight is zero is skipped by `continue` before the write, but an entry with nonzero token cumulated weight and zero individual weight still writes a (0,0) record). Deleted revoked entries use strict `revoke<epochEnd`, and only on the path where the entry's token cumulated weight is nonzero. Any undistributed remainder is minted back to Liquidity; if distributed totals exceed available, return `invalid liquidity stake rewards` (`vm/embedded/implementation/liquidity.go:541-718`).

Administration: `SetIsHalted` directly toggles after admin check; `SetAdditionalReward` applies soft challenge over Ethereum-ABI `(uint256,uint256)` then SHA3; `ChangeAdministrator`, `NominateGuardians`, `ProposeAdministrator`, and `Emergency` mirror Bridge semantics using Liquidity's administrator and shared keys `87/88`. Emergency zeros admin and halts (`vm/embedded/implementation/liquidity.go:744-790,841-995,998-1242`).

## Errors, ordering, plasma, determinism

All exact embedded errors are the strings at `vm/constants/errors.go:5-104`. Check ordering above is observable whenever one input violates multiple predicates. Method plasma is the value returned by each method's `GetPlasma`, in units of the `AlphanetPlasmaTable` where `EmbeddedSimple = 52500`, `EmbeddedWWithdraw = 73500`, `EmbeddedWDoubleWithdraw = 94500` (`vm/constants/plasma.go`; module 6 for derivation). Simple unless listed here:

| method(s) | plasma | source |
|---|---|---|
| `EmbeddedWWithdraw` (73500): Token `IssueToken`, Token `Mint`, Pillar `Revoke`, Stake `Cancel`, Accelerator `Update`, HTLC `Reclaim`, HTLC `Unlock`, Bridge `Redeem`, Liquidity `CancelLiquidityStake`, common `WithdrawQsr` | 73500 | `token.go:74-76,160-162`; `pillars.go:291-293`; `stake.go:80-82`; `accelerator.go:274-276`; `htlc.go:125-127,194-196`; `bridge.go:1515-1517`; `liquidity.go:431-433`; `common.go:234-236` |
| `EmbeddedWDoubleWithdraw` (94500): Sentinel `Revoke`, Swap `RetrieveAssets`, Liquidity `CollectReward` (bridge era) | 94500 | `sentinel.go:89-91`; `swap.go:43-45`; `vm/embedded/embedded.go:89` |
| Pillar `Register`, Pillar `RegisterLegacy`: `2*EmbeddedSimple` | 105000 | `pillars.go:144-147,206-209` |
| `CollectReward` era-dependent: Pillar/Sentinel/Stake in the origin table use `EmbeddedSimple + EmbeddedWWithdraw`; the accelerator table replaces them with `EmbeddedSimple` | 126000 (origin) → 52500 (accelerator+) | `vm/embedded/embedded.go:115-117,145,166,182` |

The `EmbeddedWWithdraw` label covers non-withdrawal methods too (Token `IssueToken`/`Mint`); it is a plasma tier, not a semantic claim. Numeric table values are module 6.

Storage iterators are lexicographic LevelDB order, not Go map order. Accelerator explicitly stable-sorts projects; guardian lists explicitly sort; Pillar reward maps are sorted only while building one reward map/logging, while reward arithmetic uses exact integer values (`vm/embedded/implementation/accelerator.go:331-346`; `vm/embedded/implementation/bridge.go:1679-1687`; `vm/embedded/implementation/pillars.go:473-506`). All arithmetic is `big.Int` arbitrary precision except explicitly typed uint8/u32/u64/int64 operations. There is no floating point and no randomness. Time is exclusively committed frontier/genesis momentum Unix seconds; epoch conversion is consensus configuration, never wall clock.

### Network-selected genesis records

Contract code defines defaults, but actual mainnet initial Bridge, Security, Orchestrator, token-pair, liquidity tuple, swap, legacy-pillar, and spork records come from the selected genesis configuration. They are network data, not chain-universal contract constants. Mainnet conformance MUST import the exact 3,110,907-byte JSON raw string identified in module 1 by SHA-256 `be1ea67ecc33f1effe3bac86c7b23f94916bdc654cbf7db0a80e3244e6038206`, then materialize it through the genesis rules specified in modules 3–4. Relevant default constructors are `vm/embedded/definition/bridge.go:309-342,1008-1036`, `vm/embedded/definition/common.go:581-642`, and `vm/embedded/definition/liquidity.go:185-215`; the authoritative mainnet records begin at `chain/genesis/embedded_genesis_string.go:4` and extend through line 110,364.

The canonical payload is bundled at [`fixtures/mainnet-genesis.json`](./fixtures/mainnet-genesis.json). It is exactly 3,110,907 bytes with SHA-256 `be1ea67ecc33f1effe3bac86c7b23f94916bdc654cbf7db0a80e3244e6038206`. The fixture bytes, not a reconstructed or normalized JSON document, are the mainnet genesis input.
