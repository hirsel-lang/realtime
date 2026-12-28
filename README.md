# Realtime

Hirsel libraries for real-time media transport: RTP, SRTP, SFrame, DTLS, ICE, TURN,
WebTransport, MoQ and a WebRTC selective forwarding unit.

| Package | Purpose |
| --- | --- |
| [hirsel.ai/media_bits](media_bits/) | Codec bitstream parsing shared by the media packages |
| [hirsel.ai/media_container](media_container/) | MP4, WebM and Ogg reading and writing |
| [hirsel.ai/rtp](rtp/) | RTP and RTCP packets, sequence numbers and congestion feedback |
| [hirsel.ai/srtp](srtp/) | SRTP and SRTCP protection |
| [hirsel.ai/sframe](sframe/) | SFrame end-to-end media encryption |
| [hirsel.ai/dtls](dtls/) | DTLS 1.2 with the DTLS-SRTP key exporter |
| [hirsel.ai/stun_ice](stun_ice/) | STUN messages and ICE connectivity checks |
| [hirsel.ai/turn](turn/) | TURN client and relay |
| [hirsel.ai/webtransport](webtransport/) | WebTransport over HTTP/3 |
| [hirsel.ai/moq](moq/) | Media over QUIC transport |
| [hirsel.ai/rtp_jitter](rtp_jitter/) | Jitter buffers and sender-report clock sync |
| [hirsel.ai/webrtc_sfu](webrtc_sfu/) | WebRTC selective forwarding unit |
| [hirsel.ai/media_record](media_record/) | Recording SFU rooms to media files |

The workspace also holds the WebTransport browser echo
([`webtransport/browser`](webtransport/browser/)), the SFU service
([`webrtc_sfu/service`](webrtc_sfu/service/)) and the DTLS and TURN interop endpoints
([`dtls/interop`](dtls/interop/), [`turn/interop`](turn/interop/)).

