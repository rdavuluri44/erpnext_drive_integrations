"""The app's download page, open before the person has a key (P143; owner, 1 December 2026: "show QR over there. note
that the user wouldn't have generated key when he access this page").

The app is given out from our own server, not through chat apps. A new person has no passkey yet, so the page and the
file open without signing in; the proxy lets exactly these two addresses past the sign-in gateway (GET only;
`deployment/config/proxy/cloud-native-clients.yaml`).

* `/app-download`: the current release (the version the admin marked current in Phone App Settings), its SHA-256, a QR
  code for the page's own address (so a printed QR always leads to the newest release), the download button and
  short install steps. Nothing about people or sites. Without a current release, or when the file is missing or does
  not match its SHA-256, the page says so and offers nothing.
* `/app-download/app.apk`: the file itself, served by the web server from the site's private folder `app-release/`
  (X-Accel-Redirect, so a broken download resumes with a range request), only when it matches the SHA-256 the owner
  entered. The APK carries no secrets and the app itself needs a sign-in, so it is safe to serve openly.

Both are limited per address and hour (`app_download_per_hour`): a whole site behind one connection downloads at
once on its first day. The address is the phone's own: the web server in front of the ERP takes it from the proxy's
X-Forwarded-For, trusting only the proxy's network (UPSTREAM_REAL_IP_ADDRESS in the ERP stack). Without Frappe's rate
limiter the two addresses refuse every request and log why, rather than serve unlimited. Publishing a release:
docs/sop/app-release.md.
"""
import hashlib
import html
import io
import os
import re

import frappe

FOLDER = 'app-release'
PAGE_PATH = '/app-download'
FILE_PATH = '/app-download/app.apk'
APK_TYPE = 'application/vnd.android.package-archive'
NAME = re.compile(r'[0-9A-Za-z][0-9A-Za-z.+-]{0,39}')


def file_name(version):
    """The release file for a version: `app-<version>.apk` in the private folder."""
    return f'app-{version}.apk' if version and NAME.fullmatch(version) else None


def _folder():
    return frappe.get_site_path('private', FOLDER)


MISMATCH_LOG_SECONDS = 3600  # a file that does not match is logged at most once an hour


def sha256_of(path):
    """The file's SHA-256, kept while its size, times and inode stay the same (a replaced file is read again)."""
    stat = os.stat(path)
    key = (f'custom_hr:app-release:{hashlib.sha256(path.encode()).hexdigest()}:{stat.st_size}:{stat.st_mtime_ns}:'
           f'{stat.st_ctime_ns}:{stat.st_ino}')
    cached = frappe.cache.get_value(key)
    if cached:
        return cached
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    value = digest.hexdigest()
    frappe.cache.set_value(key, value, expires_in_sec=30 * 24 * 3600)
    return value


def current_release():
    """{'version', 'sha256', 'size', 'name'} of the release offered, or None: none marked current, the file missing,
    or a file that does not match the SHA-256 the owner entered (then the admin is told through the error log)."""
    from erpnext_drive_integrations.custom_hr import app_settings
    values = app_settings.values()
    version, expected = values['latest_app_version'], values['latest_app_sha256']
    name = file_name(version)
    if not name or not expected:
        return None
    path = os.path.join(_folder(), name)
    if not os.path.isfile(path):
        return None
    found = sha256_of(path)
    if found != expected:
        logged = f'custom_hr:app-release-mismatch:{name}'
        if not frappe.cache.get_value(logged):
            frappe.cache.set_value(logged, 1, expires_in_sec=MISMATCH_LOG_SECONDS)
            frappe.log_error(title='The app release file does not match its SHA-256', message=name)
        return None
    return {'version': version, 'sha256': found, 'size': os.path.getsize(path), 'name': name}


