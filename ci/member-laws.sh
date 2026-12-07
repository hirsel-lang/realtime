#!/bin/bash
# Runs library and service laws from this checkout against the installed Hirsel prefix in
# $HIRSEL. Linux runs these laws through hirsel-lang/.github package-laws.yml.
set -euo pipefail

target=$1
members=(
    media_bits media_container rtp srtp sframe dtls stun_ice turn
    webtransport moq rtp_jitter webrtc_sfu media_record replay_receive_laws webrtc_sfu/service
)
status=0
for member in "${members[@]}"; do
    "$HIRSEL" fetch "$member" --locked
    "$HIRSEL" test "$member" --frozen --target "$target" --rerun --test-timeout 300 || status=1
done
exit "$status"
