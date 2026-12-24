"""Speed records from phones, the rules without Frappe (P336, step 1; owner and the MD, 22 December 2026).

Once a day the phone app sends how fast it worked, through the reports' upload (`upload_test_report`, kind `speed`):
one row per server call and one per wait of its offline send queue. **Times, sizes, counts and fixed code words only.**
Every field of a row is on a list here with its own check (a whitelist): a row with anything else is dropped whole, so
no value, record name, person, amount, place or address from our app can be stored. The phone builds its rows from the
same lists (`core/SpeedRecord.kt`; `tests/test_phone_speed.py` compares the two). A call's name is checked by its form
only (`METHOD`), not against the calls that exist: a changed app could put words of its own there, so it is data.

This module checks a batch, unpacks it within fixed limits and joins it with the server's own request trace by request
ID. The site part (who, counting, storing, reading) is in `test_reports.py`.
"""
import base64
import binascii
import io
import json
import re
import zlib
from gzip import GzipFile

from erpnext_drive_integrations.phone_app import test_report_rules as rules
from erpnext_drive_integrations.phone_app.test_report_rules import ReportError

KIND = 'speed'
# Fixed limits, not settings (agreed: every call recorded, one batch a day, raw rows kept 14 days as the reports).
PACKED_MAX = 1_048_576  # the gzip's bytes
UNPACKED_MAX = 20_971_520  # what it may unpack to; no more than this is ever unpacked
ROWS_MOST = 30_000
LINE_MAX = 1_000  # characters of one row
PER_DAY = 4  # batches one account may send in a day, refused ones counted too; apart from the reports' own limits
STORE_MB = 512  # all batches on the site; apart from the reports' store
BAD_PERCENT = 1  # more bad rows than this: the whole batch is refused

HEADER = ('report_id', 'kind', 'occurred_at', 'taken_at', 'app_version', 'app_build', 'android_sdk', 'device')
FIELDS = HEADER + ('clock_offset_s', 'rows_dropped', 'speed')
OFFSET = re.compile(r'-?\d{1,9}')
COUNT = re.compile(r'\d{1,9}')

# ---------- one row: every field, its check ----------
FIXED_CALLS = ('mail', 'mail_file', 'signin:token', 'signin:revoke', 'other')
METHOD = re.compile(r'(erpnext_drive_integrations|frappe|hrms)\.[a-z0-9_.]{1,110}')
# The app's request IDs are random UUIDs; nothing looser, so no record name can stand in for one.
REQUEST_ID = re.compile(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}')
CALL_ENDS = ('no_answer', 'unsafe', 'past_limit', 'held')
WAIT_ENDS = ('done', 'refused', 'past_limit', 'dropped')
NETS = ('wifi', 'mobile', 'other', 'none')
BANDS = ('unknown', 'under_1', '1_to_5', '5_to_20', '20_to_100', 'over_100')  # megabits a second, as the phone estimates
ERRORS = ('SocketTimeoutException', 'UnknownHostException', 'ConnectException', 'NoRouteToHostException',
          'PortUnreachableException', 'SocketException', 'InterruptedIOException', 'EOFException', 'ProtocolException',
          'SSLException', 'SSLHandshakeException', 'SSLProtocolException', 'SSLPeerUnverifiedException', 'IOException',
          'SecurityException', 'NotJoined', 'other')
LONGEST_MS = 40 * 24 * 3600 * 1000
LARGEST = 10_000_000_000


def _whole(low, high):
    return lambda v: type(v) is int and low <= v <= high


def _one_of(words):
    return lambda v: isinstance(v, str) and v in words


def _call(value):
    return isinstance(value, str) and (value in FIXED_CALLS or bool(METHOD.fullmatch(value)))


def _request_id(value):
    return isinstance(value, str) and bool(REQUEST_ID.fullmatch(value))


MS, SIZE, FLAG, AT = _whole(0, LONGEST_MS), _whole(0, LARGEST), _whole(0, 1), _whole(1, 10 ** 14)
# {kind of row: (fields always there, fields left out when unknown)}
ROWS = {
    'call': ({'call': _call, 'at': AT, 'ms': MS, 'up': SIZE, 'down': SIZE, 'sent': FLAG, 'net': _one_of(NETS),
              'metered': FLAG, 'band': _one_of(BANDS), 'private': FLAG, 'open': FLAG},
             {'id': _request_id, 'turn': MS, 'connect': MS, 'out': MS, 'first': MS, 'status': _whole(100, 599),
              'end': _one_of(CALL_ENDS), 'err': _one_of(ERRORS), 'signal': _whole(0, 4)}),
    'wait': ({'call': _call, 'id': _request_id, 'at': AT, 'waited': MS, 'end': _one_of(WAIT_ENDS), 'offline': FLAG,
              'open': FLAG}, {}),
}


def row_ok(row):
    """Whether a row holds its kind's fields and nothing else, each as its check says."""
    if not isinstance(row, dict) or not isinstance(row.get('k'), str) or row['k'] not in ROWS:
        return False
    needed, more = ROWS[row['k']]
    if any(key not in row for key in needed) or row['k'] == 'call' and 'status' not in row and 'end' not in row:
        return False
    return all(key == 'k' or (key in needed or key in more) and (needed.get(key) or more[key])(value)
               for key, value in row.items())


