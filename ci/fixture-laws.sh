#!/bin/bash
# Runs the compiler-owned fixture suites (decoder replay and STUN binding vectors) shipped in the
# fixture companion at $HIRSEL_FIXTURES against this checkout's members, using the prefix in
# $HIRSEL. A suite member missing from this checkout is a red, not a skip.
set -euo pipefail

suites="$(dirname "$HIRSEL_FIXTURES")/suites.json"
work="${RUNNER_TEMP:-$(mktemp -d)}/fixtures"
status=0
while read -r suite member; do
    if [[ ! -f "$member/hirsel.hcfg" ]]; then
        echo "fixture-laws: $suite names $member, which this checkout does not contain" >&2
        status=1
        continue
    fi
    "$HIRSEL" fetch "$member" --locked
    "$HIRSEL_FIXTURES" run "$suite" --hirsel "$HIRSEL" --package "$member" --work "$work" || status=1
done < <(python3 -c 'import json,sys
for suite, inventory in json.load(open(sys.argv[1])).items():
    for member in inventory["members"]:
        print(suite, member)' "$suites")
exit "$status"
