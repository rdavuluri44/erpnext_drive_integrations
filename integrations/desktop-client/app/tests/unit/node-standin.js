// A node that says what it is told to by its first argument. For node.test.js only.
'use strict';
const say = o => process.stdout.write((typeof o === 'string' ? o : JSON.stringify(o)) + '\n');
let kept = '';
process.stdin.on('data', d => {
  kept += d;
  for (let i; (i = kept.indexOf('\n')) >= 0; kept = kept.slice(i + 1)) {
    const line = JSON.parse(kept.slice(0, i));
    if (line.t === 'config') {
      if (process.argv[2] === 'dies') process.exit(3);
      say('x'.repeat(70000)); say('{"t":"new"}'); say({ t: 'ports', proxy: 51234, helper: 51235, calls: 51236 }); say({ t: 'state', state: 'connected' });
      say({ t: 'state', state: 'failed', code: `${Object.keys(line).length} ${line.device_name} ${line.proxy_password.length} ${process.env.GODEBUG || 'clean'} ${process.argv.length}` });
    } else say({ t: 'state', state: 'lost', code: line.t + ' ' + (line.call_password || '').length });
  }
});
if (process.argv[2] === 'stays') setInterval(() => {}, 1000);