def unpack(text):
    """The rows' text from the upload's `speed` (base64 of gzip, one or more members), never unpacking past the cap."""
    if len(text) > (PACKED_MAX + 2) // 3 * 4:
        raise ReportError('The speed records may be at most 1 MB.', 'report_too_large')
    try:
        packed = base64.b64decode(text, validate=True)
        with GzipFile(fileobj=io.BytesIO(packed)) as unzipped:
            raw = unzipped.read(UNPACKED_MAX + 1)
    except (binascii.Error, ValueError, OSError, EOFError, zlib.error):
        raise ReportError('speed must be base64 of gzip.', 'report_invalid') from None
    if len(packed) > PACKED_MAX or len(raw) > UNPACKED_MAX or raw.count(b'\n') > ROWS_MOST:
        raise ReportError('The speed records unpack to more than a day can hold.', 'report_too_large')
    return raw


def check(fields, now):
    """(record, rows) of a speed batch from the upload's fields, or a refusal. The header goes by the reports' own checks
    (`test_report_rules.check`); a bad row is dropped and counted (`rows_bad`), more than 1 % of them refuse the batch."""
    extra = sorted(set(fields) - set(FIELDS))
    if extra:
        raise ReportError('A speed batch carries only ' + ', '.join(FIELDS) + '.', 'report_field_not_allowed')
    for name in ('clock_offset_s', 'rows_dropped', 'speed'):
        if fields.get(name) is not None and not isinstance(fields[name], str):
            raise ReportError(f'{name} must be text or null.', 'report_invalid')
    if fields.get('speed') is None or fields.get('rows_dropped') is None:
        raise ReportError('speed and rows_dropped are needed.', 'report_invalid')
    # The header as a report without a log and a screen, so its rules are written once.
    header, _, _, _ = rules.check({**{k: fields.get(k) for k in HEADER}, 'kind': 'request', 'screen_captured': '0',
                                   'screen_note': 'not_open', 'log': '', 'log_cut': '0'}, now)
    record = {k: header[k] for k in HEADER}
    record.update(kind=KIND,
                  clock_offset_s=int(rules._match('clock_offset_s', fields.get('clock_offset_s'), OFFSET, 'seconds') or 0),
                  rows_dropped=int(rules._match('rows_dropped', fields['rows_dropped'], COUNT, 'digits')))
    rows, bad = [], 0
    for line in unpack(fields['speed']).split(b'\n'):
        if not line:
            continue
        try:
            row = json.loads(line) if len(line) <= LINE_MAX else None
        except (ValueError, RecursionError):
            row = None
        if row_ok(row):
            rows.append(row)
        else:
            bad += 1
    if not rows or bad * 100 > BAD_PERCENT * (bad + len(rows)):
        raise ReportError('These speed records cannot be read.', 'report_invalid')
    record.update(calls=sum(r['k'] == 'call' for r in rows), waits=sum(r['k'] == 'wait' for r in rows), rows_bad=bad)
    return record, rows


# ---------- the join with the server's own trace, by request ID ----------
NEAR_MS = 10 * 60 * 1000  # a trace row further than this from the phone's call is another one's
OUTSIDE_SLOW_MS = 3_000


def join(rows, traces, offset_s=0):
    """Put the server's own time beside each row that has a trace row, and count the telling cases.

    `traces`: (request ID, call name, end on the server in epoch ms, server_ms or None). A resend keeps its request ID, so
    one ID can have several rows on both sides: each trace row goes to the nearest row in time, each row gets at most one
    (both in time order, so one pass is enough). A row that got one has `server_ms` (null when the server did not time
    it). Answers the counts over the calls: `matched`; `answer_lost` (the server answered, the phone saw no answer);
    `not_arrived` (the phone sent it, no row and no good answer: lost on the way in, or stopped at the gateway);
    `slow_outside` (on Wi-Fi, more than 3 seconds of it outside the server, its wait for a turn on the phone aside)."""
    mine = {}
    for row in sorted(rows, key=lambda r: r['at']):
        if 'id' in row:  # none: mail, not a call of this server's trace
            mine.setdefault((row['id'], row['call'], row['k']), []).append(row)
    taken = {}
    for request_id, call, at, server_ms in sorted(traces, key=lambda t: t[2]):
        for kind in ROWS:
            key = (request_id, call, kind)
            found, here = mine.get(key, ()), taken.get(key, 0)

            def gap(row):
                begin = row['at'] + offset_s * 1000
                return max(begin - at, at - begin - row.get('ms', 0), 0)

            while here + 1 < len(found) and gap(found[here + 1]) < gap(found[here]):
                here += 1
            if here < len(found) and gap(found[here]) <= NEAR_MS:
                found[here]['server_ms'] = server_ms
                here += 1
            taken[key] = here
    calls = [r for r in rows if r['k'] == 'call' and 'id' in r]
    hit = [r for r in calls if 'server_ms' in r]
    return {'matched': len(hit), 'answer_lost': sum('status' not in r for r in hit),
            'not_arrived': sum(r['sent'] and r.get('status', 599) >= 400 for r in calls if 'server_ms' not in r),
            'slow_outside': sum(r['net'] == 'wifi' and r['server_ms'] is not None
                                and r['ms'] - r.get('turn', 0) - r['server_ms'] > OUTSIDE_SLOW_MS for r in hit)}


SUMMARY = ('name', 'user', 'received_at', *HEADER, 'clock_offset_s', 'rows_dropped', 'calls', 'waits', 'rows_bad',
           'matched', 'answer_lost', 'not_arrived', 'slow_outside')


def summary(record):
    return {k: record.get(k) for k in SUMMARY}
