"""The ERP's real thinclient_sessions/rules.py and localsend.py (their folder is the first argument), for the node's test:
`ticket <user> <device>` prints a Windows client's signed ticket; `check` reads the node's posts, one JSON body a line, and
prints what the ERP would keep. Written with AI assistance (Claude)."""
import json
import sys
import time
import types

sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import rules  # noqa: E402

for name in ('erpnext_drive_integrations', 'erpnext_drive_integrations.thinclient_sessions'):
    sys.modules[name] = types.ModuleType(name)
sys.modules[name].rules = rules
import localsend  # noqa: E402

KEY = localsend.windows_key('only for this test')
if sys.argv[2] == 'ticket':
    print(localsend.windows_ticket(KEY, 'ab' * 32, sys.argv[3], sys.argv[4], int(time.time())))
else:
    for line in sys.stdin:
        data, now = json.loads(line), int(time.time())
        claim = localsend.read_windows_ticket(KEY, data['ticket'], now)
        values, claim = localsend.from_windows(localsend.check(data, claim), claim)
        kept = localsend.record(values, claim, 'Asha K', now)
        print(json.dumps([kept[k] for k in ('user', 'device', 'session', 'from_party', 'to_party', 'result', 'file_name')]))
