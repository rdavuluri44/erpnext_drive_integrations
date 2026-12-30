#!/bin/bash
# TEST ONLY: INSIDE the kept-on virtual PC (tcsound_try.py puts it in /run/tc-test/snd), as root over the test shell.
# Nothing sent through the test shell has an exclamation mark (it is an interactive bash with history expansion).
#   sndpc.sh install           the branch's sound files over the image's, in this start's memory only
#   sndpc.sh setup TICK        the stand-in Desk and sites a and b; TICK a: site a has "Camera and microphone", none: none
#   sndpc.sh cert | deskcheck  the stand-in's throwaway certificate; the stand-in Desk answers
#   sndpc.sh work | picked     the start page's Work pick; what profile-ctl logged about it
#   sndpc.sh bare              VARIANT: "default" as the bare device (the SOF laptops before the change)
#   sndpc.sh video PORT MATCH  a video with sound (a generated tone) plays in that page; vstate: its own report
#   sndpc.sh as USER play|rec S  ALSA's "default" as that user with that user's groups (tcsnd_pc.py)
#   sndpc.sh orphan USER KEY   shared memory with that key made as that user and left behind
#   sndpc.sh kiosk             the kiosk started again (its start steps run: thinclient-sound clear)
#   sndpc.sh call PORT MATCH F a "call" in that page: a tone of F Hz and the default microphone (getUserMedia)
#   sndpc.sh tone PORT MATCH F a tone only
#   sndpc.sh hang PORT MATCH   the page's microphone stopped (the call ends; its tone goes on)
#   sndpc.sh state PORT MATCH  the page's tone and microphone
#   sndpc.sh hw                the card's playing and recording state, the shared memory, PcmOpen lines
#   sndpc.sh show SITE         the Browser shown with that site
T=/run/tc-test
S=$T/snd
P="python3 $T/tcend_pc.py"
case "$1" in
install)
  # Copies into the running system (the live root is writable, in this start's memory only); a bind mount only where
  # a copy is refused. Each file is checked afterwards by the runner's gate (sha256 against the branch head).
  lay() {   # $1 source, $2 target, $3 mode
    mkdir -p "$(dirname "$2")" 2>/dev/null
    if cp "$1" "$2.tcsnd-new" 2>/dev/null && chmod "$3" "$2.tcsnd-new" && mv -f "$2.tcsnd-new" "$2"; then
      echo "laid on (copy): $2"
    else
      rm -f "$2.tcsnd-new" 2>/dev/null
      chmod "$3" "$1"; [ -e "$2" ] || : > "$2"
      mount --bind "$1" "$2" && echo "laid on (bind): $2" || echo "NOT laid on: $2"
    fi
  }
  lay $S/60-thinclient-shared.conf /etc/alsa/conf.d/60-thinclient-shared.conf 644
  lay $S/tcsound.py /usr/local/lib/thinclient/tcsound.py 644
  lay $S/thinclient-sound /usr/local/sbin/thinclient-sound 755
  lay $S/thinclient-sound.service /etc/systemd/system/thinclient-sound.service 644
  lay $S/thinclient-kiosk.service /etc/systemd/system/thinclient-kiosk.service 644
  lay $S/thinclient-profile-ctl /usr/local/sbin/thinclient-profile-ctl 755
  [ -e /etc/asound.conf ] || [ -L /etc/asound.conf ] || ln -s /run/thinclient-sound/asound.conf /etc/asound.conf \
    || echo "no /etc/asound.conf link: device 0 needs none"
  systemctl daemon-reload; systemctl restart thinclient-sound thinclient-profile-ctl; sleep 2
  echo "thinclient-profile-ctl $(systemctl is-active thinclient-profile-ctl)"
  echo "thinclient-sound $(systemctl is-active thinclient-sound); conf.d: $(ls /etc/alsa/conf.d | tr '\n' ' ')"
  journalctl -q -u thinclient-sound -o cat --no-pager | tail -3
  ;;
