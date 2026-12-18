#!/bin/sh
# End-to-end refusals of the app-keys rule on a TEST sign-in service (P82). Run as root on the host.
#
#   smoke.sh <server container> <profile.json> <sign-in flow slug>
#
# Inside the server container (which has requests and cryptography): makes throwaway accounts (smoke_device.py),
# creates an invitation through the API as an issuing account, tries to enroll a self-made key, and tries to sign in
# with an app-AAGUID key made outside the app's flow and with a Google Password Manager key. Every account, key,
# token and file it made is removed at the end. Prints SMOKE lines only.
set -eu
container=$1 profile=$2 signin_flow=$3
docker=${DOCKER:-docker}
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
work=/tmp/app-keys-smoke
base=$($docker exec "$container" printenv AUTHENTIK_WEB__BASE_URL)
case $base in https://test*) ;; *) echo "only on a test sign-in service" >&2; exit 2 ;; esac
$docker exec -u 0 "$container" sh -c "rm -rf $work && mkdir -p $work && chmod 700 $work"
for f in smoke_flows.py testvectors.py smoke_device.py; do $docker cp "$here/$f" "$container:$work/$f" >/dev/null; done
$docker exec -u 0 "$container" sh -c "chmod -R a+rX $work && chmod 1777 $work"
py() { $docker exec "$container" python "$work/smoke_flows.py" "$@"; }
shell() { $docker exec -i -e APP_KEYS_PROFILE="$(cat "$profile")" "$@" "$container" ak shell <"$here/smoke_device.py" 2>&1 \
    | grep -E '^SMOKE' || true; }
cleanup() { shell -e SMOKE_MODE=teardown >/dev/null; $docker exec -u 0 "$container" rm -rf "$work"; }
trap cleanup EXIT
status=0
for aaguid in 3afe8bda-553a-4a9d-bf07-f7a98be90bd6 ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4; do
    keys=$(py key --key-file "$work/key.pem")
    credential=$(printf '%s\n' "$keys" | sed -n 's/^KEY credential_id //p')
    public=$(printf '%s\n' "$keys" | sed -n 's/^KEY public_key //p')
    ready=$(shell -e SMOKE_MODE=setup -e SMOKE_AAGUID="$aaguid" -e SMOKE_CREDENTIAL_ID="$credential" -e SMOKE_PUBLIC_KEY="$public")
    printf '%s\n' "$ready" | grep -v '^SMOKE uid'
    uid=$(printf '%s\n' "$ready" | sed -n 's/^SMOKE uid //p')
    if [ "$aaguid" = 3afe8bda-553a-4a9d-bf07-f7a98be90bd6 ]; then
        py invite --base "$base" --token-file /tmp/app-keys-smoke-token --itoken-file "$work/itoken" \
            --username app-keys-smoke@example.invalid || status=1
        py enroll --base "$base" --itoken-file "$work/itoken" || status=1
        py devices --base "$base" --token-file /tmp/app-keys-smoke-token --username app-keys-smoke@example.invalid             || status=1
        py command --base "$base" --token-file /tmp/app-keys-smoke-token --username app-keys-smoke@example.invalid || status=1
        # A connection lost for good after step 2, then a new invitation: the half-enrolled key goes.
        py invite --base "$base" --token-file /tmp/app-keys-smoke-token --itoken-file "$work/itoken"             --username app-keys-smoke@example.invalid || status=1
        py abandon --base "$base" --itoken-file "$work/itoken" --token-file /tmp/app-keys-smoke-token             --username app-keys-smoke@example.invalid --leftover-file "$work/leftover" || status=1
        py invite --base "$base" --token-file /tmp/app-keys-smoke-token --itoken-file "$work/itoken"             --username app-keys-smoke@example.invalid || status=1
        py enroll --base "$base" --itoken-file "$work/itoken" || status=1
        py gone --base "$base" --token-file /tmp/app-keys-smoke-token --username app-keys-smoke@example.invalid             --leftover-file "$work/leftover" || status=1
        echo "SMOKE INFO sign-in with an app-AAGUID key made outside the app's flow:"
    else
        echo "SMOKE INFO sign-in with a Google Password Manager key:"
    fi
    if [ "$aaguid" = 3afe8bda-553a-4a9d-bf07-f7a98be90bd6 ]; then
        # K16c: an ERP Mobile key's userHandle, when sent, must be the person's user id; with another the passkey step
        # is left out and the sign-in gate refuses; with none (accepted since 18 December 2026, authentik's own page
        # sends null) or the right one, the sign-in gate refuses this unenrolled key.
        n=1
        for handle in "" not-this-person "$uid"; do
            py signin --base "$base" --flow "$signin_flow" --username app-keys-smoke@example.invalid \
                --key-file "$work/key.pem" --credential-id "$credential" --user-handle "$handle" --counter $n || status=1
            code=$(shell -e SMOKE_MODE=lastcode | sed -n 's/^SMOKE CODE //p')
            case "$handle" in
                "") want="signin not-enrolled; signin no-passkey"; label="none" ;;
                not-this-person) want="signin no-passkey; handle user-handle"; label="another person's" ;;
                *) want="signin not-enrolled; signin no-passkey"; label="the person's user id" ;;
            esac
            if [ "$code" = "$want" ]; then echo "SMOKE PASS userHandle $label: the decision is $code"
            else echo "SMOKE FAIL userHandle $label: the decision is $code, expected $want"; status=1; fi
            n=$((n + 1))
        done
    else
        py signin --base "$base" --flow "$signin_flow" --username app-keys-smoke@example.invalid \
            --key-file "$work/key.pem" --credential-id "$credential" || status=1
    fi
done
exit $status
