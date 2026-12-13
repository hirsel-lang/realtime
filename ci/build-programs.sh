#!/bin/bash
# Builds the two program members from this checkout with the Hirsel in $HIRSEL (default: hirsel
# on PATH) for the target triple in $1.
set -euo pipefail

HIRSEL=${HIRSEL:-hirsel}
target=$1
RUNNER_TEMP=${RUNNER_TEMP:-$(mktemp -d)}
# Each program member is built with the grants its launcher bakes (webtransport/browser/run.py,
# webrtc_sfu/service/run.py); neither package declares program grants of its own.
loopback_udp='UdpBind 127.0.0.1/32 0-65535;UdpSend 127.0.0.1/32 1-65535'
"$HIRSEL" build webtransport/browser --frozen --target "$target" -o "$RUNNER_TEMP/webtransport-browser" \
    --grant Random --grant Clock --grant Stdout --grant "Net=$loopback_udp"
mkdir -p "$RUNNER_TEMP/web"
"$HIRSEL" build webrtc_sfu/service --frozen --target "$target" -o "$RUNNER_TEMP/webrtc_sfu-service" \
    --grant "ReadOnlyDir=$RUNNER_TEMP/web" --grant Tasks --grant Clock --grant Random --grant Telemetry --grant Stdout --grant Stderr \
    --grant "Net=Listen 127.0.0.1/32 0-65535;$loopback_udp;Connect 127.0.0.1/32 1-65535"