call|tone)
  # the microphone is asked for without waiting (a pending ask must not hold the DevTools call); "state" reads it
  mic=$([ "$1" = call ] && echo true || echo false)
  $P evalp "$2" "$3" "(async()=>{window.TS=window.TS||{log:[]};const c=TS.c||new AudioContext();TS.c=c;if(!TS.o){const o=c.createOscillator();o.frequency.value=$4;const g=c.createGain();g.gain.value=0.2;o.connect(g).connect(c.destination);o.start();TS.o=o;}c.resume();if(!$mic)return 'tone '+c.state;TS.r='asked at '+c.currentTime.toFixed(1);navigator.mediaDevices.getUserMedia({audio:true}).then(s=>{TS.s=s;(TS.all=TS.all||[]).push(s);const t=s.getAudioTracks()[0];TS.t=t;t.onended=()=>TS.log.push('ended');t.onmute=()=>TS.log.push('mute@'+c.currentTime.toFixed(0));t.onunmute=()=>TS.log.push('unmute@'+c.currentTime.toFixed(0));const a=c.createAnalyser();c.createMediaStreamSource(s).connect(a);TS.r='live at '+c.currentTime.toFixed(1)+' ('+t.label+')'},e=>{TS.r='FAIL at '+c.currentTime.toFixed(1)+' '+e.name+': '+e.message});return 'tone '+c.state+'; microphone asked'})()"
  ;;
hang)
  $P evalp "$2" "$3" "(()=>{const n=(TS.all||[]).length;(TS.all||[]).forEach(x=>x.getTracks().forEach(t=>t.stop()));TS.all=[];TS.s=null;TS.t=null;return 'microphones stopped: '+n+'; tone '+TS.c.state})()"
  ;;
state)
  $P evalp "$2" "$3" "(()=>{if(!window.TS)return 'nothing';const c=TS.c;return 'tone '+c.state+' t='+c.currentTime.toFixed(1)+'; microphone '+(TS.t?TS.t.readyState+' muted='+TS.t.muted:'none')+'; open: '+(TS.all||[]).length+'; last ask: '+(TS.r||'none')+'; events '+TS.log.join(',')})()"
  ;;
hw)
  for d in /proc/asound/card0/pcm0p/sub0 /proc/asound/card0/pcm0c/sub0; do
    echo "$d: $(grep -E '^(state|owner_pid|hw_ptr)' $d/status 2>/dev/null | tr '\n' ' ' | tr -s ' ') $(grep -h '^rate' $d/hw_params 2>/dev/null)"
  done
  awk 'NR>1 && $1>=5678293 && $1<5800000 {printf "shm key %d perms %s uid %s nattch %s\n",$1,$3,$8,$7}' /proc/sysvipc/shm
  for d in /proc/asound/card0/pcm0p/sub0 /proc/asound/card0/pcm0c/sub0; do
    o=$(awk '/^owner_pid/{print $3}' $d/status 2>/dev/null); [ -n "$o" ] && echo "$d owner: $(ps -o user= -p $o 2>/dev/null) $(ps -o comm= -p $o 2>/dev/null)"
  done
  echo "PcmOpen or ALSA errors this start: $(journalctl -q -b --no-pager -o cat | grep -c -E 'PcmOpen|snd_pcm_d(mix|snoop)_open')"
  journalctl -q -b --no-pager -o short-unix | grep -E 'PcmOpen|snd_pcm_d(mix|snoop)_open' | tail -4
  ;;
cert)
  # the stand-in's throwaway certificate (as tc/next-1226-dialogs 112aa1244): inside the PC, under /run, this start only
  cd $T && { [ -s cert.pem ] && [ -s key.pem ] || openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=tc-test \
    -keyout key.pem -out cert.pem >/dev/null 2>&1; }; chmod 600 key.pem; ls -l cert.pem key.pem
  ;;
deskcheck)
  for i in 1 2 3 4 5 6 7 8 9 10; do
    python3 - <<'PY' && exit 0
import ssl, sys, urllib.request
try:
    d = urllib.request.urlopen('https://desk.tcdesk.example/', context=ssl._create_unverified_context(), timeout=10)
    body = d.read()
    print('DESK ANSWERS: status', d.status, 'bytes', len(body), 'title', body.split(b'<title>')[1].split(b'</title>')[0][:60] if b'<title>' in body else b'-')
except Exception as e:
    print('no answer yet:', type(e).__name__, str(e)[:100])
    sys.exit(1)
PY
    sleep 2
  done
  echo "DESK DOES NOT ANSWER; tc-test-sites: $(systemctl is-active tc-test-sites)"; journalctl -q -u tc-test-sites --no-pager -o cat | tail -5
  exit 1
  ;;
