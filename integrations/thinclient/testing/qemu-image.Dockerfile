# The virtual-PC tools image of the thin-client test harness (P303): QEMU, OVMF (Secure Boot variables with
# Microsoft's keys), swtpm, tesseract, the disk tools, virt-fw-vars and Debian's signed GRUB (office-desktop disks), from the same Debian snapshot as the image.
# Built by `tc-round.sh image`; named by the hash of this file and the snapshot, so a change gives a new name.
# Written with AI assistance (Claude Code).
ARG BASE=debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
FROM ${BASE}
ARG SNAPSHOT=20261221T000000Z
RUN rm -f /etc/apt/sources.list.d/debian.sources \
 && echo "deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/${SNAPSHOT} trixie main" > /etc/apt/sources.list \
 && apt-get -q update >/dev/null \
 && DEBIAN_FRONTEND=noninteractive apt-get -q install -y --no-install-recommends \
      qemu-system-x86 qemu-utils ovmf swtpm swtpm-tools tesseract-ocr tesseract-ocr-eng python3 python3-pil \
      python3-virt-firmware gdisk dosfstools mtools ntfs-3g e2fsprogs fdisk util-linux procps xz-utils \
      grub-common grub-efi-amd64-signed ca-certificates >/dev/null \
 && rm -rf /var/lib/apt/lists/*
