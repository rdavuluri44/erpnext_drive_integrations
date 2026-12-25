// Two people in one call, through LiveKit's relay only, in a headless Chrome with a made-up microphone (P140).
//   node call.mjs <signalling, like http://172.17.0.1:7880> <livekit-client.umd.js> <key> <secret>
// Prints one line of JSON: whether sound arrived, by which way, and the relay's user name and password of this call.
import { spawn } from 'node:child_process'
import { createHmac } from 'node:crypto'
import { createServer } from 'node:http'
import { mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

const [signal, library, key, secret] = process.argv.slice(2)
const sleep = ms => new Promise(r => setTimeout(r, ms))
const b64 = o => Buffer.from(JSON.stringify(o)).toString('base64url')
const token = (who, video) => {
  const now = Math.floor(Date.now() / 1000)
  const head = b64({ alg: 'HS256', typ: 'JWT' }) + '.' + b64({ iss: key, sub: who, nbf: now - 5, exp: now + 600, video })
  return head + '.' + createHmac('sha256', secret).update(head).digest('base64url')
}
const join = { roomJoin: true, room: 'test', canPublish: true, canSubscribe: true }

// `auto_create` is off, as in our configuration: the token service makes the rooms.
const made = await fetch(signal + '/twirp/livekit.RoomService/CreateRoom', {
  method: 'POST', body: '{"name":"test"}',
  headers: { 'content-type': 'application/json', authorization: 'Bearer ' + token('maker', { roomCreate: true }) },
})
if (!made.ok) throw new Error('no room: ' + made.status)

// The relay's address as apps get it is turns:<name>:443, where the proxy ends the encryption. Here is no proxy, so the page
// goes straight to the port behind it. User name and password stay LiveKit's own.
const page = `<!doctype html><script>
window.out = { sound: false, given: [] }
const Real = RTCPeerConnection, set = Real.prototype.setConfiguration
const relayed = c => {
  const servers = (c && c.iceServers) || []
  for (const s of servers) { out.given.push(...[].concat(s.urls)); if (s.credential) { out.user = s.username; out.pass = s.credential } }
  return { ...c, iceTransportPolicy: 'relay', iceServers: out.user ? [{ urls: 'turn:127.0.0.1:5349?transport=tcp', username: out.user, credential: out.pass }] : [] }
}
Real.prototype.setConfiguration = function (c) { return set.call(this, relayed(c)) }
window.RTCPeerConnection = new Proxy(Real, { construct: (t, [c, ...r], n) => { const pc = Reflect.construct(t, [relayed(c), ...r], n); (window.all = window.all || []).push(pc); return pc } })
</script><script src="/lib.js"></script><script>
async function heard() {
  const found = { energy: 0, packets: 0, ways: [] }
  for (const pc of window.all || []) {
    const by = {}, stats = await pc.getStats(); stats.forEach(s => { by[s.id] = s })
    stats.forEach(s => {
      if (s.type === 'inbound-rtp' && s.kind === 'audio') { found.energy += s.totalAudioEnergy || 0; found.packets += s.packetsReceived }
      if (s.type === 'transport' && s.selectedCandidatePairId) {
        const p = by[s.selectedCandidatePairId], l = by[p.localCandidateId], r = by[p.remoteCandidateId]
        found.ways.push([l.candidateType, l.relayProtocol || 'direct', r.address + ':' + r.port].join(' '))
      }
    })
  }
  return found
}
(async () => {
  try {
    const a = new LivekitClient.Room(), b = new LivekitClient.Room()
    b.on('trackSubscribed', t => document.body.append(t.attach()))
    await a.connect(${JSON.stringify(signal.replace('http', 'ws'))}, ${JSON.stringify(token('one', join))})
    await b.connect(${JSON.stringify(signal.replace('http', 'ws'))}, ${JSON.stringify(token('two', join))})
    await a.localParticipant.setMicrophoneEnabled(true)
    for (let i = 0; i < 20 && !out.sound; i++) {
      await new Promise(r => setTimeout(r, 1000)); Object.assign(out, await heard()); out.sound = out.energy > 0 && out.packets > 100
    }
  } catch (e) { out.error = String(e) }
  out.done = true
})()
</script>`
const lib = readFileSync(library)
const server = createServer((q, w) => { w.setHeader('content-type', q.url === '/lib.js' ? 'text/javascript' : 'text/html'); w.end(q.url === '/lib.js' ? lib : page) })
await new Promise(r => server.listen(0, '127.0.0.1', r))

const profile = mkdtempSync(path.join(tmpdir(), 'call-'))
const chrome = spawn('google-chrome', ['--headless=new', '--no-sandbox', '--user-data-dir=' + profile, '--remote-debugging-port=0', '--no-first-run',
  '--disable-extensions', '--disable-sync', '--disable-background-networking', '--disable-component-update', '--use-fake-device-for-media-stream',
  '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required', 'about:blank'], { stdio: 'ignore' })
let out = { error: 'the page did not answer' }
try {
  let port
  for (let i = 0; i < 80 && !port; i++) { await sleep(250); try { port = readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').split('\n') } catch { } }
  const ws = new WebSocket(`ws://127.0.0.1:${port[0]}${port[1]}`); await new Promise(r => { ws.onopen = r })
  let id = 0; const waiting = new Map()
  ws.onmessage = m => { m = JSON.parse(m.data); if (m.id) waiting.get(m.id)(m.result || {}) }
  const cmd = (method, params = {}, sessionId) => new Promise(r => { waiting.set(++id, r); ws.send(JSON.stringify({ id, method, params, sessionId })) })
  const { targetId } = await cmd('Target.createTarget', { url: `http://localhost:${server.address().port}/` })
  const { sessionId } = await cmd('Target.attachToTarget', { targetId, flatten: true })
  for (let i = 0; i < 90; i++) {
    await sleep(1000)
    const r = await cmd('Runtime.evaluate', { expression: 'JSON.stringify(window.out)', returnByValue: true }, sessionId)
    if (r.result?.value) out = JSON.parse(r.result.value)
    if (out.done) break
  }
} finally { chrome.kill() }
console.log(JSON.stringify(out))
process.exit(0)
