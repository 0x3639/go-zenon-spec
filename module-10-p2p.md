# Module 10 — P2P protocol, handshake, propagation, and sync

## Compatibility boundary

This specification describes the protocol emitted and accepted by go-zenon commit `667a69d9e9a418edf7580b08492ba5dcb9efd63a`. The stack is the legacy Ethereum discovery-v4 plus fixed-size-auth RLPx-v4 transport, carrying a Zenon chain protocol advertised under the misleading capability name `eth/61`. It is not compatible with modern EIP-8 variable-size authentication unless the peer also implements this legacy fixed-size form (`p2p/discover/udp.go:37-111,400-463`; `p2p/rlpx.go:45-68,256-281`; `protocol/handler.go:76-90`).

P2P scheduling, peer choice, connection timing, discovery-table contents, and packet randomness are not consensus inputs. They determine which candidate data reaches validation and when; accepted blocks must still pass modules 3–8. Implement the byte protocol exactly for interoperability, but do not feed any peer ordering or wall-clock value into state commitment.

All structured TCP and UDP payloads below use canonical Ethereum RLP: byte strings and unsigned integers use their shortest encoding, zero is the empty byte string `80`, integers 1..127 are their own byte, structs are lists in declared field order, and fixed byte arrays are byte strings. The generic sender RLP-encodes its data and records the payload byte count as a uint32 (`p2p/message.go:39-55,89-108`). Module 2 gives the complete RLP rules used by this pinned dependency.

## Node identity and discovery-v4 UDP

A node identity is the 64 raw bytes `X[32] || Y[32]` of an uncompressed secp256k1 public key, omitting byte `04`. Both coordinates are big-endian and left-padded by elliptic marshaling. A received ID is rejected as a public key when `(X,Y)` is not on secp256k1 (`p2p/discover/node.go:38-64,155-233`). The textual form is lowercase 128-digit hex. An enode URL is `enode://<id>@<numeric-IP>:<TCP-port>` and adds `?discport=<UDP-port>` only when UDP differs. DNS names are rejected; the optional input ID prefix `0x` is accepted (`p2p/discover/node.go:71-143,169-183`).

### Datagram envelope

Every discovery datagram is exactly:

```
packet-hash[32] || signature[65] || packet-type[1] || rlp(packet-body)
```

`signature` is recoverable secp256k1 ECDSA over `Keccak-256(packet-type || rlp(body))`; its final byte is the recovery ID emitted by go-ethereum `crypto.Sign`. `packet-hash = Keccak-256(signature || packet-type || rlp(body))`. The receiver first requires at least 98 bytes, then verifies the packet hash, recovers the node ID from the signature, selects a body by packet type, and RLP-decodes the remainder. Unknown type returns `unknown type: N` (`p2p/discover/udp.go:400-463,496-523`; `p2p/discover/node.go:220-233`). Input is read into a 1280-byte buffer, so a larger UDP datagram is truncated and normally fails `bad hash` (`p2p/discover/udp.go:466-480`).

Packet bodies, in exact RLP field order, are:

| type byte | name | body |
|---:|---|---|
| `01` | ping | `[Version:uint, From:Endpoint, To:Endpoint, Expiration:uint64]` |
| `02` | pong | `[To:Endpoint, ReplyTok:bytes, Expiration:uint64]` |
| `03` | findnode | `[Target:NodeID64, Expiration:uint64]` |
| `04` | neighbors | `[Nodes:list<Node>, Expiration:uint64]` |

`Endpoint = [IP:bytes, UDP:uint16, TCP:uint16]`; `Node = [IP:bytes, UDP:uint16, TCP:uint16, ID:NodeID64]`. Outgoing IPv4 is exactly four bytes and IPv6 exactly sixteen. A neighbor is discarded if IP is multicast or unspecified, or UDP is zero; loopback/private IPs and invalid curve points are not rejected here (`p2p/discover/udp.go:68-111,121-128`). Discovery version is exactly 4. Expiration is `uint64(now.Unix()+20)`; an incoming packet is expired only when its whole-second time is strictly before the local current time (`p2p/discover/udp.go:37-58,526-603`).

