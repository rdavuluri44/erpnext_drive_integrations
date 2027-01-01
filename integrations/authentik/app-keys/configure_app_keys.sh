#!/bin/sh
# App keys (P82) on one authentik instance: see configure_app_keys.py and README.md. Run as root on the host.
#
#   configure_app_keys.sh <server container> <profile.json> check
#   configure_app_keys.sh <server container> <profile.json> apply <backup dir>
#   configure_app_keys.sh <server container> <profile.json> rollback <before file>
#   configure_app_keys.sh <server container> <profile.json> native-test
#   configure_app_keys.sh <server container> <profile.json> inspect <username>
#
# apply first saves a full dump of flows, bindings, policies and passkey stages, then the before-state of what it
# changes, both root-only in <backup dir> (app-keys-dump-<time>.json, app-keys-before-<time>.json). Nothing is
# printed except names, counts and results. native-test runs test_native.py, which rolls everything back.
set -eu
umask 077
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
container=$1 profile=$2 mode=$3
docker=${DOCKER:-docker}
source_b64=$(base64 -w0 "$here/app_keys.py")
run() {
    run_mode=$1 script=$2; shift 2
    $docker exec -i -e APP_KEYS_MODE="$run_mode" -e APP_KEYS_PROFILE="$(cat "$profile")" \
        -e APP_KEYS_SOURCE_B64="$source_b64" "$@" "$container" ak shell <"$here/$script" 2>&1
}
case $mode in
check)
    run check configure_app_keys.py | grep -E '^(R |APP_KEYS_ERROR)' ;;
apply)
    dir=${4:?backup dir}; stamp=$(date -u +%Y%m%dT%H%M%SZ)
    mkdir -p "$dir"
    run dump configure_app_keys.py | sed -n 's/^DUMP//p' >"$dir/app-keys-dump-$stamp.json"
    [ -s "$dir/app-keys-dump-$stamp.json" ] || { echo 'the dump failed; nothing was changed' >&2; exit 1; }
    out=$(run apply configure_app_keys.py) || true
    if printf '%s\n' "$out" | grep '^APP_KEYS_ERROR' >&2; then exit 1; fi
    printf '%s\n' "$out" | sed -n 's/^BEFORE//p' >"$dir/app-keys-before-$stamp.json"
    [ -s "$dir/app-keys-before-$stamp.json" ] || { echo 'apply did not confirm; check the instance' >&2
        printf '%s\n' "$out" | grep -vE '^(\{|BEFORE)' | tail -5 >&2; exit 1; }
    echo "R dump $dir/app-keys-dump-$stamp.json"
    echo "R before $dir/app-keys-before-$stamp.json"
    printf '%s\n' "$out" | grep '^R ' ;;
rollback)
    file=${4:?before file}
    $docker cp "$file" "$container:/tmp/app-keys-before.json" >/dev/null
    $docker exec -u 0 "$container" chmod 644 /tmp/app-keys-before.json
    out=$(run rollback configure_app_keys.py -e APP_KEYS_BEFORE=/tmp/app-keys-before.json) || true
    $docker exec -u 0 "$container" rm -f /tmp/app-keys-before.json
    printf '%s\n' "$out" | grep -E '^(R |APP_KEYS_ERROR)' ;;
inspect)
    run inspect configure_app_keys.py -e APP_KEYS_USER="${4:?username}" | grep -E '^(R |APP_KEYS_ERROR)' ;;
native-test)
    run native-test test_native.py -e APP_KEYS_TESTVECTORS_B64="$(base64 -w0 "$here/testvectors.py")" | grep -E '^T ' ;;
*) echo "unknown mode $mode" >&2; exit 2 ;;
esac
