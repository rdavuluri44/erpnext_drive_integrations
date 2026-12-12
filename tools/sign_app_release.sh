#!/usr/bin/env bash
# Sign a phone app release with the owner's key (P228). Runs in bash: Git Bash on Windows, or Linux and macOS.
#
# The unsigned release comes from the private release build (a CI run that built a public main commit) or, for the
# offline self-test, from a folder. Each holds `release.json` ({"commit", "apk", "sha256", "version"}) and the APK.
# The script refuses a file whose SHA-256 differs from release.json, a commit that is not on the public main (unless
# --not-a-release), and a missing tool. The key comes from Bitwarden (--bitwarden ITEM) or a keystore file
# (--keystore FILE); its password is read from Bitwarden, from APP_SIGNING_PASSWORD, or asked without echo. The
# password is handed to apksigner through the environment only and is never printed; a keystore taken from Bitwarden
# lives in a private temporary folder that is deleted on every exit.
#
#   tools/sign_app_release.sh --run RUN_ID --repo OWNER/PRIVATE_REPO --bitwarden "App release signing key"
#   tools/sign_app_release.sh --dir FOLDER --keystore FILE --alias release [--not-a-release]
#
# Prints the signer certificate's SHA-256 (public) and the signed file's SHA-256 (for the download page, SOP
# app-release.md). Tools: gh (for --run and the main check), apksigner and zipalign from the Android build-tools
# (ANDROID_BUILD_TOOLS or PATH), bw for --bitwarden.
set -euo pipefail
umask 077

MAIN_REPO="${APP_MAIN_REPO:-rdavuluri44/erpnext_drive_integrations}"
run= repo= dir= keystore= alias_name= item= not_release=0 out=
die() { echo "REFUSED: $*" >&2; exit 2; }
usage() { sed -n '2,20p' "$0" >&2; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --run) run="${2:-}"; shift 2 ;;
    --repo) repo="${2:-}"; shift 2 ;;
    --dir) dir="${2:-}"; shift 2 ;;
    --keystore) keystore="${2:-}"; shift 2 ;;
    --alias) alias_name="${2:-}"; shift 2 ;;
    --bitwarden) item="${2:-}"; shift 2 ;;
    --out) out="${2:-}"; shift 2 ;;
    --not-a-release) not_release=1; shift ;;
    -h|--help) usage ;;
    *) die "unknown argument $1" ;;
  esac
done
[ -n "$run" ] || [ -n "$dir" ] || usage
[ -n "$run" ] && [ -n "$dir" ] && die "give --run or --dir, not both"
[ -n "$run" ] && [ -z "$repo" ] && repo="${APP_RELEASE_REPO:-}"
[ -n "$run" ] && [ -z "$repo" ] && die "--run needs --repo (or APP_RELEASE_REPO): the private repository that built it"
[ -n "$keystore" ] || [ -n "$item" ] || die "give --bitwarden ITEM or --keystore FILE"
[ -n "$keystore" ] && [ -n "$item" ] && die "give --bitwarden or --keystore, not both"

tool() {
  local name="$1" dir found=
  for dir in "${ANDROID_BUILD_TOOLS:-}" ""; do
    for cand in "$name" "$name.exe" "$name.bat"; do
      if [ -n "$dir" ]; then [ -f "$dir/$cand" ] && { found="$dir/$cand"; break 2; }
      else found="$(command -v "$cand" 2>/dev/null || true)"; [ -n "$found" ] && break 2; fi
    done
  done
  [ -n "$found" ] || die "$name is missing: install a JDK 17 and the Android SDK build-tools, then set ANDROID_BUILD_TOOLS to the build-tools folder"
  printf '%s' "$found"
}
PY="$(command -v python3 || command -v python || true)"; [ -n "$PY" ] || die "python is missing"
ZIPALIGN="$(tool zipalign)"; APKSIGNER="$(tool apksigner)"
command -v sha256sum >/dev/null || die "sha256sum is missing"
[ -n "$run" ] || [ "$not_release" = 1 ] || command -v gh >/dev/null || die "gh (GitHub CLI) is missing"
[ -z "$item" ] || command -v bw >/dev/null || die "bw (Bitwarden CLI) is missing; or give --keystore FILE"

work="$(mktemp -d)"
cleanup() { unset APP_SIGNING_PASSWORD BW_ITEM_JSON; rm -rf "$work"; }
trap cleanup EXIT INT TERM

# 1. The unsigned release and its record.
if [ -n "$run" ]; then
  gh run download "$run" -R "$repo" -D "$work/in" >/dev/null || die "could not download run $run from $repo"
  src="$(dirname "$(find "$work/in" -name release.json | head -1)")"
else
  src="$dir"
