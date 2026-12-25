"""Writes the example files of the update list v2 (P198; integrations/desktop-client/CONTRACT.md, section 11), for every program that
reads such lists: the Windows client's updater (Go, `vectors_test.go`) and the thin client. Its keys are thrown away.

    python tests/desktop_update_vectors.py   ->  integrations/desktop-client/update/internal/wcu/testdata/list-v2.json

Each case breaks one rule only, so the order of a reader's checks does not matter. Written with AI assistance (Claude)."""
import base64
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_desktop_updates import BUILD, NOW, ROOT, SERIAL, Phone  # noqa: E402

from erpnext_drive_integrations.desktop_updates import rules  # noqa: E402

OUT = ROOT / 'integrations/desktop-client/update/internal/wcu/testdata/list-v2.json'
HOUR, DAY = datetime.timedelta(hours=1), datetime.timedelta(days=1)
A, B, STRANGE = Phone(), Phone(), Phone()
FIRST = rules.phones_list('stand-in', SERIAL - 7200, [A.spki])
BOTH = rules.phones_list('stand-in', SERIAL - 3600, [A.spki, B.spki], FIRST)
ONLY_B = rules.phones_list('stand-in', SERIAL - 1800, [B.spki], BOTH)
CASES = []


def text_of(data):
    return (rules.shown_phones if 'phones' in data else rules.shown_release)(data)


def approve(phone, data, **more):
    more.setdefault('at', NOW - HOUR if 'phones' in data else NOW)
    return rules.approval(*phone.send(rules.PHONES if 'phones' in data else rules.RELEASE, more.pop('value', text_of(data)), **more))


def offer(**more):
    data = rules.release_list(BUILD, SERIAL, NOW)
    package = more.pop('package', {})
    data.update(more)
    data['package'] = dict(data['package'], **package)
    order = ['v', 'product', 'channel', 'serial', 'version', 'issued', 'expires', 'too_old_after', 'paused', 'paused_below', 'package']
    return {name: data[name] for name in order if name in data}


def link(data, phone, raw=None, **more):
    return raw or rules.written(data), approve(phone, data, **more)


def case(name, want, file, now=NOW, known=FIRST, last_serial=0, phones=None, **reader):
    """`phones`: the list of phones the reader keeps afterwards, also when the update list is refused."""
    entry = {'name': name, 'want': want, 'now': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'last_serial': last_serial,
             'product': 'stand-in', 'channel': 'stable', 'known_phones': known,
             'phones_after': rules.digest(rules.written(phones or known))}
    entry.update(reader)
    if isinstance(file, int):
        entry['zero_bytes'] = file      # a file of so many zero bytes, not written out here
    else:
        entry['file'] = base64.b64encode(file).decode()
    CASES.append(entry)


def file(data=None, approval=None, chain=(), phone=A, raw=None, **more):
    data = data or offer()
    return rules.publish(raw or rules.written(data), approval or approve(phone, data, **more), chain)


