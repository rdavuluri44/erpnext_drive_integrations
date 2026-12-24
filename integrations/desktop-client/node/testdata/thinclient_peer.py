"""A thin client's LocalSend on 127.0.0.1, for the node's test: the real tclocalsend.py (its folder is the first argument),
with the servers thinclient-localsend starts, driven by JSON lines. Written with AI assistance (Claude)."""
import ipaddress
import json
import ssl
import sys
import threading

sys.dont_write_bytecode = True
folder, cert, key = sys.argv[1:4]
sys.path.insert(0, folder)
import tclocalsend as ls  # noqa: E402

ls.TAILNET_NETS += (ipaddress.ip_network('127.0.0.0/8'),)      # the loopback stands in for the private network
with open(cert, encoding='ascii') as handle:
    fp = ls.fingerprint(ssl.PEM_cert_to_DER_cert(handle.read()))
tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
tls.minimum_version = ssl.TLSVersion.TLSv1_2
tls.load_cert_chain(cert, key)
core = ls.Core(fp, ctx=ls.client_context(cert, key))
core.settings = {'receive': True, 'send': True, 'max_mb': 10, 'allowed_types': ['documents', 'images'], 'peers': 'organization'}
core.alias, core.full_name = 'LS_ravi', 'Ravi Kumar'
core.tailnet, core.thin_clients = {'127.0.0.1'}, {'127.0.0.1'}


class Server(ls.CappedServer):
    connections_max = ls.LAN_CONNECTIONS_MAX

    def finish_request(self, request, client_address):
        request.settimeout(20)
        try:
            wrapped = tls.wrap_socket(request, server_side=True)
        except OSError:
            return
        super().finish_request(wrapped, client_address)
        wrapped.close()


server = Server(('127.0.0.1', 0), ls.lan_handler(core))
core.port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()


def act(m):
    what = m['do']
    if what == 'status':
        return core.status()
    if what == 'peers':
        return core.peer_list()
    if what == 'answer':
        return core.decide(m['id'], m['accept'])
    if what == 'file':
        return core.held_file(m['id']).decode('latin-1')
    if what == 'send':
        return core.start_send(m['to'], m['name'], m['data'].encode('latin-1'))
    if what == 'transfer':
        return core.transfer(m['id'])
    if what == 'register':
        core.register_with(ls.Peer('127.0.0.1', m['port']), 'private-network')
        return True
    if what == 'raw':       # one call of the protocol, as any device could make it
        status, raw, _ = ls.call(ls.Peer('127.0.0.1', m['port']), 'POST', ls.BASE + m['path'],
                                 m.get('body', '').encode('latin-1'), ctx=core.ctx, timeout=10)
        return [status, raw.decode('utf-8', 'replace')]
    raise ValueError(what)


print(json.dumps({'port': core.port, 'fingerprint': fp}), flush=True)
for line in sys.stdin:
    try:
        answer = {'ok': act(json.loads(line))}
    except ls.Refusal as exc:
        answer = {'refused': exc.code}
    print(json.dumps(answer), flush=True)
