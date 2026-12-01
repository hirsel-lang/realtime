#!/bin/bash
set -euo pipefail

target=$1
digest=$2
fixtures_digest=$3
if [[ -z $HIRSEL_VERSION || -z $digest || -z $fixtures_digest ]]; then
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

# The fixture companion: the compiler-owned suites, runner and corpus paired with this prefix.
companion="hirsel-fixtures-$HIRSEL_VERSION-$target.tar.gz"
curl --proto '=https' --tlsv1.2 -fsSL \
    "https://github.com/hirsel-lang/hirsel/releases/download/$HIRSEL_VERSION/$companion" -o "$companion"
printf '%s  %s\n' "$fixtures_digest" "$companion" | shasum -a 256 -c -
mkdir "$RUNNER_TEMP/hirsel-fixtures"
tar -xzf "$companion" -C "$RUNNER_TEMP/hirsel-fixtures"
rm "$companion"
fixtures=$(find "$RUNNER_TEMP/hirsel-fixtures" -name hirsel-fixtures -type f -perm -u+x | head -n 1)
test -n "$fixtures"
printf 'HIRSEL=%s\n' "$prefix/hirsel" >> "$GITHUB_ENV"
printf 'HIRSEL_FIXTURES=%s\n' "$fixtures" >> "$GITHUB_ENV"
printf '%s\n' "$prefix" "$prefix/bin" >> "$GITHUB_PATH"
