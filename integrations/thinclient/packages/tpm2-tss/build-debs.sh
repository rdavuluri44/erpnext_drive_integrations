#!/bin/bash
# tpm2-tss 4.1.7 for the thin client's Debian 13 image, built by us (owner, 24 December 2026: Debian 13 ships 4.1.3,
# which has upstream advisories fixed in 4.1.4 and later; Debian has no fixed build for trixie).
#
#   ./build-debs.sh OUT_DIR       on a host with Docker (the build VM); builds in the thin client's pinned trixie
#                                 container, never on the host itself, and writes everything to OUT_DIR
#   BUILD_DEBS_APT_CACHE=DIR      optional: keep apt's downloaded packages in DIR between runs (apt checks each one
#                                 against the snapshot's index as usual)
#
# What it does, every step checked (the build stops on the first mismatch):
#   1. Debian's own packaging of 4.1.3-1.2, from the same Debian snapshot as the image (apt checks it against the
#      snapshot's signed Release file).
#   2. The upstream source of 4.1.7 from its signed git tag: the tag object and commit must be the pinned ones, and
#      the tag's signature must be by the pinned maintainer key (upstream-signing-key.asc in this folder; the
#      fingerprint is the one in upstream's MAINTAINERS.md). The orig tarball is made from that commit with
#      git archive, as Debian's own orig is GitHub's tag archive (debian/watch; its build runs ./bootstrap).
#   3. The signed release tarball too: its SHA-256 and its signature must be the pinned ones, and its src/ and
#      include/ must be the tag's, file for file.
#   4. Debian's 4.1.3-1.2 packaging unchanged on the 4.1.7 source, with one changelog entry (our version
#      4.1.7-0unformat1~deb13), as a source package (.dsc, .debian.tar.xz).
#   5. The binary packages built from that source package as an unprivileged user, with the package's own unit
#      tests (dh_auto_test, --enable-unit).
#   6. ABI: every library keeps its soname and every symbol Debian's 4.1.3-1.2 build exports (so tpm2-tools 5.7-1
#      and systemd keep working); the report is abi-check.txt.
#
# Written with AI assistance (Claude Code).
set -euo pipefail
IMAGE='debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0'  # build_in_container.sh
SNAPSHOT=20261221T000000Z            # the Debian snapshot the image is built from
UPSTREAM=4.1.7
TAG_OBJECT=801ded0054a91f9f6f29016fb35ec8283693e468
COMMIT=382aa4e3930382f31288aa299833565e351585fb
SIGNER=7A8F470DA9C8B2CACED1DBAAF1B152D9441A2563   # Juergen Repp, tpm2-tss maintainer (MAINTAINERS.md at 4.1.7)
RELEASE_SHA256=d54293e9dab7f6457783c229ed63737912cfed22443aa52534af3498a70f45c3
RELEASE_ASC_SHA256=def2c280c061962fb96e880f1d243bb131e8dfef05979b884c9fcbfb628a8d3a
DEBIAN=4.1.3-1.2
OURS=4.1.7-0unformat1~deb13
CHANGELOG_DATE='Thu, 24 Dec 2026 00:00:00 +0000'
REPO=https://github.com/tpm2-software/tpm2-tss

die() { echo "build-debs.sh: $*" >&2; exit 1; }
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)

