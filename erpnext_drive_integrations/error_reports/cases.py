"""Where the cases are kept: the one place that knows. The rest of the module asks for these five things and nothing else.

Not decided yet (docs/guides/report-error.md): until it is, there is no store, `ready` is False, `offer` answers `on: false` and no client shows a button.
Written with AI assistance (Claude).
"""


class Cases:
    """A case is {'case', 'state' ('open' or 'solved'), 'person', 'page', 'code', 'opened_at', 'changed_at'}; `case` is the number a person reads."""
    ready = False

    def of_report(self, report_id):
        """The case that holds the report of this id, with its `person`, `came_at` (when that report arrived) and `joined`, or None."""
        raise NotImplementedError

    def joinable(self, person, page, code, since):
        """The person's open case for the same page and code, opened after `since`, or None."""
        raise NotImplementedError

    # The lock of service.py is on the person, so the store itself must refuse an id that is there already (a unique field): two people could send the same one.
    def open(self, report, person, now):
        """A new case with its number, which begins with `report['letter']`. `report['at']`: when the person pressed."""
        raise NotImplementedError

    def join(self, case, report, now):
        """One more report in an open case."""
        raise NotImplementedError

    def reopen(self, case, person, request_id, now):
        """The same case is open again, with its history; once for one `request_id`. None: it is not this person's, or not there."""
        raise NotImplementedError


def store():
    return Cases()
