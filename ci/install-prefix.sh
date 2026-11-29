#!/bin/bash
set -euo pipefail

target=$1
digest=$2
if [[ -z $HIRSEL_VERSION || -z $digest ]]; then
    echo "laws.yml does not pin a Hirsel release for $target yet" >&2
    exit 2
fi
archive="hirsel-$HIRSEL_VERSION-$target.tar.gz"
prefix="$RUNNER_TEMP/hirsel"

cd "$RUNNER_TEMP"
curl --proto '=https' --tlsv1.2 -fsSL \
    "https://github.com/hirsel-lang/hirsel/releases/download/$HIRSEL_VERSION/$archive" -o "$archive"
printf '%s  %s\n' "$digest" "$archive" | shasum -a 256 -c -
mkdir "$prefix"
tar -xzf "$archive" -C "$prefix"
rm "$archive"
test -x "$prefix/hirsel"
printf 'HIRSEL=%s\n' "$prefix/hirsel" >> "$GITHUB_ENV"
printf '%s\n' "$prefix" "$prefix/bin" >> "$GITHUB_PATH"