Ping sends local endpoint as `From`, remote UDP endpoint with TCP zero as `To`, and waits for any pong from the expected node ID. Pong sets `To.IP` and `To.UDP` from the observed UDP source address but takes `To.TCP` from the ping's advertised `From.TCP` field (`p2p/discover/udp.go:113-119,533-534`); it uses the request's complete 32-byte packet hash as `ReplyTok`, but matching ignores `ReplyTok` and checks only node ID plus packet type. A ping is checked in order: expiration, version; it is then answered. An unsolicited ping starts asynchronous bonding. Pong is checked expiration then pending-match, otherwise `unsolicited reply` (`p2p/discover/udp.go:261-276,315-323,526-556`). Expiration narrows the wire uint64 to int64 before `time.Unix`; values above MaxInt64 wrap to negative/pre-epoch times and are expired. In addition, Go's `time.Unix` adds the internal epoch offset 62135596800 inside an int64, so any `Expiration >= 9223371974719179008` (`= 2^63-1 - 62135596800 + 1`) overflows to a wrapped pre-epoch instant and is also expired — including MaxInt64 itself. The largest wire value evaluated normally is `9223371974719179007` (verified by execution against the pinned source) (`p2p/discover/udp.go:601-603`).

Findnode checks expiration then requires any stored node record for the sender, otherwise `unknown node`. Its target distance is calculated against `Keccak-256(Target64)`; up to the 16 closest table entries are returned. Neighbors are split at 12 maximum-size nodes per packet, the computed limit that keeps envelope size below 1280. A neighbors reply checks expiration then pending-match. The requester completes after 16 raw entries have arrived, including invalid entries; valid returned nodes may therefore number fewer than 16 (`p2p/discover/udp.go:278-299,409-429,559-598`; `p2p/discover/table.go:40-48`). Pending RPC timeout is 500 ms. Bonding requires a successful outbound ping/pong and, when the remote did not initiate, waits for the reciprocal ping but deliberately ignores that wait's error. At most 16 bonds run concurrently (`p2p/discover/udp.go:51-58,326-396`; `p2p/discover/table.go:370-468`).

Discovery table buckets are indexed by the base-2 logarithmic XOR distance between `Keccak-256(nodeID)` hashes; there are 257 buckets, each capped at 16, and lookup concurrency is 3. Stored nodes unseen for 24 hours are removed by an hourly cleanup (`p2p/discover/node.go:236-301`; `p2p/discover/table.go:40-48,86-115`; `p2p/discover/database.go:43-68`). These database keys and table order are operational only and never enter the ledger state.

Discovery signing uses the pinned go-ethereum secp256k1 with RFC6979 deterministic nonces, so a packet is fully reproducible from key and body. Worked ping vector (private key scalar 1, node ID `79be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798483ada7726a3c4655da4fbfc0e1108a8fd17b448a68554199c47d08ffb10d4b8`; From `127.0.0.1` UDP 30303 TCP 30303; To `1.2.3.4` UDP 30303 TCP 0; Expiration `1136239445`): body RLP is `dc04cb847f00000182765f82765fc9840102030482765f808443b9a355`, the signed hash `Keccak-256(01 || body)` is `871154a9638f15683c9aa859f495376fd9a97995c367d3bcd4d0855aae74b164`, and the complete 127-byte datagram is `787335dedcb505a03b596d805b7e6a7b01c426868a8074b01fa5090f0dfc9d4f2a0669f5c5cd941fec06b41dd7eb294c606ac082927e04065c57a472986e3fe47d9c98bedc4ce7f8522560647674527d3db723f1963d148ef3fd71016f87cb5f0101dc04cb847f00000182765f82765fc9840102030482765f808443b9a355` (layout `hash[0:32] || sig[32:97] || type[97] || body[98:]`, final signature byte `01` is the recovery ID). The same fields with IPv6 From `2001:db8::1` and To `::1` give body RLP `f404d79020010db800000000000000000000000182765f82765fd5900000000000000000000000000000000182765f808443b9a355` (`p2p/discover/udp.go:444-464`).

> **MUST REPLICATE THE BUG — pong token is not authenticated as the requested ping.** Pending-response matching ignores `ReplyTok`; any unexpired pong signed by the expected node ID satisfies the request (`p2p/discover/udp.go:261-265,315-323,549-556`).

