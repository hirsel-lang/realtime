#!/bin/bash
# Runs library and service laws from this checkout against the installed Hirsel prefix in
# $HIRSEL, then builds the two program members.
set -euo pipefail

target=$1
members=(
    media_bits media_container rtp srtp sframe dtls stun_ice turn quic
    webtransport moq rtp_jitter webrtc_sfu media_record webrtc_sfu/service
)
status=0
for member in "${members[@]}"; do
    "$HIRSEL" fetch "$member" --locked
    "$HIRSEL" test "$member" --frozen --target "$target" --rerun --test-timeout 300 || status=1
done
# Each program member is built with the grants its launcher bakes (webtransport/browser/run.py,
# webrtc_sfu/service/run.py); neither package declares program grants of its own.
loopback_udp='UdpBind 127.0.0.1/32 0-65535;UdpSend 127.0.0.1/32 1-65535'
"$HIRSEL" build webtransport/browser --frozen --target "$target" -o "$RUNNER_TEMP/webtransport-browser" \
    --grant Random --grant Clock --grant Stdout --grant "Net=$loopback_udp"
mkdir -p "$RUNNER_TEMP/web"
"$HIRSEL" build webrtc_sfu/service --frozen --target "$target" -o "$RUNNER_TEMP/webrtc_sfu-service" \
    --grant "ReadOnlyDir=$RUNNER_TEMP/web" --grant Tasks --grant Clock --grant Random --grant Telemetry --grant Stdout \
    --grant "Net=Listen 127.0.0.1/32 0-65535;$loopback_udp;Connect 127.0.0.1/32 1-65535"
exit "$status"
