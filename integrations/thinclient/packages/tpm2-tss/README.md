# tpm2-tss 4.1.7 for the thin client's Debian 13 image (built by us)

The thin client's image carries the TPM 2.0 software stack (tpm2-tss) for the vault seal (systemd's TPM unlock) and
for tpm2-tools 5.7-1 (the TPM proof, `lib/thinclient/tctpm.py`). Debian 13 ships tpm2-tss 4.1.3-1.2, and upstream
published 12 advisories for 4.1.3 and older in October and November 2026 (three high: CVE-2026-73987,
CVE-2026-73985, CVE-2026-73982), fixed in 4.1.4 and later. Debian has no fixed build for trixie. So, on the owner's
decision of 24 December 2026 ("b": build the fixed version ourselves), the image ships **our build of 4.1.7**, the
newest 4.1.x, made from:

- **upstream's source at the signed tag `4.1.7`** (tag object `801ded0054a91f9f6f29016fb35ec8283693e468`, commit
  `382aa4e3930382f31288aa299833565e351585fb`), signed by the maintainer key in `upstream-signing-key.asc`
  (fingerprint `7A8F470DA9C8B2CACED1DBAAF1B152D9441A2563`, listed in upstream's MAINTAINERS.md and on the
  maintainer's GitHub account). Upstream's signed release tarball is checked against the tag too;
- **Debian's own packaging of 4.1.3-1.2, unchanged** but one changelog entry: all six of its patches apply to 4.1.7
  as they are. So the binary package names and the libraries' sonames are Debian's, and tpm2-tools and systemd use
  them as they are. Our version, `4.1.7-0unformat1~deb13`, sorts above Debian's and says it is ours.

The image build (`customize-base.sh`) installs these .debs over Debian's packages of the same name, each checked
against the SHA-256 pinned in `thinclient.py` (`OWN_DEBS`), and stops when any installed package of the source
tpm2-tss has another version. Register entry: `docs/upstream-customizations.md` THINCLIENT-24.

## Files

| File | What |
|:--|:--|
| `libtss2-*_4.1.7-0unformat1~deb13_amd64.deb` | the twelve library packages the image has (Debian 13 installs them with tpm2-tools and systemd-cryptsetup) |
| `tpm2-tss_4.1.7-0unformat1~deb13.dsc`, `.debian.tar.xz` | our source package: Debian's 4.1.3-1.2 packaging with our changelog entry |
| `tpm2-tss_4.1.7.orig.tar.gz` | upstream's source, `git archive` of the signed tag's commit (the form Debian's own orig takes: its build runs `./bootstrap`) |
| `SHA256SUMS` | the SHA-256 of every file above, for `sha256sum -c SHA256SUMS` |
| `build-debs.sh` | the whole build, every input pinned and checked (see its header) |
| `upstream-signing-key.asc` | the maintainer's public key the tag and the tarball are checked against |
| `abi-check.txt`, `test-suite-summary.txt` | the build's ABI check against Debian's 4.1.3-1.2 binaries and the package's unit-test totals |

The publisher's files (the signed release tarball and its signature, Debian's 4.1.3-1.2 source package) are listed
in `deployment/thinclient-tpm2-tss/build-files.json`, so `tools/upstream_copies.py` keeps our own copy of them. The
build's full output (also the -dev and -doc packages and the libraries the image does not use, the .buildinfo,
.changes and logs) is kept on the build VM's data disk.

## Build again

On a host with Docker (the build VM): `./build-debs.sh OUT_DIR` (an empty folder). It runs in the thin client's
pinned trixie container (`build_in_container.sh`'s image), from the image's Debian snapshot, as an unprivileged user,
with the package's own unit tests, and ends with the ABI check. Copy the twelve .debs and the source package here,
write `SHA256SUMS`, and put the new SHA-256s in `thinclient.py` (`OWN_DEBS`). A newer 4.1.x: change the tag, commit
and tarball pins at the top of the script.

## Retire

When Debian 13 ships tpm2-tss 4.1.4 or later: take `tpm2-tss` out of `OWN_DEBS`, delete this folder, and mark
THINCLIENT-24 retired.

## Licence

tpm2-tss is under the BSD 2-Clause licence (`LICENSE` at the tag); each .deb carries Debian's copyright file, which
the image keeps (`/usr/share/doc/<package>/copyright`). Debian's packaging (`debian/`) is under the GPL-3, and its
source is the `.debian.tar.xz` here.

Written with AI assistance (Claude Code).