fi
[ -f "$src/release.json" ] || die "release.json not found"
field() { "$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$src/release.json" "$1"; }
commit="$(field commit)"; apk_name="$(field apk)"; want="$(field sha256)"; version="$(field version)"
case "$apk_name" in */*|..*) die "release.json names a path, not a file" ;; esac
apk="$src/$apk_name"
[ -f "$apk" ] || die "the APK named in release.json is missing"
printf '%s' "$commit" | grep -Eq '^[0-9a-f]{40}$' || die "release.json's commit is not a full commit id"
have="$(sha256sum < "$apk" | cut -c1-64)"
[ "$have" = "$want" ] || die "the APK's SHA-256 is not the one recorded by its build"

# 2. Built from the public main.
if [ "$not_release" = 1 ]; then
  echo "Not a release (--not-a-release): the main check is skipped and the file is named NOT-A-RELEASE."
else
  [ "$(field production)" = True ] || die "this build was made with neutral test values (production: false), not as a release"
  status="$(gh api "repos/$MAIN_REPO/compare/$commit...main" --jq .status 2>/dev/null || true)"
  case "$status" in ahead|identical) ;; *) die "commit $commit is not on $MAIN_REPO main (compare: ${status:-unknown})" ;; esac
  case "$version" in *-test*) die "version $version is a test build; a release is built with -PerpProduction=true" ;; esac
fi

# 3. The key, for this run only.
if [ -n "$item" ]; then
  [ -n "${BW_SESSION:-}" ] || die "unlock Bitwarden first: export BW_SESSION=\"\$(bw unlock --raw)\""
  BW_ITEM_JSON="$(bw get item "$item")" || die "Bitwarden item not found"
  item_id="$(printf '%s' "$BW_ITEM_JSON" | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
  attachment="$(printf '%s' "$BW_ITEM_JSON" | "$PY" -c 'import json,sys; a=[x["fileName"] for x in json.load(sys.stdin).get("attachments") or [] if x["fileName"].endswith((".jks",".keystore",".p12"))]; print(a[0] if len(a)==1 else "")')"
  [ -n "$attachment" ] || die "the Bitwarden item needs exactly one keystore attachment (.jks, .keystore or .p12)"
  keystore="$work/release-key"
  bw get attachment "$attachment" --itemid "$item_id" --output "$keystore" >/dev/null || die "could not read the keystore attachment"
  [ -n "$alias_name" ] || alias_name="$(printf '%s' "$BW_ITEM_JSON" | "$PY" -c 'import json,sys; f=[x["value"] for x in json.load(sys.stdin).get("fields") or [] if x.get("name")=="alias"]; print(f[0] if f else "")')"
  APP_SIGNING_PASSWORD="$(printf '%s' "$BW_ITEM_JSON" | "$PY" -c 'import json,sys; print((json.load(sys.stdin).get("login") or {}).get("password") or "")')"
  unset BW_ITEM_JSON
  [ -n "$APP_SIGNING_PASSWORD" ] || die "the Bitwarden item has no password"
else
  [ -f "$keystore" ] || die "keystore file not found"
  if [ -z "${APP_SIGNING_PASSWORD:-}" ]; then
    read -r -s -p "Keystore password: " APP_SIGNING_PASSWORD; echo
  fi
fi
[ -n "$alias_name" ] || die "give --alias (or an \"alias\" field on the Bitwarden item)"
export APP_SIGNING_PASSWORD

# 4. Align, sign (schemes v2 and v3 allowed; apksigner picks what the minimum Android needs), verify.
short="${commit:0:8}"
name="app-$version-$short-signed.apk"; [ "$not_release" = 1 ] && name="app-$version-$short-NOT-A-RELEASE-signed.apk"
[ -n "$out" ] || out="$(pwd)"
signed="$out/$name"
[ ! -e "$signed" ] || die "$signed exists already"
"$ZIPALIGN" -f -p 4 "$apk" "$work/aligned.apk" || die "zipalign failed"
"$APKSIGNER" sign --ks "$keystore" --ks-key-alias "$alias_name" --ks-pass env:APP_SIGNING_PASSWORD \
  --key-pass env:APP_SIGNING_PASSWORD --v1-signing-enabled false --v2-signing-enabled true --v3-signing-enabled true \
  --out "$work/signed.apk" "$work/aligned.apk" >/dev/null 2>&1 || die "apksigner could not sign (wrong password or alias?)"
unset APP_SIGNING_PASSWORD
certs="$("$APKSIGNER" verify --verbose --print-certs "$work/signed.apk" 2>&1)" || die "apksigner does not accept the signed file"
digest="$(printf '%s\n' "$certs" | sed -n 's/^Signer #1 certificate SHA-256 digest: //p' | head -1)"
signers="$(printf '%s\n' "$certs" | grep -c '^Signer #[0-9]* certificate SHA-256 digest:' || true)"
[ "$signers" = 1 ] || die "the signed file has $signers signers, not exactly one"
# Android 9 and later (the app's minimum) read scheme v3; apksigner adds v2 only for older phones.
printf '%s\n' "$certs" | grep -Eq '^Verified using v[23] scheme \(APK Signature Scheme v[23]\): true' || die "no v2 or v3 signature"
printf '%s\n' "$certs" | grep -q '^Number of signers: 1' || die "apksigner does not report exactly one signer"
cp "$work/signed.apk" "$signed"
echo "Signed:            $signed"
echo "Version:           $version (commit $commit)"
echo "Signer SHA-256:    $digest"
echo "File SHA-256:      $(sha256sum < "$signed" | cut -c1-64)"