> **MUST REPLICATE THE BUG — invalid neighbors count toward completion.** `nreceived` increments before endpoint validation. Sixteen malformed entries can complete a findnode request with an empty result (`p2p/discover/udp.go:280-298`).

## RLPx encryption handshake

TCP setup imposes one 5-second deadline covering encryption and base-protocol handshakes. Frame reads then have a 30-second deadline, writes 20 seconds, and disconnect writes one second (`p2p/rlpx.go:60-67,92-108`; `p2p/server.go:44-50`). All randomness below is cryptographic `crypto/rand`: initiator nonce, responder nonce, ephemeral secp256k1 keys, ECIES ephemeral key/IV, and ECDSA nonce. Consequently complete handshake bytes are intentionally nondeterministic (`p2p/rlpx.go:19-40,284-305,390-401`; `p2p/rlpx.go:343-344,451-452`).

Constants are `sskLen=16`, signature 65, raw public key 64, nonce/hash 32. Initiator plaintext is 194 bytes:

```
recoverable-signature[65]
|| Keccak-256(initiator-ephemeral-public-key64)[32]
|| initiator-static-public-key64
|| initiator-nonce32
|| token-flag[1]
```

The current node always calls the handshake with no saved token, so token-flag is zero and `token = static ECDH(local-static-private, remote-static-public)` using 16+16 ECIES shared-key parameters. The signed 32 bytes are `token XOR initiatorNonce`; the signing key is the initiator ephemeral key. The 194 bytes are ECIES-encrypted to the responder static key. ECIES overhead is exactly 113 bytes (`ephemeral pubkey65 || IV16 || HMAC-SHA256 tag32` in the pinned go-ethereum implementation), producing a fixed 307-byte auth message (`p2p/rlpx.go:45-58,179-188,252-253,309-345`).

The responder reads exactly 307 bytes, decrypts, extracts nonce and static node ID, obtains the same static ECDH token, recovers the initiator ephemeral public key from the signature, and does not validate the included ephemeral-key hash field. Its plaintext response is `responder-ephemeral-public-key64 || responder-nonce32 || 00`, 97 bytes, ECIES-encrypted to 210 bytes. The initiator reads exactly 210 bytes and ignores the response token flag (`p2p/rlpx.go:347-387,390-452`).

Session secrets are:

```
ephemeralSecret = ECDH(localEphemeralPrivate, remoteEphemeralPublic), 32 output bytes from (16,16)
sharedSecret    = Keccak-256(ephemeralSecret || Keccak-256(responderNonce || initiatorNonce))
AES             = Keccak-256(ephemeralSecret || sharedSecret)
MAC             = Keccak-256(ephemeralSecret || AES)
Token           = Keccak-256(sharedSecret)
```

The MAC hash states are initialized with **FIPS SHA3-256**, not legacy Keccak: `mac1 = SHA3-256((MAC XOR responderNonce) || encryptedAuth307)` and `mac2 = SHA3-256((MAC XOR initiatorNonce) || encryptedResponse210)`. For the initiator, egress=mac1 and ingress=mac2; responder reverses them (`p2p/rlpx.go:209-249`).

> **MUST REPLICATE THE BUG — two different SHA-3 families.** Secret derivation and discovery use go-ethereum legacy Keccak-256, but rolling frame MAC state uses `golang.org/x/crypto/sha3.New256`, which is standardized FIPS SHA3-256. Replacing either with the other makes every frame fail MAC verification (`p2p/rlpx.go:35-39,220-247`).

> **MUST REPLICATE THE BUG — ignored authentication fields.** The responder does not compare the transmitted ephemeral-public-key hash to the recovered key, and both sides ignore the received token flag. The running server never supplies a cached token (`p2p/rlpx.go:179-188,335-341,347-359,409-435`).

## RLPx framing

AES-256-CTR uses the 32-byte AES secret and an all-zero 16-byte IV. Independent encrypt and decrypt streams start from the same IV. AES-256 is also instantiated with the 32-byte MAC secret for MAC mixing (`p2p/rlpx.go:509-528`). Each frame is:

```
encrypted-header16 || header-mac16
|| encrypted-content[ceil(frameSize/16)*16]
|| frame-mac16
```

