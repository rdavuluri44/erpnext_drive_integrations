#!/bin/sh
# The shared virus scanner (P273): ClamAV's database updater (freshclam), its scanning daemon (clamd) and its mail
# filter (clamav-milter), in one container of the `scanner` stack, as the image's own user (clamav), never root.
#
# The image's own start script (/init-unprivileged) reads its configuration from /etc/clamav, which this container
# cannot write. So this script writes the three configuration files to /tmp/clamav from the settings in its
# environment (deployment/stacks/inputs.json, CI_SCANNER_*), then starts the three programs like that script does.
# If any of them stops, the container stops, and Docker starts it again (restart: unless-stopped); Drive, mail, chat
# and the documents app wait or refuse meanwhile (docs/guides/virus-scanning.md).
set -eu

fail() { echo "scanner: $*" >&2; exit 2; }

# Checked again here, so a hand-edited stack cannot start a scanner the renderer would have refused.
MAX_SCAN_MB=${SCANNER_MAX_SCAN_MB:?Set SCANNER_MAX_SCAN_MB}
UPDATE_CHECKS=${SCANNER_UPDATE_CHECKS:?Set SCANNER_UPDATE_CHECKS}
MAIL_WHEN_DOWN=${SCANNER_MAIL_WHEN_DOWN:?Set SCANNER_MAIL_WHEN_DOWN}
ALERT_OVER_LIMIT=${SCANNER_ALERT_OVER_LIMIT:?Set SCANNER_ALERT_OVER_LIMIT}
case $MAX_SCAN_MB in ''|*[!0-9]*) fail "SCANNER_MAX_SCAN_MB must be a whole number of megabytes";; esac
[ "$MAX_SCAN_MB" -ge 1 ] && [ "$MAX_SCAN_MB" -le 1000 ] || fail "SCANNER_MAX_SCAN_MB must be 1 to 1000"
case $UPDATE_CHECKS in ''|*[!0-9]*) fail "SCANNER_UPDATE_CHECKS must be a whole number";; esac
[ "$UPDATE_CHECKS" -ge 1 ] && [ "$UPDATE_CHECKS" -le 50 ] || fail "SCANNER_UPDATE_CHECKS must be 1 to 50"
case $ALERT_OVER_LIMIT in yes|no) ;; *) fail "SCANNER_ALERT_OVER_LIMIT must be yes or no";; esac
case $MAIL_WHEN_DOWN in
  tempfail) ON_FAIL=Defer;;
  accept) ON_FAIL=Accept;;
  *) fail "SCANNER_MAIL_WHEN_DOWN must be tempfail or accept";;
esac

CONF=/tmp/clamav
DB=/var/lib/clamav
# What is being scanned is written out first, once as it came and once more unpacked. /tmp is memory and too small for
# that, so it goes to the volume, emptied at every start.
SCAN_TMP=$DB/scan-tmp
rm -rf "$SCAN_TMP"
mkdir -p "$CONF" "$SCAN_TMP"
MAX_TOTAL_MB=$((MAX_SCAN_MB * 4))
FREE_MB=$(df -Pk "$SCAN_TMP" | awk 'NR == 2 { print int($4 / 1024) }')
[ "$FREE_MB" -ge "$MAX_TOTAL_MB" ] || fail "only $FREE_MB MB free for scanning; SCANNER_MAX_SCAN_MB=$MAX_SCAN_MB needs $MAX_TOTAL_MB"

