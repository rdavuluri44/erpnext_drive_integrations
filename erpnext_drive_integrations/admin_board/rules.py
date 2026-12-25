"""The Admin board (P196): what an administrator sees first, built only from what already reports to the admin
alert inbox. No Frappe here; unit-tested.

A source that reports to the inbox (a backup job, the drift check, the monitoring checks, the private network) is
one row: "all passing" when it has nothing open, otherwise the worst open severity and how many. Nothing is
measured by the board itself, so a source that is not wired to the inbox has no row (it is added by wiring it, not
by editing the board)."""
SEVERITIES = ('critical', 'warning', 'info')
RANK = {name: index for index, name in enumerate(SEVERITIES)}
TOP_OPEN = 5  # the newest open alerts shown on the board before the link to the full inbox


def _rank(severity):
    return RANK.get(severity, len(SEVERITIES))


def counts(rows):
    """Open alerts by severity, and in total."""
    out = {name: 0 for name in SEVERITIES}
    for row in rows or []:
        if isinstance(row, dict) and row.get('status') == 'Open' and row.get('severity') in out:
            out[row['severity']] += 1
    out['total'] = sum(out[name] for name in SEVERITIES)
    return out


def sources(rows):
    """One row per reporting source, worst first: critical, warning, info, then those with nothing open by name."""
    seen = {}
    for row in rows or []:
        if not isinstance(row, dict) or not row.get('source'):
            continue
        entry = seen.setdefault(row['source'], {'source': row['source'], 'open': 0, 'worst': '', 'last_seen': ''})
        entry['last_seen'] = max(entry['last_seen'], str(row.get('last_seen') or ''))
        if row.get('status') == 'Open':
            entry['open'] += 1
            if not entry['worst'] or _rank(row.get('severity')) < _rank(entry['worst']):
                entry['worst'] = row.get('severity') if row.get('severity') in RANK else 'info'
    for entry in seen.values():
        entry['state'] = 'open' if entry['open'] else 'ok'
    return sorted(seen.values(), key=lambda e: (_rank(e['worst']) if e['open'] else len(SEVERITIES) + 1, e['source']))


def newest_open(rows, limit=TOP_OPEN):
    """The open alerts to read first: worst severity, then the most recent."""
    open_rows = [r for r in rows or [] if isinstance(r, dict) and r.get('status') == 'Open']
    open_rows.sort(key=lambda r: str(r.get('last_seen') or ''), reverse=True)
    open_rows.sort(key=lambda r: _rank(r.get('severity')))
    return open_rows[:limit]


def devices_summary(devices):
    """Totals for the private network's devices (rows from `private_network.rules.devices`)."""
    rows = [d for d in devices or [] if isinstance(d, dict)]
    return {'total': len(rows), 'online': sum(1 for d in rows if d.get('online')),
            'weak': sum(1 for d in rows if d.get('weak_fingerprint'))}


def shortcuts(devices_visible):
    """The board's own links: the admin console and the pages it summarises."""
    out = [{'label': 'Admin console', 'url': '/admin-console', 'note': 'what waits for you, the settings and their history'},
           {'label': 'Alerts', 'url': '/admin-alerts', 'note': 'every open and resolved alert'}]
    if devices_visible:
        out.insert(0, {'label': 'Devices', 'url': '/private-network',
                       'note': 'approve a waiting stick, remove or expire a device, one-time keys'})
    return out
