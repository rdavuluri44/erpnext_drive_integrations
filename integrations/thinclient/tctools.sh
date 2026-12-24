# Sourced by build_in_container.sh and stick_in_container.sh (P303): the container's tools installed once into a
# local image, instead of apt-get from the Debian snapshot at every run.
#
#   tc_tools_image NAME BASE_IMAGE MIRROR PACKAGE...   prints the local image's ID (sha256:...)
#
# The image is named by what goes into it (the pinned base image's digest, the snapshot mirror, the package list), so
# the same inputs reuse it and any change makes a new one. The packages come from the same snapshot as before, so
# their versions are the same; only the download at every run is gone. Set TC_TOOLS_FRESH=1 to make it again.
# Written with AI assistance (Claude Code).
tc_tools_image() {
  local name=$1 base=$2 mirror=$3; shift 3
  local pkgs="$*" tag
  tag="tc-$name:$(printf '%s\n' "$base" "$mirror" "$pkgs" | sha256sum | cut -c1-16)"
  if [ -n "${TC_TOOLS_FRESH:-}" ] || ! docker image inspect "$tag" >/dev/null 2>&1; then
    echo "== tools image $tag (once per base image, snapshot and package list)" >&2
    # Plain HTTP: the slim image has no CA certificates yet; apt checks the signatures. docker run and commit (no
    # BuildKit needed on the build host).
    local box="tc-tools-$$-$RANDOM"
    docker run --name "$box" --network host -e DEBIAN_FRONTEND=noninteractive -e PKGS="$pkgs" -e MIRROR="${mirror/#https:/http:}" "$base" \
      bash -euo pipefail -c 'rm -f /etc/apt/sources.list.d/debian.sources
        echo "deb [check-valid-until=no] $MIRROR trixie main" > /etc/apt/sources.list
        apt-get -q update >/dev/null
        apt-get -q install -y --no-install-recommends $PKGS >/dev/null
        rm -rf /var/lib/apt/lists/*' >&2 || { docker rm -f "$box" >/dev/null 2>&1; return 1; }
    docker commit -c 'CMD ["bash"]' "$box" "$tag" >/dev/null || { docker rm -f "$box" >/dev/null 2>&1; return 1; }
    docker rm "$box" >/dev/null
  fi
  docker image inspect -f '{{.Id}}' "$tag"
}