def signed_bytes(phone, body, document):
    """Any bytes, with a good signature."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    made = phone.key.sign(b'unformat-decision-v1\n' + document, ec.ECDSA(hashes.SHA256()))
    return rules.approval(base64.urlsafe_b64encode(document).decode(), base64.urlsafe_b64encode(made).decode(), body)


def unpack(approval):
    pad = approval['signed'] + '=' * (-len(approval['signed']) % 4)
    return base64.b64decode(approval['body']), base64.urlsafe_b64decode(pad)


def main():
    good = file()
    case('good: DER signature', 'ok', good)
    case('good: signature as r and s, 64 bytes', 'ok', file(pair=True))
    case('good: every field, paused', 'ok', file(offer(too_old_after='2027-01-31', paused=True, paused_below='1.1.0')))
    case('good: two steps of the chain', 'ok', file(phone=B, chain=[link(BOTH, A), link(ONLY_B, B)]), phones=ONLY_B)
    case('good: the reader knows a later list than the chain begins with', 'ok', file(phone=B, chain=[link(BOTH, A), link(ONLY_B, B)]),
         known=BOTH, phones=ONLY_B)
    case('good: the same serial again', 'ok', good, last_serial=SERIAL)
    case('good: the last second of the 60 days', 'ok', good, now=NOW + 60 * DAY)
    case('good: an unknown field in the signed request', 'ok', file(later='x'))

    case('too large', 'list_too_large', 2 * 1024 * 1024 + 1)
    head, line, data = good.split(b'\n')
    for name, bad in {
            'an empty file': b'', 'another first line': b'\n'.join([b'wc-update-v3', line, data]),
            'no approval': b'\n'.join([head, data]), 'a line break at the end': good + b'\n', 'cut off': good[:-1],
            'CR LF': good.replace(b'\n', b'\r\n'), 'a space in the second line': b'\n'.join([head, line.replace(b':', b': ', 1), data]),
            'chain is null': b'\n'.join([head, line.replace(b'"chain":[]', b'"chain":null'), data]),
            'a name twice in the list': b'\n'.join([head, line, b'{"v":2,' + data[1:]]),
            'an unknown field in the list': b'\n'.join([head, line, data[:-1] + b',"more":1}']),
            'paused written as false': b'\n'.join([head, line, data.replace(b'"package"', b'"paused":false,"package"')])}.items():
        case(name, 'list_damaged', bad)
    case('another v', 'list_damaged', file(offer(v=3)))

    for name, reader in {'another product': 'thinclient', 'the product in other letters': 'Stand-In'}.items():
        other = dict(FIRST, product=reader)
        case(name, 'list_product', good, known=other, product=reader)
    case('another channel', 'list_channel', good, known=dict(FIRST, channel='trial'), channel='trial')

    for name, change in {
            'serial zero': dict(serial=0), 'a version with a zero in front': dict(version='1.02'), 'one number is no version': dict(version='1'),
            'a date with an offset': dict(issued='2027-01-10T17:30:00+05:30'), 'a date with a fraction': dict(issued='2027-01-10T12:00:00.5Z'),
            'expires before issued': dict(expires='2027-01-09T12:00:00Z'), 'a last day that is none': dict(too_old_after='2027-02-30'),
            'paused_below is no version': dict(paused_below='all'), 'a path as package name': dict(package={'name': '../wc.zip'}),
            'size zero': dict(package={'size': 0}), 'a short sha256': dict(package={'sha256': 'ab' * 31 + 'a'}),
            'sha256 in capitals': dict(package={'sha256': 'AB' * 32}), 'a serial 2 days after the approval': dict(serial=SERIAL + 2 * 86400)}.items():
        changed = offer(**change)
        try:
            shown = text_of(changed)
        except ValueError:
            shown = 'x'
        case(name, 'list_invalid', file(changed, value=shown))

    case('past 60 days', 'list_expired', good, now=NOW + 60 * DAY + datetime.timedelta(seconds=1))
    case('the list says 90 days, the approval counts 60', 'list_expired', file(offer(expires='2027-04-10T12:00:00Z')), now=NOW + 61 * DAY)
    case('its own date is over', 'list_expired', file(offer(expires='2027-01-11T12:00:00Z')), now=NOW + 2 * DAY)
    case('approved 25 hours from now', 'list_not_yet', good, now=NOW - 25 * HOUR)
    case('issued 25 hours from now, approved today', 'list_not_yet', file(offer(issued='2027-01-11T13:00:00Z')))
    case('older than one already read', 'list_serial', good, last_serial=SERIAL + 1)

    case('a phone nobody trusts', 'approval_unknown', file(phone=STRANGE))
    case('a phone that was removed', 'approval_unknown', file(chain=[link(BOTH, A), link(ONLY_B, B)]), phones=ONLY_B)
    case('a phone that no link brings in', 'approval_unknown', file(phone=B))
    broken = approve(A, offer())
    flipped = base64.b64decode(broken['signature'] + '=' * (-len(broken['signature']) % 4), b'-_')
    broken['signature'] = base64.urlsafe_b64encode(flipped[:-1] + bytes([flipped[-1] ^ 1])).decode().rstrip('=')
    case('a changed signature', 'approval_unknown', file(approval=broken))

    case('approved for another list', 'approval_other', file(approval=approve(A, offer(serial=SERIAL - 1))))
    thin = dict(offer(), product='thinclient')
    case('approved for the thin client, same version and package', 'approval_other', file(approval=approve(A, thin)))
    for name, more in {
            'another call': dict(document={'method': 'erpnext_drive_integrations.custom_hr.api.leave_decide'}),
            'another settings page': dict(page='app'), 'the key of the phones': dict(key_='phones'),
            'not started on a computer': dict(computer_request=None), 'another request ID': dict(request_id='r-2'),
            'body_sha256 of another body': dict(document={'body_sha256': '0' * 64}), 'no user': dict(document={'user': ''}),
            'the text and a line more': dict(value=text_of(offer()) + '\nmore')}.items():
        if 'key_' in more:
            case(name, 'approval_other', file(approval=rules.approval(*A.send(rules.PHONES, text_of(offer())))))
        else:
            case(name, 'approval_other', file(**more))

    body, document = unpack(approve(A, offer()))

    def resigned(new):
        return signed_bytes(A, new, document.replace(rules.digest(body).encode(), rules.digest(new).encode()))
    for name, approval in {
            'a name twice in the request': resigned(b'{"page":"app",' + body[1:]), 'bytes behind the request': resigned(body + b' '),
            'an object inside the request': resigned(body[:-1] + b',"x":{}}'), 'broken UTF-8 in the request': resigned(body.replace('ö'.encode(), b'\xff')),
            'a name twice in the signed document': signed_bytes(A, body, b'{"method":"x",' + document[1:]),
            'a signing time without a zone': approve(A, offer(), document={'signed_at': '2027-01-10T12:00:00'}),
            'a request over 32 KiB': approve(A, offer(), reason='x' * 33000),
            'body is no base64': dict(approve(A, offer()), body='*')}.items():
        case(name, 'approval_damaged', file(approval=approval))
    case('the phone says its clock is over a day wrong', 'approval_clock', file(document={'clock_offset_s': 86401}))
    case('the clock difference as text', 'approval_clock', file(document={'clock_offset_s': '2'}))

    case('a step of the chain is missing', 'chain_broken', file(phone=B, chain=[link(ONLY_B, B)]))
    for name, change in {
            'phones for another product': dict(product='thinclient'), 'phones for another channel': dict(channel='trial'),
            'phones not in order': dict(phones=sorted(BOTH['phones'], reverse=True)), 'the same phone twice': dict(phones=[A.spki, A.spki]),
            'no phone is left': dict(phones=[]), 'a key that is none': dict(phones=['AAAA'])}.items():
        changed = dict(BOTH, **change)
        case(name, 'chain_broken', file(chain=[link(changed, A, value='x' if name == 'a key that is none' else text_of(changed))]))
    case('a space in a list of phones', 'chain_broken', file(chain=[link(BOTH, A, raw=rules.written(BOTH) + b' ')]))
    with_thief = rules.phones_list('stand-in', SERIAL - 3600, [A.spki, STRANGE.spki], FIRST)
    case('a phone lets itself in', 'approval_unknown', file(phone=STRANGE, chain=[link(with_thief, STRANGE)]))
    case('approved for other phones', 'approval_other', file(chain=[(rules.written(with_thief), approve(A, BOTH))]))
    case('a good chain, and then an expired list', 'list_expired', file(phone=B, chain=[link(BOTH, A)]), now=NOW + 61 * DAY, phones=BOTH)

    OUT.write_text(json.dumps({'about': 'CONTRACT.md, section 11. Made by tests/desktop_update_vectors.py.', 'cases': CASES}, indent=1) + '\n',
                   'utf-8', newline='\n')
    print(len(CASES), 'cases:', ' '.join(sorted({c['want'] for c in CASES})))


if __name__ == '__main__':
    main()
