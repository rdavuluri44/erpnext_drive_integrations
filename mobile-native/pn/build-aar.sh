#!/bin/sh
# Builds the private network's node library (out/pn.aar: the gomobile binding of this package) from the pinned source.
# Build machines only (Linux, rootless Docker); never on a developer's PC; the .aar is never committed. Gradle builds it
# into the app only with -PpnShip=true and when its SHA-256 is the one in pn-aar.sha256 (app/build.gradle.kts,
# checkPnLibrary). 64-bit ARM phones only (arm64-v8a; chat leaves 32-bit phones out too).
#
# The pin rule (review of b98): a change of pn-aar.sha256 is merged only after a second, independent machine (or CI)
# with empty caches (a fresh work folder) produced the same SHA-256 from the same commit.
#
#   sh build-aar.sh [work folder]        run inside a copy of mobile-native/pn on the build machine
#
# Pinned: Go (the image below, by digest: golang:1.27.4-bookworm); gomobile and gobind from go.mod's tool lines
# (golang.org/x/mobile v0.0.0-20240806205939-81131f6468ab, checked by go.sum, installed with -mod=readonly); the NDK
# r27d (27.3.13750724) from Google's own address, checked by size, Google's SHA-1 and our SHA-256 (recorded at the
# first download, 11 Dec 2026: docs, tsnet vetting section 7); the JDK that compiles gomobile's Java bridge (Eclipse
# Temurin 17.0.21.1+2 from Adoptium's own release, checked by size and Adoptium's SHA-256); the build tags of tags.txt.
# Not pinned: the build machine's SDK platform android.jar (the class path only, nothing of it is in the .aar).
# gomobile's own `go mod tidy` of its temporary module fetches test-only modules of the whole graph: through Go's module
# proxy with the checksum database on (Go's defaults); what is linked is still exactly go.mod's versions.
set -eu
case "$(uname -s)" in Linux) ;; *) echo "build-aar: build machines only (Linux with rootless Docker), never this computer"; exit 2 ;; esac
SRC=$(pwd)
[ -f "$SRC/go.mod" ] && [ -f "$SRC/pn.go" ] && [ -f "$SRC/tags.txt" ] || { echo "build-aar: run it inside a copy of mobile-native/pn"; exit 2; }
WORK=$(realpath -m "${1:-$HOME/test-pn/aar}") # resolved first: no ".." out of the allowed folders
case "$WORK" in "$HOME"/builds/*|"$HOME"/test-pn/*) ;; *) echo "build-aar: the work folder must be under ~/builds or ~/test-pn"; exit 2 ;; esac
export DOCKER_HOST=${DOCKER_HOST:-unix:///run/user/$(id -u)/docker.sock}

GO=golang@sha256:ce59b41415e2524ae99926fe1f37ce48ba8c194dcbd2a56a65436cdcefa2bd34 # golang:1.27.4-bookworm
NDK_URL=https://dl.google.com/android/repository/android-ndk-r27d-linux.zip
NDK_SIZE=663956036
NDK_SHA1=22105e410cf29afcf163760cc95522b9fb981121
NDK_SHA256=601246087a682d1944e1e16dd85bc6e49560fe8b6d61255be2829178c8ed15d9
NDK_DIR=android-ndk-r27d
JDK_URL=https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jdk_x64_linux_hotspot_17.0.21.1_2.tar.gz
JDK_SIZE=193630735
JDK_SHA256=0b0ac5eab6db6abaec68c9913bcddb31321e5da411c45073d520d9c125e6f7b4
JDK_DIR=jdk-17.0.21.1+2
PLATFORM=${PLATFORM:-$HOME/android-sdk/platforms/android-36}
[ -f "$PLATFORM/android.jar" ] || { echo "build-aar: no android.jar in $PLATFORM (set PLATFORM=...)"; exit 2; }
mkdir -p "$WORK/gomod" "$WORK/gocache" "$WORK/ndk" "$WORK/jdk"

# The JDK: downloaded once, checked every time before use.
tgz="$WORK/jdk/temurin-17.0.21.1_2.tar.gz"
[ -f "$tgz" ] || { curl -fsSL --proto '=https' --tlsv1.2 -o "$tgz.part" "$JDK_URL" && mv "$tgz.part" "$tgz"; }
[ "$(stat -c %s "$tgz")" = "$JDK_SIZE" ] && [ "$(sha256sum "$tgz" | cut -d' ' -f1)" = "$JDK_SHA256" ] || { echo "build-aar: the JDK archive is not Adoptium's"; exit 3; }
# Unpacked fresh at every run from the checked archive (review of b98): a changed file in an older unpacked tree is never used.
rm -rf "$WORK/jdk/$JDK_DIR"
tar xzf "$tgz" -C "$WORK/jdk" --no-same-owner

# The NDK: downloaded once, checked every time before use (a changed file on disk is refused too).
zip="$WORK/ndk/android-ndk-r27d-linux.zip"
if [ ! -f "$zip" ]; then
  curl -fsSL --proto '=https' --tlsv1.2 -o "$zip.part" "$NDK_URL"
  mv "$zip.part" "$zip"
fi
[ "$(stat -c %s "$zip")" = "$NDK_SIZE" ] || { echo "build-aar: the NDK archive's size is not Google's"; exit 3; }
[ "$(sha1sum "$zip" | cut -d' ' -f1)" = "$NDK_SHA1" ] || { echo "build-aar: the NDK archive's SHA-1 is not Google's"; exit 3; }
got=$(sha256sum "$zip" | cut -d' ' -f1)
[ "$got" = "$NDK_SHA256" ] || { echo "build-aar: the NDK archive's SHA-256 is $got, not the recorded one"; exit 3; }
# Unpacked fresh at every run from the checked archive, like the JDK.
rm -rf "$WORK/ndk/$NDK_DIR"
# Each file keeps its mode (the NDK's compilers must stay runnable); no unzip on the build machines.
python3 -I - "$zip" "$WORK/ndk" <<'EOF'
import os, sys, zipfile
src, dst = sys.argv[1], os.path.realpath(sys.argv[2])
with zipfile.ZipFile(src) as z:
    for i in z.infolist():
        out = os.path.realpath(os.path.join(dst, i.filename))
        if not out.startswith(dst + os.sep):
            sys.exit("build-aar: a path outside the NDK folder in the archive: " + i.filename)
        mode = i.external_attr >> 16
        if (mode & 0o170000) == 0o120000:  # a link
            os.makedirs(os.path.dirname(out), exist_ok=True)
            os.symlink(z.read(i).decode(), out)
        elif i.is_dir():
            os.makedirs(out, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(i) as r, open(out, "wb") as w:
                w.write(r.read())
            os.chmod(out, (mode & 0o777) or 0o644)
EOF

# A clean copy of the source to build from; the result goes to ./out.
rm -rf "$WORK/src" && mkdir -p "$WORK/src" "$SRC/out"
cp "$SRC"/*.go "$SRC/go.mod" "$SRC/go.sum" "$SRC/tags.txt" "$WORK/src/"
rm -f "$WORK"/src/*_test.go "$SRC/out/pn.aar"
TAGS=$(cat "$SRC/tags.txt")
run() {
  docker run --rm -e GOMODCACHE=/gomod -e GOCACHE=/gocache -e GOTOOLCHAIN=local -e GOFLAGS=-mod=readonly \
    -v "$WORK/gomod:/gomod" -v "$WORK/gocache:/gocache" -v "$WORK/src:/w" -v "$SRC/out:/out" -w /w "$@"
}
# Modules first, checked against go.sum.
run "$GO" go mod download all
run -v "$WORK/ndk/$NDK_DIR:/ndk:ro" -v "$PLATFORM:/sdk/platforms/$(basename "$PLATFORM"):ro" \
  -v "$WORK/jdk/$JDK_DIR:/jdk:ro" \
  -e ANDROID_HOME=/sdk -e ANDROID_NDK_HOME=/ndk -e JAVA_HOME=/jdk -e PATH="/tmp/go/bin:/usr/local/go/bin:/jdk/bin:/usr/bin:/bin" -e GOBIN=/tmp/go/bin \
  "$GO" sh -c "go version && javac -version && go install golang.org/x/mobile/cmd/gomobile golang.org/x/mobile/cmd/gobind &&
    gomobile bind -target=android/arm64 -androidapi 26 -trimpath -tags '$TAGS' \
      -ldflags=-extldflags=-Wl,-z,max-page-size=16384 -o /out/pn.aar ."
rm -f "$SRC/out/pn-sources.jar" # gomobile's source jar: not used, not shipped

echo "build-aar: $(sha256sum "$SRC/out/pn.aar" | cut -d' ' -f1)  pn.aar ($(stat -c %s "$SRC/out/pn.aar") bytes)"
python3 -I - "$SRC/out/pn.aar" <<'EOF'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    for i in z.infolist():
        if i.filename.endswith(".so") or i.filename.endswith(".jar"):
            print(f"build-aar:   {i.filename} {i.file_size} bytes")
EOF
