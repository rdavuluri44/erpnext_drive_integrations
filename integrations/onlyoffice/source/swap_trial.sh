#!/bin/bash
# In the editor's image, without starting the editor: ../editor/use.py is stopped at many moments and must leave the files whole at the next start (P61).
cd /var/www/onlyoffice/documentserver/sdkjs/cell || exit 1
USE=/opt/cloud/editor/use.py; bad=0; APPS=/var/www/onlyoffice/documentserver/web-apps/apps
PARTS=$(cd /opt/cloud/editor/start && find . -name '*.js' | sort)                  # our files of the editors' start (OFFICE-37)
[ -n "$PARTS" ] || { echo "no files of the start"; exit 1; }
sums() { sha256sum sdk-all.js sdk-all-min.js; zcat sdk-all.js.gz | sha256sum; zcat sdk-all-min.js.gz | sha256sum
  for f in $PARTS; do sha256sum < $APPS/$f; zcat $APPS/$f.gz | sha256sum; done; }
back() { rm -f sdk-all*; cp -a /own/sdk-all* .; for f in $PARTS; do rm -f $APPS/$f*; cp -a /own/start/$f /own/start/$f.gz $APPS/${f%/*}/; done; }
for f in $PARTS; do [ -e $APPS/$f.gz ] || gzip -k9 $APPS/$f; mkdir -p /own/start/${f%/*}; cp -a $APPS/$f $APPS/$f.gz /own/start/${f%/*}/; done
for f in sdk-all.js sdk-all-min.js; do [ -e $f.gz ] || gzip -k9 $f; done          # the image packs them at its first start
cp -a sdk-all* /own/; own=$(sums); ls -la
python3 -I $USE --which; time python3 -I $USE || bad=1; ours=$(sums); python3 -I $USE --which | grep '^ours.* start=ours$' || bad=1
[ "$(python3 -I $USE --check)" = "[]" ] || bad=1
for f in $PARTS; do sha256sum < $APPS/$f; sha256sum < /own/start/$f; done | sort | uniq -d | grep . && bad=1            # every one of them changed
[ "$own" != "$ours" ] || bad=1; time python3 -I $USE | grep "already in use" || bad=1; ls -la
stops="0.05 0.1 0.2 0.3 0.4 0.6 0.8 1 1.3 1.6 2 2.5 3 4 6"
for moment in $stops; do
  back
  timeout -s KILL $moment python3 -I $USE > /dev/null 2>&1; pkill -9 x2t; left=$(python3 -I $USE --which)
  python3 -I $USE > /tmp/said 2>&1 || bad=1
  if [ "$(sums)" = "$ours" ] && python3 -I $USE | grep -q "already in use"; then echo "stopped after $moment s (left: ${left%% *}): whole"
  else echo "stopped after $moment s: NOT WHOLE"; cat /tmp/said; bad=1; fi
done
# the files of the start alone: the script is in use already, so the stop falls among them
for moment in 0.03 0.05 0.06 0.07 0.08 0.09 0.1 0.11 0.12 0.14 0.16 0.2; do
  back; python3 -I $USE > /dev/null 2>&1; for f in $PARTS; do rm -f $APPS/$f*; cp -a /own/start/$f /own/start/$f.gz $APPS/${f%/*}/; done
  timeout -s KILL $moment python3 -I $USE > /dev/null 2>&1; left=$(python3 -I $USE --which)
  python3 -I $USE > /tmp/said 2>&1 || bad=1
  if [ "$(sums)" = "$ours" ]; then echo "start, stopped after $moment s (left: ${left##* }): whole"; else echo "start, stopped after $moment s: NOT WHOLE"; cat /tmp/said; bad=1; fi
done
back; one=$APPS/$(echo $PARTS | cut -d' ' -f1); chmod u+w $one; echo ' ' >> $one; gzip -9c $one > $one.gz; other=$(sums | tail -n +5)
python3 -I $USE && [ "$(sums | tail -n +5)" = "$other" ] && python3 -I $USE --which | grep '^ours' && echo "one file of the start of another image: none changed, the script is ours" || bad=1
back; chmod u+w sdk-all.js; echo ' ' >> sdk-all.js; gzip -9c sdk-all.js > new.gz; mv -f new.gz sdk-all.js.gz; other=$(sums | head -4)
python3 -I $USE && [ "$(sums | head -4)" = "$other" ] && echo "another image's script: left alone, the start is still repaired" || bad=1
[ $bad = 0 ] && echo "RESULT all right" || echo "RESULT wrong"
exit $bad
