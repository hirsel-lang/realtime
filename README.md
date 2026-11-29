# Realtime

Hirsel libraries for real-time media transport: RTP, SRTP, SFrame, DTLS, ICE, TURN, QUIC,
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
| [hirsel.ai/quic](quic/) | QUIC v1 transport with TLS 1.3 |
| [hirsel.ai/webtransport](webtransport/) | WebTransport over HTTP/3 |
| [hirsel.ai/moq](moq/) | Media over QUIC transport |
| [hirsel.ai/rtp_jitter](rtp_jitter/) | Jitter buffers and sender-report clock sync |
| [hirsel.ai/webrtc_sfu](webrtc_sfu/) | WebRTC selective forwarding unit |
| [hirsel.ai/media_record](media_record/) | Recording SFU rooms to media files |

The workspace also holds the WebTransport browser echo
([`webtransport/browser`](webtransport/browser/)) and the SFU service
([`webrtc_sfu/service`](webrtc_sfu/service/)).

Each package binds `std`, and the SFU binds `store`, `runner` and `lease_directory`, from the
installed Hirsel toolchain.

```sh
hirsel fetch rtp --locked
hirsel test rtp --frozen --exact hirsel.ai/rtp@1/laws/bounded_views
```

See [third-party notices](NOTICES.md).

### SFU endpoints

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
The room page uses its own origin
for signaling. The builder's `--net-grant` supplies the deployment's listen,
connect, UDP bind and send authorities.
