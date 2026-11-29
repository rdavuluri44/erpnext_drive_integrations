"""The few calls the ERP makes to the recorder (Frigate 0.18) for the Cameras page (P87). No Frappe here.

The ERP signs in with its own recorder account (Frigate role `viewer`: it can watch, not change settings) and
keeps the token until shortly before it expires. Frigate has no API keys; its login answers with a cookie
`frigate_token` (a signed token that also works as `Authorization: Bearer`). No password or token value is ever
put into an error or a log line.

TLS: the recorder answers with its own certificate on a private or tailnet address (`rules.recorder_url`), so
the certificate is not checked by name; the tailnet authenticates the machine (decision log, 29 November 2026).
"""
import base64
import json
import time
import urllib.parse

TOKEN_COOKIE = 'frigate_token'
RENEW_BEFORE = 600


class RecorderError(Exception):
    """The recorder refused or could not be reached; the message never contains a credential."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def token_expiry(token):
    """Expiry (epoch seconds) read from the token's own claims; 0 if it cannot be read."""
    try:
        payload = token.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        return int(claims.get('exp') or 0)
    except (IndexError, ValueError, TypeError):
        return 0


class Recorder:
    def __init__(self, config, send=None, timeout=15, now=time.time):
        self.url, self._user, self._password = config['recorder_url'], config['recorder_user'], config['recorder_password']
        self._send = send or self._requests
        self.timeout, self.now = timeout, now

    def _requests(self, method, url, headers, body, timeout):
        import requests
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        try:
            answer = requests.request(method, url, headers=headers, data=body, timeout=timeout, verify=False,
                                      allow_redirects=False)
        except requests.RequestException:
            raise RecorderError('The camera recorder could not be reached.')
        return answer.status_code, {'cookies': answer.cookies.get_dict()}, answer.content

    def login(self):
        """A fresh token and its expiry."""
        body = json.dumps({'user': self._user, 'password': self._password}).encode()
        headers = {'Content-Type': 'application/json', 'X-CSRF-TOKEN': '1'}
        status, answer_headers, _ = self._send('POST', self.url + '/api/login', headers, body, self.timeout)
        if status != 200:
            raise RecorderError('The camera recorder refused the ERP\'s sign-in (%s).' % status, status)
        token = (answer_headers.get('cookies') or {}).get(TOKEN_COOKIE)
        expiry = token_expiry(token) if token else 0
        if not token or expiry <= self.now() + RENEW_BEFORE:
            raise RecorderError('The camera recorder gave no usable sign-in token.')
        return token, expiry

    def get(self, token, path, params=None):
        query = ('?' + urllib.parse.urlencode(params)) if params else ''
        headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}
        status, _, content = self._send('GET', self.url + path + query, headers, None, self.timeout)
        if status >= 400:
            raise RecorderError('The camera recorder answered %s.' % status, status)
        try:
            return json.loads(content or b'null')
        except ValueError:
            raise RecorderError('The camera recorder sent an answer that is not JSON.')

    def hours_with_recordings(self, token, camera, start, end):
        """[(hour start, seconds recorded)] between start and end, from Frigate's recording list."""
        rows = self.get(token, '/api/%s/recordings' % camera, {'after': int(start), 'before': int(end)}) or []
        hours = {}
        for row in rows if isinstance(rows, list) else []:
            try:
                begin, finish = float(row['start_time']), float(row['end_time'])
            except (KeyError, TypeError, ValueError):
                continue
            hour = int(begin // 3600 * 3600)
            hours[hour] = hours.get(hour, 0) + max(0.0, finish - begin)
        return sorted((hour, round(seconds)) for hour, seconds in hours.items())

    def alerts(self, token, cameras, start, end, limit=50):
        """Frigate review items of severity "alert" (people, cars) between start and end, newest first."""
        rows = self.get(token, '/api/review', {'cameras': ','.join(cameras), 'severity': 'alert',
                                               'after': int(start), 'before': int(end), 'limit': int(limit)}) or []
        items = []
        for row in rows if isinstance(rows, list) else []:
            try:
                begin = float(row['start_time'])
                finish = float(row.get('end_time') or begin + 30)
            except (KeyError, TypeError, ValueError):
                continue
            labels = (row.get('data') or {}).get('objects') or []
            items.append({'camera': row.get('camera'), 'start': int(begin), 'end': int(finish) + 1,
                          'labels': sorted({str(x).split('-')[0] for x in labels if isinstance(x, str)})[:6]})
        return sorted(items, key=lambda x: x['start'], reverse=True)
