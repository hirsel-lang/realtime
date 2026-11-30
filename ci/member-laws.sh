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
    "$HIRSEL" laws check "$member" --frozen
    "$HIRSEL" test "$member" --frozen --target "$target" --rerun --test-timeout 300 || status=1
done
for program in webtransport/browser webrtc_sfu/service; do
    "$HIRSEL" build "$program" --frozen --target "$target" -o "$RUNNER_TEMP/${program//\//-}"
done
exit "$status"