# The scanning daemon. It answers on TCP 3310 on the scanner network only (the stack publishes no port), and on a
# local socket for the mail filter and the health check.
cat > "$CONF/clamd.conf" <<EOF
Foreground yes
LogTime yes
LogClean no
LogVerbose no
ExtendedDetectionInfo yes
DatabaseDirectory $DB
LocalSocket /tmp/clamd.sock
LocalSocketMode 660
TCPSocket 3310
TCPAddr 0.0.0.0
# Everything an app sends is scanned up to this size (Drive's ANTIVIRUS_MAX_SCAN_SIZE stays at or below it).
StreamMaxLength ${MAX_SCAN_MB}M
MaxFileSize ${MAX_SCAN_MB}M
# With everything unpacked, four times that. erpnext_drive_integrations/file_links/incoming.py refuses above three times.
MaxScanSize ${MAX_TOTAL_MB}M
# Above its limits the scanner answers "OK" for what it did not read (no), or reports a virus of the name
# Heuristics.Limits.Exceeded (yes): then Drive deletes such a file, and mail, chat and documents refuse it.
AlertExceedsMax $ALERT_OVER_LIMIT
TemporaryDirectory $SCAN_TMP
ReadTimeout 120
CommandReadTimeout 30
SelfCheck 3600
# One copy of the signatures in memory: during the daily reload scans wait (about half a minute) instead of the
# daemon holding two copies (about twice the memory). Owner's choice, 16 December 2026 (P273).
ConcurrentDatabaseReload no
EOF

# The database updater: the official mirror, a number of checks a day, and a reload of the daemon after an update.
# No test load of a new database in a second process (TestDatabases no): it would hold a second copy of the
# signatures in memory next to the daemon's, above the container's limit.
cat > "$CONF/freshclam.conf" <<EOF
DatabaseDirectory $DB
DatabaseMirror database.clamav.net
ScriptedUpdates yes
TestDatabases no
LogTime yes
Foreground yes
NotifyClamd $CONF/clamd.conf
EOF
sed -e '/^NotifyClamd /d' "$CONF/freshclam.conf" > "$CONF/freshclam-first.conf"

# The mail filter: the mail server hands it each message at the end of DATA. An infected message is refused (the
# sender's server gets a 5xx and bounces it to its sender); if the daemon cannot be asked, the message is deferred
# (4xx, the sender's server tries again later) or, if the administrator chose so, accepted unscanned.
cat > "$CONF/clamav-milter.conf" <<EOF
MilterSocket inet:7357
ClamdSocket unix:/tmp/clamd.sock
Foreground yes
LogTime yes
LogInfected Basic
OnClean Accept
OnInfected Reject
OnFail $ON_FAIL
RejectMsg Message refused: it contains a virus (%v)
AddHeader Replace
MaxFileSize ${MAX_SCAN_MB}M
ReadTimeout 120
EOF

if [ ! -f "$DB/main.cvd" ] && [ ! -f "$DB/main.cld" ]; then
  echo "scanner: no signatures yet, downloading them first"
  freshclam --foreground --stdout --config-file="$CONF/freshclam-first.conf"
fi

freshclam --daemon --foreground --stdout --checks="$UPDATE_CHECKS" --config-file="$CONF/freshclam.conf" &
UPDATER=$!

[ -S /tmp/clamd.sock ] && rm -f /tmp/clamd.sock
clamd --foreground --config-file="$CONF/clamd.conf" &
DAEMON=$!
waited=0
until [ -S /tmp/clamd.sock ]; do
  kill -0 "$DAEMON" 2>/dev/null || fail "the scanning daemon stopped while loading its signatures"
  [ "$waited" -ge 600 ] && fail "the scanning daemon did not start in 600 s"
  sleep 1; waited=$((waited + 1))
done
echo "scanner: scanning daemon ready after ${waited}s"

clamav-milter --config-file="$CONF/clamav-milter.conf" &
FILTER=$!

trap 'kill "$UPDATER" "$DAEMON" "$FILTER" 2>/dev/null; exit 0' TERM INT
while kill -0 "$UPDATER" 2>/dev/null && kill -0 "$DAEMON" 2>/dev/null && kill -0 "$FILTER" 2>/dev/null; do
  sleep 5 &
  wait $! || true
done
echo "scanner: a part stopped (updater, daemon or mail filter); stopping the container so it starts again" >&2
kill "$UPDATER" "$DAEMON" "$FILTER" 2>/dev/null || true
exit 1