Before encryption, header bytes are `frameSize_u24BE || c2 80 80 || ten zero bytes`. `frameSize = len(RLP(messageCode)) + payloadSize`, capped at `0xffffff`; chunked frames are unsupported. Header MAC is `updateMAC(rollingMAC, encryptedHeader16)`. Content plaintext is canonical RLP of the physical uint64 message code followed immediately by the already-RLP-encoded message payload, padded with zero bytes to a 16-byte boundary. Content ciphertext bytes are written into the rolling MAC. Frame MAC seed is the current complete rolling hash; the emitted MAC is `updateMAC(rollingMAC, seed)` (`p2p/rlpx.go:486-507,531-570`).

`updateMAC(H,AES,seed)` computes `x=AES_encrypt_MACkey(first16(H.sum())) XOR first16(seed)`, writes `x` into H, and returns the first 16 bytes of the new H sum. Reading verifies header MAC before decrypting, reads the padded size, adds ciphertext to the MAC, verifies frame MAC, decrypts, RLP-decodes one message code, and exposes all remaining unpadded bytes as its payload. Exact failures are `message size overflows uint24`, `bad header MAC`, and `bad frame MAC` (`p2p/rlpx.go:573-642`). Header metadata is not checked after decryption.

## Base protocol handshake and multiplexing

The first encrypted message in each direction is the base handshake, physical code 0, RLP payload:

```
[Version:uint64, Name:string, Caps:list<[Name:string,Version:uint]>, ListenPort:uint64, ID:NodeID64]
```

The local values are Version=4, the configured client name, advertised capabilities, ListenPort=0, and local static node ID. The default client name is `metadata.Version + " " + Config.Name`, exactly `v0.0.8 znn-node` for the standard build, or `v0.0.8-libznn znn-node` under the `libznn` build tag; peers do not validate it (`p2p/config.go:13`; `node/config.go:199`; `node/defaults.go:19`; `metadata/version.go:6`; `metadata/version_libznn.go:6`). The zero listen port is observable even when TCP is listening because it is never populated (`p2p/peer.go:34-59`; `p2p/server.go:347-351`). Sending and reading occur concurrently. The incoming first message is checked in order: size<=2048 (`message too big`), disconnect special-case, code==0 (`expected handshake, got %x`), RLP decode, version equality (`DiscIncompatibleVersion`=6), nonzero ID (`DiscInvalidIdentity`=7). The protocol-handshake ID must then equal the encryption-handshake ID, and an outbound connection must equal its dial target, or disconnect reason 9 `Unexpected identity` (`p2p/rlpx.go:124-177`; `p2p/server.go:618-649`; `p2p/peer_error.go:54-86`).

Connection admission checks max peers first (except trusted/static), duplicate identity second, self third. After the base handshake it first requires at least one matching configured protocol, then repeats those checks. Exact disconnect codes 0..12 and meanings are: requested, network error, protocol error, useless peer, too many peers, already connected, incompatible P2P version, invalid identity, quitting, unexpected identity, self, read timeout, subprotocol error (`p2p/server.go:544-565`; `p2p/peer_error.go:54-86`). Disconnect payload is the RLP one-element list `[reason]`; ping and pong payloads are empty RLP lists. Incoming disconnect decode errors are ignored, leaving the reason array at zero (`Disconnect requested`). A ping is sent every 15 seconds and pong is asynchronous. Codes below 16 other than ping/disconnect are silently drained and ignored (`p2p/rlpx.go:111-121`; `p2p/peer.go:34-50,203-265`).

> **MUST REPLICATE THE BUG — disconnect reason 13 panics when formatted.** There are 13 reason strings indexed 0..12, but the bounds test is `len(table) < int(reason)` instead of `<=`. Reason exactly 13 indexes one past the array and panics; values 14 and above format as `Unknown Reason(N)` (`p2p/peer_error.go:54-97`).

Capabilities are sorted ascending by name then version to assign physical offsets. Base codes occupy 0..15. For multiple versions of the same named protocol, a later/higher sorted matching version replaces the earlier and reuses its offset. go-zenon advertises only `["eth",61]` with length 9, so its physical codes are local code +16 (`p2p/protocol.go:44-68`; `p2p/peer.go:268-303,327-375`; `protocol/protocol.go:23-44`).

## Zenon `eth/61` messages

