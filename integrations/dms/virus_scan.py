#!/usr/bin/env python3
"""Paperless-ngx pre-consume script: refuse a document the shared virus scanner finds infected (P273).

Paperless runs this before it reads a document (PAPERLESS_PRE_CONSUME_SCRIPT, deployment/stacks/dms.compose.json)
with the document's working copy in DOCUMENT_WORKING_PATH. The file is streamed to the scanner (ClamAV's daemon on
the scanner network, INSTREAM). Exit 0: clean, Paperless goes on. Any other exit fails the import: Paperless shows
the task as failed with the line printed here, keeps nothing of the document, and the person who uploaded it sees
the failed task (docs/guides/virus-scanning.md).

- infected: exit 1, "Virus found: <name>. The document was not imported."
- a file the table "File Rule" of the ERP refuses, a program or a locked file (P17): exit 3, with the sentence.
- the scanner cannot be asked (down, timeout, file above its limit): exit 2, the import fails too and can be
  retried once the scanner is back (fail closed: an unscanned file is never imported).

Standard library only (runs with the Python inside the Paperless image).
"""
import json
import os
import socket
import struct
import subprocess
import sys

SCANNER_HOST = os.environ.get('CLOUD_SCANNER_HOST', 'clamav')
SCANNER_PORT = int(os.environ.get('CLOUD_SCANNER_PORT', '3310'))
TIMEOUT = 120
CHUNK = 1 << 16
INFECTED, UNAVAILABLE, REFUSED = 1, 2, 3
FILE_CHECK = '/cloud-file-rule/file_check.py'


def scan(path, host=None, port=None, timeout=TIMEOUT):
    """('clean', None), ('infected', name) or ('error', reason). Never raises for scanner problems."""
    host, port = host or SCANNER_HOST, port or SCANNER_PORT
    try:
        conn = socket.create_connection((host, port), timeout=timeout)
    except OSError as error:
        return 'error', 'scanner not reachable (%s)' % error.__class__.__name__
    reply = b''
    with conn, open(path, 'rb') as stream:
        try:
            conn.sendall(b'zINSTREAM\0')
            while True:
                chunk = stream.read(CHUNK)
                if not chunk:
                    break
                conn.sendall(struct.pack('!L', len(chunk)) + chunk)
            conn.sendall(struct.pack('!L', 0))
        except OSError:
            pass  # the daemon stops reading when a file is above its limit; its answer says so
        try:
            while not reply.endswith(b'\0'):
                part = conn.recv(4096)
                if not part:
                    break
                reply += part
        except OSError as error:
            if not reply:
                return 'error', 'no answer from the scanner (%s)' % error.__class__.__name__
    return parse(reply)


def parse(reply):
    text = reply.rstrip(b'\0').decode('utf-8', 'replace').strip()
    if text.endswith(' FOUND'):
        name = text[:-len(' FOUND')].split(':', 1)[-1].strip()
        return 'infected', name or 'unknown'
    if text.endswith(': OK'):
        return 'clean', None
    # "INSTREAM size limit exceeded. ERROR" and other daemon errors: not scanned, so not clean.
    return 'error', text[:120] or 'no answer from the scanner'


def file_rule(path, name):
    """The sentence when the table refuses this file, '' when it may pass, or None when that could not be found out (P17)."""
    try:
        done = subprocess.run([sys.executable, '-B', FILE_CHECK, 'documents', path, name], capture_output=True, timeout=TIMEOUT)
        return (json.loads(done.stdout)['text'] or '') if done.returncode == 0 else None
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None


def main(environ=os.environ):
    path = environ.get('DOCUMENT_WORKING_PATH') or environ.get('DOCUMENT_SOURCE_PATH')
    if not path or not os.path.isfile(path):
        print('Virus check: no document to check', file=sys.stderr)
        return UNAVAILABLE
    outcome, detail = scan(path)
    if outcome == 'clean':
        refused = file_rule(path, os.path.basename(environ.get('DOCUMENT_SOURCE_PATH') or path))
        if refused:
            print(refused, file=sys.stderr)
            return REFUSED
        if refused is None:
            print('The file could not be checked. The document was not imported; try again later.', file=sys.stderr)
            return UNAVAILABLE
        print('Virus check: clean')
        return 0
    if outcome == 'infected':
        print('Virus found: %s. The document was not imported.' % detail, file=sys.stderr)
        return INFECTED
    print('Virus check could not be done (%s). The document was not imported; try again later.' % detail,
          file=sys.stderr)
    return UNAVAILABLE


if __name__ == '__main__':
    raise SystemExit(main())