if [ "${1:-}" != --inside ]; then
  [ $# = 1 ] || die "usage: build-debs.sh OUT_DIR"
  mkdir -p "$1"; out=$(readlink -f "$1")
  [ -z "$(ls -A "$out")" ] || die "$out is not empty"
  cache=()
  if [ -n "${BUILD_DEBS_APT_CACHE:-}" ]; then
    mkdir -p "$BUILD_DEBS_APT_CACHE"; cache=(-v "$(readlink -f "$BUILD_DEBS_APT_CACHE"):/var/cache/apt/archives")
  fi
  exec docker run --rm --network host -v "$here:/pkg:ro" -v "$out:/out" "${cache[@]}" "$IMAGE" bash /pkg/build-debs.sh --inside
fi

export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
out=/out
exec > >(tee "$out/build-debs.log") 2>&1
step() { echo "== $(date -u +%H:%M:%S) $*"; }

step "sources: Debian snapshot $SNAPSHOT"
S=http://snapshot.debian.org/archive
rm -f /etc/apt/sources.list.d/* /etc/apt/apt.conf.d/docker-clean
cat > /etc/apt/sources.list <<EOF
deb [check-valid-until=no] $S/debian/$SNAPSHOT trixie main
deb [check-valid-until=no] $S/debian/$SNAPSHOT trixie-updates main
deb [check-valid-until=no] $S/debian-security/$SNAPSHOT trixie-security main
deb-src [check-valid-until=no] $S/debian/$SNAPSHOT trixie main
EOF
apt-get -q update
apt-get -q install -y --no-install-recommends ca-certificates curl git gpg gpgv dpkg-dev build-essential fakeroot \
  binutils >/dev/null

w=/build; mkdir -p "$w/inputs"; cd "$w"
step "1. Debian's packaging $DEBIAN"
(cd inputs && apt-get source --download-only "tpm2-tss=$DEBIAN")
dpkg-source -x "inputs/tpm2-tss_$DEBIAN.dsc" "debian-$DEBIAN" >/dev/null

step "2. upstream $UPSTREAM from its signed tag"
gpg --batch --show-keys --with-colons /pkg/upstream-signing-key.asc | grep -q "^fpr:::::::::$SIGNER:" \
  || die "upstream-signing-key.asc is not the key $SIGNER"
gpg --batch --dearmor < /pkg/upstream-signing-key.asc > signer.gpg
verify() {  # verify SIGNATURE DATA: a good signature by the pinned key
  gpgv --status-fd 1 --keyring "$w/signer.gpg" "$1" "$2" 2>/dev/null | grep -q "VALIDSIG .*$SIGNER" \
    || die "$2: not signed by $SIGNER"
}
git init -q up
git -C up fetch -q --depth 1 "$REPO.git" "refs/tags/$UPSTREAM:refs/tags/$UPSTREAM"
[ "$(git -C up rev-parse "refs/tags/$UPSTREAM")" = "$TAG_OBJECT" ] || die "tag $UPSTREAM is not the tag object $TAG_OBJECT"
[ "$(git -C up rev-parse "$UPSTREAM^{commit}")" = "$COMMIT" ] || die "tag $UPSTREAM does not point to $COMMIT"
git -C up cat-file tag "$UPSTREAM" > tag.txt
sed '/^-----BEGIN PGP SIGNATURE-----$/,$d' tag.txt > tag.payload
sed -n '/^-----BEGIN PGP SIGNATURE-----$/,$p' tag.txt > tag.sig
verify tag.sig tag.payload
echo "tag $UPSTREAM ($TAG_OBJECT, commit $COMMIT): signed by $SIGNER"
git -C up archive --format=tar --prefix="tpm2-tss-$UPSTREAM/" "$COMMIT" | gzip -n -9 > "tpm2-tss_$UPSTREAM.orig.tar.gz"

step "3. the signed release tarball, against the tag"
for f in "tpm2-tss-$UPSTREAM.tar.gz" "tpm2-tss-$UPSTREAM.tar.gz.asc"; do
  curl -fsSL -o "inputs/$f" "$REPO/releases/download/$UPSTREAM/$f"
done
echo "$RELEASE_SHA256  inputs/tpm2-tss-$UPSTREAM.tar.gz" | sha256sum -c --quiet || die "release tarball: not the pinned SHA-256"
echo "$RELEASE_ASC_SHA256  inputs/tpm2-tss-$UPSTREAM.tar.gz.asc" | sha256sum -c --quiet || die "release signature: not the pinned SHA-256"
verify "inputs/tpm2-tss-$UPSTREAM.tar.gz.asc" "inputs/tpm2-tss-$UPSTREAM.tar.gz"
mkdir rel tag
tar -xzf "inputs/tpm2-tss-$UPSTREAM.tar.gz" -C rel --strip-components=1
tar -xzf "tpm2-tss_$UPSTREAM.orig.tar.gz" -C tag --strip-components=1
# Every file of the release's src/ and include/ must be the tag's, byte for byte. The tag alone also has the Windows
# (Visual Studio) build files, which upstream's release tarball leaves out; nothing else may differ.
differs=$(diff -rq rel/src tag/src; diff -rq rel/include tag/include) || true
unexpected=$(printf '%s\n' "$differs" | grep -v -E '^Only in tag/src[^:]*: [^ ]+\.(vcxproj|props)$' | grep . || true)
[ -z "$unexpected" ] || { printf '%s\n' "$unexpected"; die "the release tarball's src/ or include/ differs from the signed tag"; }
echo "release tarball: pinned SHA-256, signed by $SIGNER, src/ and include/ the same as the tag" \
  "(the tag also has $(printf '%s\n' "$differs" | grep -c . || true) Windows build files)"

step "4. source package $OURS (Debian's $DEBIAN packaging, unchanged but the changelog)"
mkdir src; tar -xzf "tpm2-tss_$UPSTREAM.orig.tar.gz" -C src
cp -a "debian-$DEBIAN/debian" "src/tpm2-tss-$UPSTREAM/"
{
  printf 'tpm2-tss (%s) trixie; urgency=high\n\n' "$OURS"
  printf '  * Rebuild by Unformat for its Debian 13 thin-client image: new upstream\n'
  printf '    release %s (signed tag %s), Debian'"'"'s %s packaging\n' "$UPSTREAM" "$UPSTREAM" "$DEBIAN"
  printf '    otherwise unchanged. Fixes the upstream advisories for <= 4.1.3\n'
  printf '    (among them CVE-2026-73987, CVE-2026-73985, CVE-2026-73982).\n\n'
  printf ' -- Unformat <350176806+rdavuluri44@users.noreply.github.com>  %s\n\n' "$CHANGELOG_DATE"
  cat "debian-$DEBIAN/debian/changelog"
} > "src/tpm2-tss-$UPSTREAM/debian/changelog"
mv "tpm2-tss_$UPSTREAM.orig.tar.gz" src/
(cd src && dpkg-source -b "tpm2-tss-$UPSTREAM")
ours_v=${OURS#*:}
dsc="src/tpm2-tss_$ours_v.dsc"

step "5. binary packages, with the package's own tests"
apt-get -q build-dep -y "./src/tpm2-tss-$UPSTREAM" >/dev/null
useradd -m builder
mkdir bin; cp "$dsc" "src/tpm2-tss_$ours_v.debian.tar.xz" "src/tpm2-tss_$UPSTREAM.orig.tar.gz" bin/
chown -R builder bin
su builder -c "cd $w/bin && dpkg-source -x tpm2-tss_$ours_v.dsc pkg >/dev/null && cd pkg && dpkg-buildpackage -b -us -uc" \
  > "$out/dpkg-buildpackage.log" 2>&1 || { tail -60 "$out/dpkg-buildpackage.log"; die "dpkg-buildpackage failed (log: dpkg-buildpackage.log)"; }
cp bin/pkg/test-suite.log "$out/test-suite.log" 2>/dev/null || true
grep -E '^# (TOTAL|PASS|SKIP|XFAIL|FAIL|XPASS|ERROR):' bin/pkg/test-suite.log 2>/dev/null || \
  grep -E '^# (TOTAL|PASS|SKIP|XFAIL|FAIL|XPASS|ERROR):' "$out/dpkg-buildpackage.log" | tail -7

step "copy out"
mkdir -p "$out/debian-$DEBIAN" "$out/upstream"
cp bin/*.deb bin/*.buildinfo bin/*.changes "$dsc" "src/tpm2-tss_$ours_v.debian.tar.xz" \
  "src/tpm2-tss_$UPSTREAM.orig.tar.gz" "$out/"
cp inputs/tpm2-tss_* "$out/debian-$DEBIAN/"     # Debian's source package (.dsc, orig, .debian.tar.xz)
cp "inputs/tpm2-tss-$UPSTREAM.tar.gz" "inputs/tpm2-tss-$UPSTREAM.tar.gz.asc" tag.txt "$out/upstream/"
(cd "$out" && sha256sum ./*.deb ./*.dsc ./*.tar.* debian-*/* upstream/* > SHA256SUMS.all)

step "6. ABI against Debian's $DEBIAN"
mkdir old new
libs=$(cd bin && ls libtss2-*_"$ours_v"_amd64.deb | grep -v -e '^libtss2-dev_' -e '^libtss2-doc_' -e '-dbgsym_' | sed 's/_.*//')
(cd old && for p in $libs; do apt-get download -q "$p=$DEBIAN" >/dev/null; done)
abi=0
for p in $libs; do
  rm -rf x y; dpkg-deb -x old/"$p"_*.deb x; dpkg-deb -x bin/"$p"_"$ours_v"_amd64.deb y
  for so in $(cd x && find . -name '*.so.*' -type f | sort); do
    name=$(readelf -d "x/$so" | sed -n 's/.*(SONAME).*\[\(.*\)\]/\1/p')
    new=$(find y -name "$name" | head -1)
    if [ -z "$new" ]; then echo "$p: soname $name: GONE"; abi=1; continue; fi
    nm -D --defined-only "x/$so" | awk '{print $NF}' | sort -u > a.sym
    nm -D --defined-only "$new" | awk '{print $NF}' | sort -u > b.sym
    lost=$(comm -23 a.sym b.sym | wc -l); added=$(comm -13 a.sym b.sym | wc -l)
    echo "$p: soname $name kept; $(wc -l < a.sym) symbols before, $lost lost, $added new"
    [ "$lost" = 0 ] || { comm -23 a.sym b.sym | sed 's/^/  lost: /'; abi=1; }
  done
done | tee "$out/abi-check.txt"
grep -q -e GONE -e ' lost: ' "$out/abi-check.txt" && die "ABI: a soname or a symbol of $DEBIAN is gone (abi-check.txt)"
echo "abi: every soname and every symbol of $DEBIAN kept"

chown -R --reference=/out /out 2>/dev/null || true
step "done: $(ls "$out"/*.deb | wc -l) packages"