Maximum declared payload size is 10,485,760 bytes. This check occurs after the RLPx frame has already allocated/read its declared uint24 frame, and after the subprotocol offset is removed (`protocol/protocol.go:29-44`; `protocol/handler.go:206-220`).

| local / physical code | name | exact RLP payload |
|---|---|---|
| 0 / 16 | Status | `[ProtocolVersion:u32,NetworkId:u32,TD:u64,CurrentBlock:hash32,GenesisBlock:hash32]` |
| 1 / 17 | NewBlockHashes | `list<hash32>` |
| 2 / 18 | Tx | `list<AccountBlock>` |
| 3 / 19 | GetBlockHashes | `[Hash:hash32,Amount:u64]` |
| 4 / 20 | BlockHashes | `list<hash32>` |
| 5 / 21 | GetBlocks | `list<hash32>` |
| 6 / 22 | Blocks | `list<DetailedMomentum>` |
| 7 / 23 | NewBlock | `DetailedMomentum` |
| 8 / 24 | GetBlockHashesFromNumber | `[Number:u64,Amount:u64]` |

These codes and request/status field order are fixed at `protocol/protocol.go:23-44,77-98`. A worked Status payload for version 61, network 1, TD 1, and two all-zero hashes is `f8453d0101a00000000000000000000000000000000000000000000000000000000000000000a00000000000000000000000000000000000000000000000000000000000000000`. The physical frame message-code byte is `10`. `[Number=1,Amount=512]` is `c401820200`.

### Chain-object RLP

No protobuf serialization is used on P2P. `AccountBlock` is one 22-item list in this exact order: `Version, ChainIdentifier, BlockType, Hash, PreviousHash, Height, MomentumAcknowledged, Address, ToAddress, Amount, TokenStandard, FromBlockHash, DescendantBlocks, Data, FusedPlasma, Difficulty, Nonce, BasePlasma, TotalPlasma, ChangesHash, PublicKey, Signature`. `MomentumAcknowledged` is `[Hash,Height]`; `Nonce` is the one-item list `[Data:bytes8]`; descendants recursively use the same 22-item form. A nil amount pointer follows the pinned RLP pointer rule and is encoded as the zero/empty big integer; decoding produces numeric zero. Encoding a negative amount fails exactly `rlp: cannot encode negative big.Int`. Hashes/ZTS/addresses are fixed byte strings, not textual forms (`chain/nom/account_block.go:47-49,83-119`; `common/types/hash_height.go:9-12`; RLP dependency pinned at `go.mod:10,18`).

`Momentum` is an 11-item list: `Version, ChainIdentifier, Hash, PreviousHash, Height, TimestampUnix, Data, Content, ChangesHash, PublicKey, Signature`. Cached `Timestamp` and producer are excluded by RLP tags/unexported visibility. `Content` is a list of `AccountHeader=[Address,HashHeight]`. `DetailedMomentum=[Momentum,AccountBlocks]` (`chain/nom/momentum.go:32-56`; `chain/nom/momentum_content.go:10-38`; `common/types/account_header.go:7-12`).

Worked zero values (AccountBlock has a non-nil numeric-zero Amount):

- AccountBlock RLP: `f8f3808080a00000000000000000000000000000000000000000000000000000000000000000a0000000000000000000000000000000000000000000000000000000000000000080e2a0000000000000000000000000000000000000000000000000000000000000000080940000000000000000000000000000000000000000940000000000000000000000000000000000000000808a00000000000000000000a00000000000000000000000000000000000000000000000000000000000000000c0808080c98800000000000000008080a000000000000000000000000000000000000000000000000000000000000000008080`.
- Momentum RLP: `f86b8080a00000000000000000000000000000000000000000000000000000000000000000a00000000000000000000000000000000000000000000000000000000000000000808080c0a000000000000000000000000000000000000000000000000000000000000000008080`.
- DetailedMomentum containing that Momentum and nil AccountBlocks: `f86ef86b8080a00000000000000000000000000000000000000000000000000000000000000000a00000000000000000000000000000000000000000000000000000000000000000808080c0a000000000000000000000000000000000000000000000000000000000000000008080c0`.

