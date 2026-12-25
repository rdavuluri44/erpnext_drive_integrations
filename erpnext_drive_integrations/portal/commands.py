"""The administrators' commands for the Desk's command box (P198, third build; owner, 25 December 2026).

A System Manager keeps them on the page "Commands": Name, Page it opens, Who sees it (a role; "All" is everyone). A
command only opens a page of one of our own applications; there are no scripts. The server checks the address when the
page is saved and again each time it hands the commands out, gives a person only those of their roles whose application
they see, and the Desk checks each address once more by the rule it uses for every link (`deskLink`,
www/place_holder.html). A command grants nothing: the page it opens decides who may read it.

An address is written as the browser shows it: https://<one of our sites>/…, or only the path for a page of the business
system. It is kept as typed and read here into {site, path}: `site` the Desk's id of the application, '' for the business
system. Refusal: `NotOurPage` (HTTP 417), "Only pages of our own apps can be opened. Nothing was saved."
"""
import re
from urllib.parse import unquote, urlsplit

import frappe

NOT_OURS = 'Only pages of our own apps can be opened. Nothing was saved.'
MOST = 200  # commands handed to one person's Desk
ERP = 'erp.example.com'
SITES = {'drive.example.com': 'drive', 'mail.example.com': 'mail', 'dms.example.com': 'dms'}
# Our own pages that are applications (or tabs of one) on the business system's address.
PAGES = {'/admin-board': 'admin', '/admin-alerts': 'admin', '/private-network': 'admin', '/thin-clients': 'admin',
         '/cameras': 'cameras', '/thin-client-web-sites': 'thin-client-web-sites'}
OWN = re.compile(r'/(desk/|insights(/|$))')


class NotOurPage(frappe.ValidationError):
    pass


def _chat_host():
    value = frappe.conf.get('cloud_chat_web_url')
    found = re.fullmatch(r'https://([A-Za-z0-9.-]+)/?', value.strip()) if isinstance(value, str) else None
    return found.group(1).lower() if found else ''


def target(page):
    """{'site', 'path'} for an address of one of our own applications, else None."""
    if not isinstance(page, str):
        return None
    page = page.strip()
    if not page or len(page) > 2000 or re.search(r'[\s\\\x00-\x1f\x7f]', page):
        return None
    try:
        parts = urlsplit(page)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme or parts.netloc:
        host = (parts.hostname or '').lower()
        # no other port, no name or password in front of the host
        if parts.scheme != 'https' or parts.netloc.lower() not in (host, host + ':443') or port not in (None, 443):
            return None
    else:
        host = ERP
        if not page.startswith('/'):
            return None
    path = parts.path or '/'
    # "/desk/../api" is not a page of the Desk for a browser; also not when the dots are written as %2e.
    if not path.startswith('/') or path.startswith('//') or any(unquote(x) in ('.', '..') for x in path.split('/')):
        return None
    whole = path + ('?' + parts.query if parts.query else '') + ('#' + parts.fragment if parts.fragment else '')
    if host == ERP:
        if OWN.match(path):
            return {'site': '', 'path': whole}
        return {'site': PAGES[path], 'path': whole} if path in PAGES else None
    site = SITES.get(host) or ('chat' if host == _chat_host() else '')
    return {'site': site, 'path': whole} if site else None


def _app_seen(found, apps):
    if found['site']:
        return any(a['id'] == found['site'] and not a.get('no_mailbox') for a in apps)
    if re.match(r'/insights(/|$|\?|#)', found['path']):
        return any(str(a['url']).split('?')[0] == '/insights' for a in apps)
    return any(str(a['url']).startswith('/desk/') for a in apps)


def for_desk(apps, user=None):
    """[{name, site, path}] for the command box of this person, whose applications are `apps`."""
    user = user or frappe.session.user
    rows = frappe.get_all('Desk Command', filters={'parent': 'Commands', 'parenttype': 'Commands'},
                          fields=['command_name', 'page', 'role'], order_by='idx asc')
    if not rows:
        return []
    mine = set(frappe.get_roles(user))
    out = []
    for row in rows:
        found = target(row.page) if row.role and row.role in mine else None
        if not found or not row.command_name or not _app_seen(found, apps):
            continue
        entry = {'name': row.command_name, **found}
        if entry not in out:
            out.append(entry)
    return out[:MOST]
