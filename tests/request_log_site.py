"""The real request log (custom_hr/request_log.py) on an in-memory App Request table, for the tests of the calls that
use it (P157 review: Tasks and the photo store were tested against a stand-in for the log, so a change to the log
could not break them).

`RealLog(base).start()` swaps only the log's own view of Frappe for a proxy: the App Request table lives in memory
here, with its unique request ID and the transaction points the calls use (`savepoint`, `rollback`); everything else
(who is signed in, `throw`, the rest of the database) is the test's own fake Frappe, unchanged.
"""
import copy
import types
from unittest import mock

from erpnext_drive_integrations.custom_hr import request_log


class Row(dict):
    __getattr__ = dict.get


class Duplicate(Exception):
    """Stands for Frappe's UniqueValidationError."""


class InProgress(Exception):
    """Stands for Frappe's DuplicateEntryError (409)."""
    http_status_code = 409


class _Db:
    def __init__(self, log, base_db):
        self._log, self._base = log, base_db

    def get_value(self, doctype, filters, fields=None, as_dict=False):
        if doctype != request_log.LOG:
            return None  # the log reads attendance entries only for request_status, which these tests do not ask
        rows = [r for r in self._log.rows.values() if all(r.get(k) == v for k, v in filters.items())]
        return rows[0] if rows else None

    def sql(self, query, values=(), as_dict=False):
        assert 'LOCK IN SHARE MODE' in query and f'`tab{request_log.LOG}`' in query, query
        return [r for r in self._log.rows.values() if r.request_id == values[0]]

    def set_value(self, doctype, name, values, update_modified=True):
        if name in self._log.rows:  # an update of a row that is gone changes nothing, as in the database
            self._log.rows[name].update(values)

    def delete(self, doctype, filters):
        for name in [n for n, r in self._log.rows.items() if all(r.get(k) == v for k, v in filters.items())]:
            del self._log.rows[name]

    def count(self, doctype, filters):
        return 0

    def rollback(self):
        self._log.rolled_back += 1
        self._log.on_rollback()

    def commit(self):
        self._log.on_commit()


class RealLog:
    def __init__(self, base, headers=None):
        self.base, self.rows, self.points, self.headers = base, {}, {}, dict(headers or {})
        self.rolled_back = 0  # whole rollbacks the log itself asked for; `rollback` below is the calls' own
        self.on_rollback = self.on_commit = lambda: None  # what they do to a test's own tables
        self.response = getattr(getattr(base, 'local', None), 'response', None)
        if not isinstance(self.response, dict):
            self.response = {}

    def proxy(self):
        log, base = self, self.base

        class Doc:
            def __init__(self, values):
                self.values, self.flags = values, types.SimpleNamespace()

            def insert(self, ignore_permissions=False):
                if any(r.request_id == self.values['request_id'] for r in log.rows.values()):
                    raise Duplicate()
                self.name = f'AR-{len(log.rows) + 1}'
                log.rows[self.name] = Row(self.values, name=self.name, outcome=None, creation='2026-12-01 10:00:00')
                return self

        def get_doc(values, *args, **kwargs):
            if isinstance(values, dict) and values.get('doctype') == request_log.LOG:
                return Doc(values)
            return base.get_doc(values, *args, **kwargs)

        names = dict(db=_Db(self, getattr(base, 'db', None)), get_doc=get_doc,
                     local=types.SimpleNamespace(response=self.response),
                     UniqueValidationError=Duplicate, DuplicateEntryError=InProgress,
                     QueryTimeoutError=type('QueryTimeoutError', (Exception,), {}),
                     QueryDeadlockError=type('QueryDeadlockError', (Exception,), {}),
                     clear_messages=lambda: None, logger=lambda: types.SimpleNamespace(error=lambda text: None),
                     get_request_header=lambda key, default=None: self.headers.get(key, default))

        class Proxy:
            def __getattr__(self, name):
                if name in names:
                    return names[name]
                return getattr(base, name)
        return Proxy()

    # The calls' own transaction points (team_tasks._once): a refused call keeps nothing.
    def savepoint(self, name):
        self.points[name] = copy.deepcopy(self.rows)

    def rollback(self, save_point=None):
        if save_point in self.points:
            self.rows.clear()
            self.rows.update(self.points.pop(save_point))

    def start(self):
        self.patch = mock.patch.object(request_log, 'frappe', self.proxy())
        self.patch.start()
        return self

    def stop(self):
        self.patch.stop()

    def by_id(self, request_id):
        return [r for r in self.rows.values() if r.request_id == request_id]