PublicKey, Signature, BasePlasma, TotalPlasma, and ChangesHash are transmitted even though some are excluded from the block hash. Incoming momentum timestamps and producer caches are reconstructed from TimestampUnix/PublicKey before handling (`chain/nom/account_block.go:108-119`; `chain/nom/momentum.go:91-100`; `protocol/handler.go:333-348,382-390`).

### Status handshake and exact errors

Each side concurrently sends Status, then requires its first subprotocol input to be Status. Checks are ordered and observable:

1. Wrong first code: `No status message - first msg has code %x (!= 0)`.
2. Size over 10 MiB: `Message too long - SIZE > 10485760`.
3. RLP/type decode: `Invalid message - msg msg #0 (SIZE bytes): DETAIL`.
4. Genesis mismatch: `Genesis block mismatch - REMOTE (!= LOCAL)` using lowercase unprefixed hex formatting.
5. Network mismatch: `NetworkId mismatch - REMOTE (!= LOCAL)`.
6. Protocol mismatch: `Protocol version mismatch - REMOTE (!= 61)`.
7. Only then save remote TD and head and wait for the outgoing send result.

Error prefixes are exactly `Message too long`, `Invalid message`, `Invalid message code`, `Protocol version mismatch`, `NetworkId mismatch`, `Genesis block mismatch`, `No status message`, `Extra status message`, `Suspended peer`, joined to details by ` - ` (`protocol/protocol.go:46-75`; `protocol/peer.go:202-243`; `protocol/handler.go:34-36`). TD is not accumulated difficulty: it is treated everywhere as remote momentum height (`protocol/sync.go:155-197`).

### Per-message acceptance and response order

After handshake, every message is size-checked and its unread bytes are deferred for draining. The following behavior is exact (`protocol/handler.go:206-427`):

- Status: immediately `Extra status message - uncontrolled status message`.
- GetBlockHashes: decode, clamp Amount to 512, retrieve backward from the supplied hash, and return BlockHashes. A chain lookup error disconnects with the raw error.
- GetBlockHashesFromNumber: decode, clamp to 512, first query height `Number+Amount-1` with uint64 arithmetic. If absent, use current head and replace Amount with `head.Height-Number+1`; if last height is below Number return empty. Otherwise retrieve backward from last hash then reverse to ascending height.
- BlockHashes: decode the whole hash list. A decode error silently ends handling successfully. Otherwise delivery errors, including no active sync, are logged and ignored.
- GetBlocks: require an RLP list, decode hashes in order, and append every requested hash to the diagnostic list. Add found blocks until 128 found; missing hashes do not count toward the cap. Return Blocks.
- Blocks: decode a full list or return the raw RLP/peer decode error; call EnsureCache on every item; let the announcement fetcher consume explicitly requested entries, then deliver leftovers to the downloader. Downloader-delivery errors are logged and ignored.
- NewBlockHashes: decode; malformed input is silently accepted/ignored. For every decoded hash, mark known and overwrite peer head, so the final list element becomes head. Notify the fetcher for each locally unknown hash.
- NewBlock: decode one detailed momentum; mark known and peer head. Only while SyncInfo is SyncDone enqueue it. If its height exceeds peer TD, replace TD with that height and asynchronously attempt full sync.
- Tx: decode a list. Iterate in order; nil item i returns `Invalid message - transaction i is nil`; preceding items have already been marked known. Then synchronously call pool insertion for the complete list; its returned error is discarded.
- Any other local code: `Invalid message code - CODE`.

> **MUST REPLICATE THE BUG — zero-amount height request underflows.** For `Amount=0`, the first queried height is `Number-1` by uint64 wrap (or `2^64-1` when Number=0). Subsequent replacement arithmetic can also underflow when Number is above head, before the later height comparison (`protocol/handler.go:244-275`).

> **MUST REPLICATE THE BUG — malformed announcements are accepted.** Decode failure for BlockHashes and NewBlockHashes uses a switch `break`, then returns nil; unlike other malformed messages it does not disconnect (`protocol/handler.go:277-290,357-364,423-426`).

> **MUST REPLICATE THE BUG — genesis serving mutates and restores with one shared temporary.** Before sending Blocks, every height-1 item has Momentum.Content and AccountBlocks set to nil, so genesis is served without either list. If a batch somehow contains multiple height-1 objects, the last object's saved values are restored into every such object after sending (`protocol/peer.go:139-163`).

