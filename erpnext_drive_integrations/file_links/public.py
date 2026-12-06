"""The link page's open calls (P182): no sign-in, POST only, each named in the proxy's route file
(`deployment/config/proxy/cloud-native-clients.yaml`). The page `www/file_link` calls them with the link's secret
from the address's fragment.

A refusal is an ordinary answer `{ok: false, code, message}`, never an error: the record's row and the count of
wrong codes are saved with it. Nothing here answers Drive's address, its token, or the place of the file.
"""
import urllib.parse

import frappe

from erpnext_drive_integrations.file_links import service


@frappe.whitelist(allow_guest=True, methods=['POST'])
def look(token=None):
    """Answers {ok: true, name, size, valid_until, needs_code, sent_to, downloads_left, always_latest, notice}, or
    {ok: false, code, message} with not_available, rate_limited, link_not_found, link_ended, link_revoked,
    link_locked or download_limit."""
    return service.look(token)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def send_code(token=None):
    """Mails a one-time code to the recipient's address on the link. Answers {ok: true, sent_to, minutes}, or
    {ok: false, code, message} with those of `look`, code_not_needed or mail_failed."""
    return service.send_code(token)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def download(token=None, code=None):
    """The file itself (always as a download, never shown inside this site), or {ok: false, code, message} with
    those of `look`, code_needed, code_expired, wrong_code (with tries_left), file_changed, file_gone,
    file_too_large or drive_unavailable."""
    answer = service.download(token, code)
    if not answer.get('ok'):
        return answer
    return _file_response(answer['file'], answer['name'], answer['size'])


def _file_response(spool, name, size):
    """The spool as the answer, sent in pieces and closed (and with that deleted) when the answer is done. Always
    `application/octet-stream` as an attachment, so no file is ever rendered on this site's address."""
    from werkzeug.wrappers import Response
    from werkzeug.wsgi import wrap_file
    response = Response(wrap_file(frappe.local.request.environ, spool), mimetype='application/octet-stream',
                        direct_passthrough=True)
    response.headers['Content-Length'] = str(int(size))
    response.headers['Content-Disposition'] = "attachment; filename*=UTF-8''" + urllib.parse.quote(name, safe='')
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response