def qr_svg(text, title='QR code for this page'):
    """The QR code of `text` as inline SVG, or None when the QR library is missing (the page then shows the address)."""
    try:
        import pyqrcode
    except ImportError:
        return None
    stream = io.BytesIO()
    pyqrcode.create(text, error='M').svg(stream, scale=6, background='#ffffff', module_color='#000000',
                                         xmldecl=False, svgns=True, title=title)
    return stream.getvalue().decode()


def page_html(release, page_url, file_url, qr):
    """The whole page, self-contained (no scripts, no outside files: the page opens before sign-in, so nothing behind
    the sign-in gateway may be needed)."""
    esc = html.escape
    if release:
        size = f'{release["size"] / (1024 * 1024):.1f} MB'
        body = (f'<p class="v">Version {esc(release["version"])} &middot; {esc(size)}</p>'
                f'<p><a class="b" href="{esc(file_url)}" download>Download the app</a></p>'
                '<ol><li>Tap <b>Download the app</b>.</li>'
                '<li>Open the downloaded file. If the phone asks, allow installing from this browser for this once.</li>'
                '<li>Open the app and sign in. You set up your passkey there, the first time.</li></ol>'
                f'<p class="s">SHA-256 of the file (to compare with what HR gave you):<br><code>{esc(release["sha256"])}</code></p>')
    else:
        body = '<p class="v">No release is offered at the moment. Please ask HR or the admin.</p>'
    code = qr or f'<p><code>{esc(page_url)}</code></p>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer">'
            '<title>Download the app</title><style>'
            'body{font-family:system-ui,sans-serif;max-width:560px;margin:32px auto;padding:0 16px;font-size:18px;'
            'line-height:1.5;color:#111;background:#fff}h1{font-size:26px}.v{font-weight:600}'
            '.b{display:inline-block;background:#0b3d91;color:#fff;padding:12px 20px;border-radius:8px;'
            'text-decoration:none;font-weight:700}.q svg{width:220px;height:220px}.s{font-size:14px;color:#333}'
            'code{word-break:break-all}</style></head><body><h1>Download the app</h1>'
            f'{body}<div class="q"><p>Or scan this on the phone:</p>{code}</div></body></html>')


def _limit():
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value('app_download_per_hour')


def _limited(fn):
    """Per address and hour (Frappe's rate limit keys a guest by address), with the setting read at every call.
    Without the rate limiter, every request is refused and the reason logged: the page is open to anyone, so it is
    never served unlimited."""
    import functools
    try:
        from frappe.rate_limiter import rate_limit
    except ImportError:
        @functools.wraps(fn)
        def refused(*args, **kwargs):
            frappe.log_error(title='The app download is refused: Frappe\'s rate limiter is missing')
            frappe.throw('The download is not available at the moment.', frappe.PermissionError)
        return refused
    return rate_limit(limit=_limit, seconds=3600, methods=['GET'], ip_based=True, user_based=False)(fn)


@frappe.whitelist(allow_guest=True, methods=['GET'])
@_limited
def page():
    """`/app-download`, public (the proxy sends exactly that path, GET only, here)."""
    from werkzeug.wrappers import Response
    from frappe.utils import get_url
    release = current_release()
    page_url = get_url(PAGE_PATH)
    text = page_html(release, page_url, FILE_PATH, qr_svg(page_url))
    response = Response(text, status=200, mimetype='text/html')
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Content-Security-Policy'] = ("default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                                                   "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@frappe.whitelist(allow_guest=True, methods=['GET'])
@_limited
def file():
    """`/app-download/app.apk`, public: the current release, only when it matches its SHA-256; 404 otherwise."""
    from werkzeug.wrappers import Response
    from frappe.utils.response import send_private_file
    release = current_release()
    if not release:
        return Response('Not found\n', status=404, mimetype='text/plain')
    response = send_private_file(f'{FOLDER}/{release["name"]}')
    response.mimetype = APK_TYPE
    response.headers['Content-Disposition'] = f'attachment; filename="{release["name"]}"'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response