## Propagation and known caches

Per peer, transaction-known LRU holds 32,768 hashes and momentum-known LRU 1,024. Sending a full transaction/momentum or an announcement marks it known before I/O succeeds (`protocol/peer.go:38-41,113-179`). Account blocks are sent individually to every peer not currently in the transaction-known cache (`protocol/handler.go:462-473`).

For a detailed momentum, candidate peers are those without its hash. With `propagate=true`, if `n<=10` send the full block to all n; otherwise send to `floor(sqrt(float64(n-10)))+10`. If the block is already local, announce its hash to every candidate from the original list, including peers that just received the full object because the candidate list was not recomputed (`protocol/handler.go:429-459`). Peer lists originate from Go map iteration and are not sorted, so the full-block subset is nondeterministic; this affects bandwidth only, never block bytes or state.

Initial transaction sync queues all pool transactions for each new peer. Despite the “small packs” comment, one send copies and transmits the entire remaining slice. The next peer is chosen with global `math/rand.Intn` over Go map iteration (`protocol/sync.go:31-117`).

> **MUST REPLICATE THE BUG — propagation subset and tx peer are nondeterministic.** Do not rely on which peer receives a full block or initial tx batch. Conformance requires permitted recipient count and identical payload, not a stable recipient identity (`protocol/handler.go:429-459`; `protocol/sync.go:81-93`).

## Announcement fetcher

An unknown hash announcement waits 500 ms, with 100 ms gather slack, then chooses one announcing peer using `math/rand.Intn` and requests it. Explicit request timeout is 5 seconds. Outstanding limits are 256 announced hashes and 64 delivered blocks per peer. Blocks more than 7 behind or 32 ahead of current height are discarded. Queued objects are ordered by height and imported only when height<=current+1; objects more than 7 behind or already known are forgotten (`protocol/fetcher/fetcher.go:34-42,216-318,379-408`).

Before a fetched momentum is imported, its parent must exist. The configured fast validator always returns nil, so any object with a known parent is propagated before full insertion validation. An insertion failure is logged; a fast-validator failure path exists but is unreachable in this version. Successful insertion announces the hash afterward (`protocol/handler.go:100-114`; `protocol/fetcher/fetcher.go:410-458`).

> **MUST REPLICATE THE BUG — pre-validation propagation.** The announcement fetcher's header validator is an unconditional success. A momentum with any locally known parent can be forwarded in full before normal chain insertion rejects it (`protocol/handler.go:100-114`; `protocol/fetcher/fetcher.go:421-452`).

## Full synchronization

SyncState JSON integers are Unknown=0, Syncing=1, SyncDone=2, NotEnoughPeers=3; SyncInfo fields are `state,currentHeight,targetHeight`. Target is the best peer's TD/height or zero. State is Done when current>=target, otherwise Syncing, then is unconditionally overridden to NotEnoughPeers when connected count is below configured minimum (`protocol/interfaces.go:9-26`; `protocol/sync.go:155-180`).

New-peer and 4-second timer events initiate sync only when peer count is at least the minimum. Thus the timer comment claiming it forces sync with few peers is false. The best peer is used only when its TD is strictly greater than local height (`protocol/sync.go:27-29,119-153,183-197`).

Downloader constants are hash batch 512, block batch 128, hash timeout 5 s, block soft/hard timeouts 3/9 s, maximum queued hashes 262,144, cache 4,096 blocks, and insertion batch 256 (`protocol/downloader/downloader.go:34-53`; `protocol/downloader/queue.go:34-36`). Only one sync may run. It rejects a banned head, refuses a nonempty leftover cache, resets queues/peer reputation, and requires the selected registered peer (`protocol/downloader/downloader.go:227-295`).

Ancestor search requests 512 hashes from `max(localHeight-512,0)` upward. It scans the response newest-to-oldest for a locally known hash. If none is found, it binary-searches heights `[0,localHeight]`, requiring exactly one reply per probe and requiring any locally found block's height to equal the probe. Empty first reply, timeout, wrong count, or inconsistent height is a bad/stalling peer (`protocol/downloader/downloader.go:371-481`).

