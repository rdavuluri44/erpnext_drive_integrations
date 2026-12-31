#!/bin/bash
# In the editor's image, without starting the editor: ../editor/use.py is stopped at many moments and must leave the files whole at the next start (P61).
cd /var/www/onlyoffice/documentserver/sdkjs/cell || exit 1
USE=/opt/cloud/editor/use.py; bad=0
sums() { sha256sum sdk-all.js sdk-all-min.js; zcat sdk-all.js.gz | sha256sum; zcat sdk-all-min.js.gz | sha256sum; }
for f in sdk-all.js sdk-all-min.js; do [ -e $f.gz ] || gzip -k9 $f; done          # the image packs them at its first start
mkdir /own; cp -a sdk-all* /own/; own=$(sums); ls -la
python3 -I $USE --which; time python3 -I $USE || bad=1; ours=$(sums); python3 -I $USE --which | grep -q '^ours' || bad=1
[ "$own" != "$ours" ] || bad=1; time python3 -I $USE | grep "already in use" || bad=1; ls -la
for moment in 0.05 0.1 0.2 0.3 0.4 0.6 0.8 1 1.3 1.6 2 2.5 3 4 6; do
  rm -f sdk-all*; cp -a /own/* .
  timeout -s KILL $moment python3 -I $USE > /dev/null 2>&1; pkill -9 x2t; left=$(python3 -I $USE --which)
  python3 -I $USE > /tmp/said 2>&1 || bad=1
  if [ "$(sums)" = "$ours" ] && python3 -I $USE | grep -q "already in use"; then echo "stopped after $moment s (left: ${left%% *}): whole"
  else echo "stopped after $moment s: NOT WHOLE"; cat /tmp/said; bad=1; fi
done
rm -f sdk-all*; cp -a /own/* .; chmod u+w sdk-all.js; echo ' ' >> sdk-all.js; gzip -9c sdk-all.js > new.gz; mv -f new.gz sdk-all.js.gz; other=$(sums)
python3 -I $USE && [ "$(sums)" = "$other" ] && echo "another image: left alone" || bad=1
[ $bad = 0 ] && echo "RESULT all right" || echo "RESULT wrong"
exit $bad
