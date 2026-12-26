"""Files that came in through a file request (P397): the archive's adapter.

The files belong to `file_links/`; this only asks its module `file_links/old_files.py`, whose functions are listed in
`NEEDED`. Until that module is there, the kind cannot be switched on.
"""
import importlib
import re

import frappe

from erpnext_drive_integrations.file_archive.kinds import Gone

MODULE = 'erpnext_drive_integrations.file_links.old_files'
NEEDED = ('old_files', 'look', 'open_file', 'leave_entry', 'put_back', 'may_open', 'link_for')
PIECE = 1024 * 1024
PAGE = '/received-file?id='      # `file_links`: the page that opens such a file


class Links:
    fixed = True        # what a sender gave us is proof: its record names its SHA-256, and nobody may change it

    def _files(self):
        module = importlib.import_module(MODULE)
        if not all(callable(getattr(module, name, None)) for name in NEEDED):
            raise ImportError(MODULE)
        return module

    def ready(self):
        try:
            self._files()
            return True
        except ImportError:
            return False

    def old_files(self, before, after, count):
        """Any colleague with its link may open the file of a request (owner, 26 December 2026): its name is not private."""
        return [{'id': row['id'], 'name': row['name'], 'made_at': row['made_at'], 'size': int(row['size']),
                 'person': '', 'private': False} for row in self._files().old_files(before, after, count)]

    def look(self, item):
        found = self._files().look(item)
        return None if found is None else {'here': bool(found['here']), 'sha256': found.get('sha256')}

    def read(self, item):
        try:
            source = self._files().open_file(item)
        except FileNotFoundError:
            raise Gone(item) from None
        with source:
            while block := source.read(PIECE):
                yield block

    def leave_entry(self, item, sha256, size):
        self._files().leave_entry(item, sha256, size)

    def put_back(self, item, source, sha256, size):
        self._files().put_back(item, source, sha256, size)

    def may_open(self, item, user):
        return self._files().may_open(item, user) is True

    def name(self, item):
        found = self._files().look(item)
        return found['name'] if found else ''

    def open_path(self, item):
        """An address that works for the signed-in person only: what is in the mail is not kept anywhere."""
        link = self._files().link_for(item, frappe.session.user)
        return PAGE + link if isinstance(link, str) and re.fullmatch(r'[A-Za-z0-9_-]{20,140}', link) else ''
