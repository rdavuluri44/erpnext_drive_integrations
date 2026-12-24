#!/bin/sh
# Approve a thin-client stick that waits for an administrator (owner, 7 December 2026; P194): a stick started in
# another PC, or one whose time on the private network ran out, shows "This stick needs an administrator's approval"
# and a code. Run on the Headscale host:
#
#   approve-thinclient.sh 'L0UD CCUT yW71 Tak7 QcHw 44TZ'
#   approve-thinclient.sh 'L0UD CCUT yW71 Tak7 QcHw 44TZ ABCD EF'   (P366: a PC with a TPM; its last six are the TPM's)
#
# It registers the waiting request under the service user and gives the node the thin-client tag, so the policy
# treats it as a thin client. Then delete the stick's old node (the SOP says how). Prints node ids only.
# Settings (environment): HEADSCALE_CONTAINER (default headscale-trial-headscale-1), HEADSCALE_THINCLIENT_USER
# (the service user the tagged keys belong to, default admin). The admin screen for this comes with P196.
set -eu
code=$(printf '%s' "${1:-}" | tr -d ' ')
case "$code" in
  hskey-authreq-*) code=${code#hskey-authreq-} ;;
esac
case "$code" in
  ''|*[!A-Za-z0-9_-]*) echo "usage: approve-thinclient.sh CODE (the code the stick shows)" >&2; exit 2 ;;
esac
container=${HEADSCALE_CONTAINER:-headscale-trial-headscale-1}
user=${HEADSCALE_THINCLIENT_USER:-admin}
hs() { docker exec "$container" headscale "$@"; }
# P366: a PC with a TPM 2.0 shows six more characters at the end (its TPM's code). The control server knows only its
# own part, so a code it does not know is tried once more without those six.
if ! out=$(hs auth register --auth-id "hskey-authreq-$code" --user "$user" -o json); then
  [ "${#code}" -gt 6 ] || exit 1
  short=$(printf '%s' "$code" | sed 's/......$//')
  out=$(hs auth register --auth-id "hskey-authreq-$short" --user "$user" -o json)
fi
id=$(printf '%s' "$out" | python3 -c '
import json, sys
d = json.load(sys.stdin) or {}
node = d.get("node", d) if isinstance(d, dict) else {}
print(node.get("id", ""), "-" if not node.get("tags") else "tagged", node.get("name") or node.get("given_name") or "")')
name=${id#* }; id=${id%% *}; tagged=${name%% *}; name=${name#* }
[ -n "$id" ] || { echo "the approved node was not found" >&2; exit 1; }
# P198: a Windows client's code never makes a thin client; an administrator approves it in the ERP.
case "$name" in
  wc-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f])
    if [ "$tagged" = tagged ]; then hs nodes expire -i "$id" > /dev/null; else hs nodes delete -i "$id" --force > /dev/null; fi
    echo "refused: this is a Windows client, not a thin client; nothing was approved" >&2; exit 1 ;;
esac
hs nodes tag -i "$id" -t tag:thinclient > /dev/null
echo "approved: node $id is now tag:thinclient; delete the stick's old node (headscale nodes list)"
