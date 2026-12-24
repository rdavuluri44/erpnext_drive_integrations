"""The ERP's real thinclient_sessions/rules.py and localsend.py (their folder is the first argument), for the node's test:
`ticket <session> <user> <device>` prints a signed ticket; `check` reads the node's posts, one JSON body a line, and prints
what the ERP would keep. Written with AI assistance (Claude)."""
import json
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import localsend  # noqa: E402
import rules  # noqa: E402

KEY = b'only-for-this-test'
if sys.argv[2] == 'ticket':
    session, user, device = sys.argv[3:6]
    rules.check_request('work', session, device)
    print(rules.make_ticket(KEY, session, user, 'work', device, '', int(time.time())))
else:
    for line in sys.stdin:
        data, now = json.loads(line), int(time.time())
        claim = rules.read_ticket(KEY, data['ticket'], now, 24)
        values = localsend.check(data, claim)
        at = localsend.when(values['at'], {'started': now - 5, 'ended': None}, now)
        kept = localsend.record(values, claim, 'Asha K', at)
        print(json.dumps([kept[k] for k in ('user', 'device', 'session', 'from_party', 'to_party', 'result', 'file_name')], ensure_ascii=True))
