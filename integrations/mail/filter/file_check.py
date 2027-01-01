#!/usr/bin/env python3
"""Asks the file rule (P17) about one file, for the chat server and the documents app: `file_check.py <chat|documents> <file or -> [name ...]`.

The answer is one line of JSON, {"kind": the kind the table refuses, or null, "text": the sentence}. `-` judges the names alone. It runs as a
program of its own, with a limit of memory (its caller gives it one of time), so that a stranger's bytes are never read inside the app. Any end but 0 means: not checked.

The table is the ERP's page File Rule (`rule_table.for_servers`), asked each time over the private network; while the ERP does not answer
it is the last one known (`CLOUD_FILE_RULE_STATE`), and before that the one that ships. Standard library only.
"""
import hashlib
import http.client
import json
import os
import sys
import urllib.request
from pathlib import Path

import file_rule
import programs

CALL = '/api/method/erpnext_drive_integrations.file_links.rule_table.for_servers'
PLACES = ('chat', 'documents')
MEMORY = 640 << 20      # twice what the largest files we take have needed
SECONDS = 3


def _sound(places):
    """What came over the wire, or None when it is not a table."""
    try:
        found = {place: {'refused': [str(kind) for kind in places[place]['refused']], 'more': [str(end) for end in places[place]['more']]} for place in PLACES}
    except (KeyError, TypeError):
        return None
    return found if all(set(one['refused']) <= set(file_rule.KINDS) for one in found.values()) else None


def table(place, environ=os.environ):
    """(the kinds refused in this place, the endings that count as programs too)"""
    state = environ.get('CLOUD_FILE_RULE_STATE')
    request = urllib.request.Request(environ.get('CLOUD_ERP', 'http://erp-backend:8000') + CALL, headers={'X-Frappe-Site-Name': environ.get('CLOUD_ERP_SITE', '')})
    found = None
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=SECONDS) as answer:
            found = _sound(json.loads(answer.read(1 << 20))['message'])
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        pass
    try:
        if found and state:
            fresh = Path(f'{state}.{os.getpid()}')
            fresh.write_text(json.dumps(found), encoding='utf-8')
            fresh.replace(state)
        elif state:
            found = _sound(json.loads(Path(state).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        pass
    return (frozenset(found[place]['refused']), found[place]['more']) if found else (file_rule.DEFAULT, [])


def version(place, environ=os.environ):
    """A short name for the table as it is now: another table, another name."""
    refused, more = table(place, environ)
    return hashlib.sha256(json.dumps([sorted(refused), sorted(more)]).encode()).hexdigest()[:16]


def look(place, path, names, environ=os.environ):
    refused, more = table(place, environ)
    if path == '-':
        ends = [programs.by_name(name) or (programs._end_of(name)[0] in more and programs._end_of(name)[0]) for name in names]
        return file_rule.PROGRAM if file_rule.PROGRAM in refused and any(ends) else None
    with open(path, 'rb') as source:
        found = file_rule.look(source, names, refused, programs.Room(size=256 << 20, one=100 << 20), more)
    return found and found.kind


def main(words):
    if len(words) < 2 or words[0] not in PLACES:
        return 2
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_DATA, (MEMORY, MEMORY))       # a file on the disk is only mapped and does not count
        Path('/proc/self/oom_score_adj').write_text('1000', encoding='ascii')       # when memory runs out, this ends and not the app
    except (ImportError, ValueError, OSError):
        pass
    kind = look(words[0], words[1], words[2:])
    print(json.dumps({'kind': kind, 'text': file_rule.text(kind)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