Starting at ancestor+1, hash retrieval repeatedly requests 512 ascending hashes. Empty response ends hash scheduling. Any duplicate/already-scheduled hash makes the source bad. Scheduling stops without requesting more at 262,144 pending hashes (`protocol/downloader/downloader.go:484-554`). Block retrieval reserves ordered hashes across idle peers, places returned blocks by `block.Height-blockOffset`, rejects out-of-cache positions as invalid chain, requeues missing hashes, and imports only the contiguous non-nil cache prefix. Insertion occurs in batches of 256; on error, the origin peer for the failing index is dropped and sync canceled (`protocol/downloader/queue.go:146-171,203-227,229-370`; `protocol/downloader/downloader.go:556-705,707-803`).

Queue priority uses float32 conversion of a monotonically increasing integer. Pending-hash priority is therefore lossy above 2^24 and equal priorities may depend on heap behavior. Queue cancellation, expiration, and reservation iterate Go maps, so request grouping/order is nondeterministic; requested hashes are encoded from a map-produced slice by the peer implementation (`protocol/downloader/queue.go:146-171,229-313`; `protocol/downloader/peer.go:126-148`). This may change request layout and peer attribution but must not change the ordered chain ultimately inserted.

Error classes `timeout`, `action from bad peer ignored`, `peer is stalling`, `peer head hash already banned`, `empty hash set by peer`, `no peers available or all peers tried for block download process`, `retrieved hash chain is invalid`, and `block cross-check failed` drop the selected peer; `pending items in queue` does not. Other failures only log (`protocol/downloader/downloader.go:55-72,227-249`).

> **MUST REPLICATE THE BUG — ancestor-found condition is inverted.** After scanning for a local hash, the function returns immediately when `hash.IsZero()` is true, with the log claiming a common ancestor. If no hash matched, zero is returned as the ancestor instead of entering binary search; if a real match was found, it enters binary search (`protocol/downloader/downloader.go:388-431`).

> **MUST REPLICATE THE BUG — block placement trusts transmitted height.** A returned object is matched to a requested hash, but its cache index comes from its transmitted Momentum.Height, not the requested hash's scheduled position. Full chain insertion must catch any inconsistency (`protocol/downloader/queue.go:316-370`).

## Nondeterminism inventory

- `crypto/rand` controls node key generation (when generated), discovery signatures, ECIES, handshake ephemeral keys, and nonces. Tests must inject deterministic readers/keys or assert decryptable structure rather than a universal ciphertext (`p2p/rlpx.go:19-40,284-305,390-401`; `p2p/discover/udp.go:444-463`).
- `time.Now` controls deadlines, discovery expiration, bonding/database eviction, ping cadence, fetch selection, and sync timers. These values never enter block hashes (`p2p/discover/udp.go:51-58,261-299`; `protocol/fetcher/fetcher.go:216-318`; `protocol/sync.go:119-153`).
- Go map iteration selects propagation peers, tx-sync peers, hash-request map order, timeout order, and some downloader peer ordering. Do not sort where interoperability tests expect one of the legacy schedules; do sort/assert chain output at the validation boundary (`protocol/handler.go:429-459`; `protocol/sync.go:81-93`; `protocol/downloader/queue.go:229-313`).
- `math/rand` chooses an announcement source and initial tx-sync peer. No explicit seeding exists in these packages, so process-global seed behavior applies (`protocol/fetcher/fetcher.go:23-24,284-315`; `protocol/sync.go:19-20,81-93`).
- `float64 sqrt` chooses only a peer count and `float32` priorities schedule downloads; neither numeric result enters ledger data (`protocol/handler.go:435-443`; `protocol/downloader/queue.go:146-171`).

## OPEN QUESTIONS

> **OPEN QUESTION — modern peer compatibility.** This source implements only the legacy fixed 307/210-byte auth exchange and an old go-ethereum RLP/ECIES dependency. A conformance peer must be tested against the exact dependency versions in `go.sum`; accepting EIP-8 in addition is harmless only if the legacy emitted form and all rejection behavior above remain available.

> **OPEN QUESTION — mainnet capture vectors.** The repository contains no authenticated packet capture tying a specific encrypted RLPx frame to mainnet static keys/nonces. Conformance therefore needs a controlled Go-to-Rust loopback capture with injected deterministic randomness, plus public mainnet block object vectors independent of transport encryption.
