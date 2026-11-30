#!/bin/sh
# Prepare the OpenCloud trial (P126) from a copy of the test Drive's data. Run as root on the test VM.
#
#   prepare.sh <drive-data-dir> <drive-config-dir> <trial-root> <image>
#
# It copies the Drive data and configuration into <trial-root>; the Drive itself is only read.
# Secrets never leave the server and are never printed: the configuration is mapped by key name,
# and the report lists key names only.
set -eu

SRC_DATA=$1
SRC_CONFIG=$2
ROOT=$3
IMAGE=$4
HERE=$(cd "$(dirname "$0")" && pwd)

[ -d "$SRC_DATA/storage" ] || { echo "no Drive data in $SRC_DATA" >&2; exit 1; }
[ -f "$SRC_CONFIG/ocis.yaml" ] || { echo "no ocis.yaml in $SRC_CONFIG" >&2; exit 1; }
[ ! -e "$ROOT/data" ] || { echo "$ROOT/data exists: remove the old trial first (see README)" >&2; exit 1; }

umask 077
mkdir -p "$ROOT/data" "$ROOT/config" "$ROOT/init"

# 1. Data: a copy, without the caches and the event store that belong to the running oCIS
#    (the test-copy scrambler drops the same folders).
rsync -a --exclude=/nats --exclude=/search --exclude=/thumbnails "$SRC_DATA/" "$ROOT/data/"
if [ -f "$ROOT/data/idm/ocis.boltdb" ]; then
  mv "$ROOT/data/idm/ocis.boltdb" "$ROOT/data/idm/idm.boltdb"
fi

# 2. A fresh OpenCloud configuration, for its key names (its random values are replaced below).
chown 1000:1000 "$ROOT/init"
docker run --rm --user 1000:1000 -v "$ROOT/init:/etc/opencloud" -e OC_CONFIG_DIR=/etc/opencloud \
  --entrypoint opencloud "$IMAGE" init --insecure yes --force-overwrite >/dev/null

# 3. Our oCIS values under OpenCloud's key names: ids, mount ids and secrets stay the same, so
#    spaces, users and shares keep their identifiers.
python3 "$HERE/map_config.py" "$SRC_CONFIG/ocis.yaml" "$ROOT/init/opencloud.yaml" "$ROOT/config/opencloud.yaml"
rm -rf "$ROOT/init"

# 4. Files read by the trial stack.
cp "$SRC_CONFIG/app-registry.yaml" "$ROOT/config/app-registry.yaml"
cp "$HERE/csp.yaml" "$ROOT/config/csp.yaml"
mkdir -p "$ROOT/office"
cp "$HERE/office-local-production-linux.json" "$ROOT/office/local-production-linux.json"
cp "$HERE/../../../integrations/onlyoffice/editor-wopi.ejs" "$ROOT/office/editor-wopi.ejs"
chmod 644 "$ROOT/config/app-registry.yaml" "$ROOT/config/csp.yaml" "$ROOT/office/"*

chown -R 1000:1000 "$ROOT/data" "$ROOT/config"
echo "prepared: $(du -sh "$ROOT/data" | cut -f1) of data in $ROOT"