work)
  # the start page's Work pick (h-freeze ecd7c23ba's click: no exclamation mark), then what profile-ctl logged
  $P evalp 9223 start.html "(() => { const b = document.getElementById('work'); if (b === null) return 'no button'; b.click(); return 'clicked'; })()"
  ;;
picked)
  echo "profile-ctl lines about the pick: $(journalctl -q -b -u thinclient-profile-ctl --no-pager -o cat | grep -c 'the start page chose')"
  journalctl -q -b -u thinclient-profile-ctl --no-pager -o short-unix | grep 'the start page chose' | tail -3
  ;;
bare)
  # VARIANT, not the branch: "default" as the image had it for a card without its own definition (the SOF laptops):
  # the bare device through plug, one stream at a time. Then the kiosk and the Web window start again.
  printf 'pcm.!default {\n\ttype plug\n\tslave.pcm "hw:0,0"\n}\n' > /etc/alsa/conf.d/60-thinclient-shared.conf
  echo "VARIANT bare device: $(sha256sum /etc/alsa/conf.d/60-thinclient-shared.conf)"
  systemctl stop thinclient-web 2>/dev/null; systemctl restart thinclient-kiosk; sleep 3
  echo "kiosk $(systemctl is-active thinclient-kiosk)"
  ;;
setup)
  # the image's own settings check, with the tick (media_sites) added to what tcb.py sets up
  python3 - "$2" <<'PY'
import sys
sys.path[:0] = ['/run/tc-test', '/usr/local/lib/thinclient']
import tcsettings, tcb
check = tcsettings.check
def ticked(raw):
    raw['web']['media_sites'] = [tcb.sites(2)[0]['id']] if sys.argv[1] == 'a' else []
    return check(raw)
tcsettings.check = ticked
print('tick:', sys.argv[1]); tcb.setup(2)
PY
  ;;
video)
  $P evalp "$2" "$3" "(()=>{const r=48000,n=r*2,b=new ArrayBuffer(44+n*2),d=new DataView(b);const w=(o,s)=>[...s].forEach((c,i)=>d.setUint8(o+i,c.charCodeAt(0)));w(0,'RIFF');d.setUint32(4,36+n*2,true);w(8,'WAVEfmt ');d.setUint32(16,16,true);d.setUint16(20,1,true);d.setUint16(22,1,true);d.setUint32(24,r,true);d.setUint32(28,r*2,true);d.setUint16(32,2,true);d.setUint16(34,16,true);w(36,'data');d.setUint32(40,n*2,true);for(let i=0;i<n;i++)d.setInt16(44+i*2,Math.round(8000*Math.sin(2*Math.PI*523*i/r)),true);const v=document.createElement('video');v.loop=true;v.src=URL.createObjectURL(new Blob([b],{type:'audio/wav'}));document.body.appendChild(v);window.TV=v;window.TVr='asked';v.play().then(()=>{TVr='playing'},e=>{TVr='FAIL '+e.name+': '+e.message});return 'video asked to play'})()"
  ;;
vstate)
  $P evalp "$2" "$3" "(()=>{const v=window.TV;if(v==null)return 'no video';return 'video '+TVr+'; paused '+v.paused+'; t='+v.currentTime.toFixed(1)+'; muted '+v.muted+'; volume '+v.volume+'; error '+(v.error?v.error.code:'none')})()"
  ;;
as)
  setpriv --reuid="$2" --regid="$2" --init-groups python3 $S/tcsnd_pc.py "$3" "$4"; echo "($2: groups $(id -nG "$2" | tr ' ' ','))"
  ;;
orphan)
  setpriv --reuid="$2" --regid="$2" --init-groups python3 $S/tcsnd_pc.py orphan "$3"
  ;;
kiosk)
  systemctl restart thinclient-kiosk; sleep 3; echo "kiosk $(systemctl is-active thinclient-kiosk)"
  journalctl -q -b -u thinclient-kiosk --no-pager -o cat | grep -E 'shared sound' | tail -4
  ;;
show)
  /usr/local/sbin/thinclient-web-ctl call show "{\"top\": 48, \"site\": \"$2\"}"
  python3 $T/tcb.py rules
  ;;
*) sed -n 2,10p "$0" ;;
esac