Each package binds `std`, and the SFU binds `store`, `runner` and `lease_directory`, from the
installed Hirsel toolchain. WebTransport, MoQ and the SFU use the pinned
[QUIC transport](https://github.com/hirsel-lang/quic).

```sh
hirsel fetch rtp --locked
hirsel test rtp --frozen --exact hirsel.ai/rtp@1/laws/bounded_views
```

See [third-party notices](NOTICES.md).

### SFU endpoints

Build the SFU service with a Hirsel toolchain that provides Runner's pre-upgrade HTTP responder,
such as [Hirsel `95a8110d`](https://github.com/hirsel-lang/hirsel/commit/95a8110da8be0e20a518fe0042c59d3ff46d47a7).

From the checkout, with Node installed, build the service and its page into `/tmp/sfu`:

```sh
mkdir -p /tmp/sfu/web/dist /tmp/sfu/generated
hirsel build webrtc_sfu/service -o /tmp/sfu/sfu --grant ReadOnlyDir=/tmp/sfu/web \
    --grant Tasks --grant Clock --grant Random --grant Telemetry --grant Stdout --grant Stderr \
    --grant 'Net=Listen 127.0.0.1/32 0-65535;UdpBind 127.0.0.1/32 0-65535;UdpSend 127.0.0.1/32 1-65535;Connect 127.0.0.1/32 1-65535'
(cd /tmp/sfu && hirsel sdk ts sfu -o generated/place --set place.n_place=1048576)
cp webrtc_sfu/service/index.html /tmp/sfu/web/dist/
npx esbuild@0.25.12 webrtc_sfu/service/page.ts --bundle --format=esm \
    --alias:generated=/tmp/sfu/generated --outfile=/tmp/sfu/web/dist/client.js
/tmp/sfu/sfu --listen 127.0.0.1:7800 --origin http://127.0.0.1:7800 --relay-allocations 16 \
    --rooms 1 --participants 17 --unit-bytes 268435456 --down-tracks 12
```

It prints `listening 7800` once the page is served.
`node webrtc_sfu/service/n1.mjs --sfu /tmp/sfu/sfu` runs the browser checks against that build.

`--media IP:PORT` binds the first media unit. Each further unit binds the next UDP
port. `--turn IP:PORT` binds TURN's UDP listener and sets the interface for its
allocation sockets. A wildcard TURN bind uses the local media interface for its
allocation sockets. TURN/TCP listens on the same address and port unless
`--turn-tcp-bind IP` selects a different local interface.

Set `--media-advertise IP` for the media address in SDP and `--turn-advertise IP`
for the TURN URI in the room's private `Servers(uri, username, password)` message
and the address in TURN Allocate replies. Each defaults to its bind IP. The
service refuses an unspecified advertised IP. External routing must preserve
UDP ports. The co-located relay sends permitted traffic for the advertised media
ports directly to the bound media interface. Media units identify the relay's
bound allocation ports by their advertised addresses in ICE Binding replies.
The room page uses its own origin for signaling. Set `--origin` to the page's
serialized origin and repeat it to allow additional origins. Under SPEC-RULE-1128, the service narrows the Net it was built with after
parsing its flags and before it passes Net to the Room, TURN or media tasks.

- `--listen` allows TCP Listen and the Room's Connect to that port. A wildcard
  listener uses loopback as the dial address.
- `--media` and `--units` allow UDP binds on the consecutive media ports.
- `--turn` and `--relay-allocations` allow UDP binds on the TURN port and one
  following port per relay allocation. Allocation skips fixed media ports on
  the same interface. The service refuses a span that would run past 65535.
- `--turn-tcp-bind` allows TCP Listen on its IP at the TURN port. It defaults
  to the TURN bind IP.

A concrete IPv4 bind narrows to /32. A wildcard bind keeps /0 for the specified
ports. IPv4 UDP send authority stays limited by the parent grant and can cover
any nonzero peer port because remote ICE and TURN peers choose their addresses
and ports. An IPv6 `--turn` bind keeps IPv6 UDP send authority the same way. The service uses numeric endpoints and plain local Room signaling.

The rules come from one exported function, `webrtc_sfu.signal.narrow(endpoints, net)`, over
the `webrtc_sfu.signal.Endpoints` the service parses. An application that embeds the pool
and TURN entry points calls it with its own endpoints before any worker receives the Net,
so it and the service share one source of rules.

### Session policy (RTC-2)

`webrtc_sfu.sdp.Policy` decides what an answer may accept. `default_policy()` takes SHA-256
fingerprints and H.264 packetization mode 1, and rejects data-channel sections.

```
let mut policy = webrtc_sfu.sdp.default_policy()
policy.fingerprint_hashes[0] = Sha384
list.push(mut policy.fingerprint_hashes, Sha256)
list.push(mut policy.h264_modes, SingleNal)
policy.data_channel = Some(webrtc_sfu.sdp.Sctp(port: 5000, max_message_size: 65536))
```

- `fingerprint_hashes` lists `Sha256`, `Sha384` and `Sha512` in order of preference. The peer's
  certificate must match a fingerprint of the first listed hash that the peer also sent. A match
  on a later hash does not count.
- `h264_modes` lists `NonInterleaved` (mode 1) and `SingleNal` (mode 0, also meant by an absent
  `packetization-mode`). The SFU does not repacketize: it drops STAP-A and FU-A packets for a
  viewer that agreed only to mode 0 and counts them in `drops.format`. A room that admits such viewers
  should list `SingleNal` alone. Mode 2 is not supported.
- `data_channel` accepts one `UDP/DTLS/SCTP webrtc-datachannel` section. The library carries the
  SCTP packets and implements neither SCTP nor DCEP. A program that drives `peer.PeerSession` reads them with
  `peer.take_sctp` and sends with `peer.send_sctp`. The SFU's own pool and router have no SCTP
  endpoint and refuse a policy with `data_channel`.

### Subscription signaling (RTC-8, SPEC-RULE-1128)

`Subscribe(publication, target)` succeeds with one private
`Subscribed(publication, section, mid, epoch, source)`. The mandatory source
record carries the outbound primary SSRC, the RTX SSRC when negotiated, and
the SFU's **local SDP origin version**. The version refers to the SDP carrying
this MID and binding. With an unsignaled primary the receiver demultiplexes by
MID and takes the primary SSRC from this answer. If the acknowledgment arrives
first, the receiver waits until it has installed the corresponding remote
description before using the binding. A reused MID takes the new source.

`Unsubscribe(publication)` succeeds with one private
`Unsubscribed(publication, stop)` after all units apply the removal. The
subscriber's home unit snapshots the primary, RTX and FlexFEC send streams
before ending the down-track and canceling paced packets. For each stream
present, the stop names the SSRC and the inclusive highest sealed SRTP packet
index, or no index if it sealed no RTP. The index is the rollover counter
times 65536 plus the 16-bit RTP sequence number. It covers payload, repair and
padding on that SSRC. A receiver compares the authenticated packet's extended
index on the matching SSRC. Queued and in-flight datagrams may arrive later
within the bound. A collision retires the earlier SSRCs before assigning the
replacement set. The SFU never reuses a retired SSRC in the session.

A request for an absent subscription receives only
`Refused(NoPublication, ForUnsubscribe(publication))`, including after
`Unpublished`. A successful `Target(publication, target)` receives one private
`Targeted(publication)`. Subscribe, target and unsubscribe failures identify
their operation and publication in `Refused`. ICE candidates and
`EndOfCandidates` are notifications. An SDP `Answer` replies to an offer.
Identical retries of an initial offer share the in-flight build.

### Live negotiation (RTC-2, RTC-4 and RTC-8)

Either side can offer on the same live connection. A client can add a
`recvonly` transceiver when it needs another section. It sends a higher
client offer version and waits for the private `Answer` at that version before
subscribing. The answer has its own SFU SDP origin version. New publications
still require the admission's publish grant. Existing sections retain their
ordered MIDs, kinds, negotiated media mappings and association. Changing the
ICE credentials, fingerprint or TLS ID requires a new admission.

The home installs one agreement at a time. An outstanding server proposal wins
a collision. `Glare(offered)` names that proposal. The client rolls back,
answers the server and retries its own offer. A wrong-version or invalid
answer receives `Refused(code, ForAnswer(version))` and leaves the outstanding
proposal available for correction. An explicit `Refused(code, ForOffer(version))`
abandons the matching server proposal. The previous agreement and admission
stay live. Local SDP origin versions advance past abandoned offers.

Identical in-flight client retries share the operation. Replaying the most
recent accepted client version and identical SDP returns its original answer.
A stale version or conflicting bytes at the same version gets a correlated
refusal. The signaling codec requires all peers to use this wire shape.

The native signaling client uses Runner's state-typed Room membership with
`List[Bytes]` state and `Signal` messages. A membership gap suspends signaling
until the roster is recovered. Room state updates have no SFU signaling effect.
