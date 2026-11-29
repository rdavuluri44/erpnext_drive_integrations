"""Cameras (P87): the ERP side. Who may watch is checked here, on every request.

- `authorize_stream` is called by the ERP's web server (nginx `auth_request`, see
  `deployment/erp/frappe.conf.template`) before it forwards a `/cameras/stream/...` request to the recorder. It
  answers 200 with the one recorder address that request may reach and the recorder's sign-in header, or
  401/403/404. The browser never sees either header.
- `day` gives the Cameras page the hours with recordings and the alerts of one day.

Administrators only for now (owner, 29 November 2026): the role in `cloud_cameras.role`, default System Manager.
"""
import time

import frappe
from werkzeug.wrappers import Response

from erpnext_drive_integrations.cameras import recorder, rules

TOKEN_KEY = 'cloud_cameras_recorder_token'


def config():
    """Checked settings, or None when this site has no cameras. Wrong settings are logged once per call site
    by the caller's error, never with a value."""
    return rules.settings(frappe.conf.get('cloud_cameras'), frappe.conf.get('cloud_features') or {})


def allowed(settings=None):
    settings = settings if settings is not None else config()
    return frappe.session.user != 'Guest' and rules.may_watch(frappe.get_roles(), settings)


def token(settings, client=None):
    """The recorder token, kept in the cache until shortly before it expires; never returned to a browser."""
    cached = frappe.cache().get_value(TOKEN_KEY)
    if cached:
        return cached
    value, expiry = (client or recorder.Recorder(settings)).login()
    lifetime = int(expiry - time.time() - recorder.RENEW_BEFORE)
    frappe.cache().set_value(TOKEN_KEY, value, expires_in_sec=max(60, lifetime))
    return value


def _plain(status):
    answer = Response('', status=status)
    answer.headers['Cache-Control'] = 'no-store'
    return answer


@frappe.whitelist(methods=['GET'])
def authorize_stream():
    """For the web server only (it is not reachable as a camera address: the browser's request goes to
    /cameras/stream/..., and this check is an internal subrequest). nginx passes 401 and 403 on to the browser and
    turns any other refusal into 500, so "not set up here" is 403 too."""
    try:
        settings = config()
    except rules.SettingsError:
        frappe.log_error(title='Cameras: site settings are wrong')
        return _plain(403)
    if not settings:
        return _plain(403)
    if frappe.session.user == 'Guest':
        return _plain(401)
    if not rules.may_watch(frappe.get_roles(), settings):
        return _plain(403)
    target = rules.upstream(frappe.get_request_header('X-Original-URI') or '', settings)
    if not target:
        return _plain(403)
    try:
        bearer = token(settings)
    except recorder.RecorderError:
        frappe.log_error(title='Cameras: the ERP could not sign in to the recorder')
        return _plain(503)
    answer = _plain(200)
    answer.headers['X-Camera-Upstream'] = target
    answer.headers['X-Camera-Authorization'] = 'Bearer ' + bearer
    return answer


@frappe.whitelist(methods=['GET'])
def day(camera, start):
    """Hours with recordings and the alerts of one day (start: the viewer's midnight, epoch seconds)."""
    settings = config()
    if not allowed(settings):
        frappe.throw('Not permitted', frappe.PermissionError)
    if camera not in settings['cameras']:
        frappe.throw('Unknown camera')
    try:
        begin, end = rules.day_window(int(start))
    except (TypeError, ValueError):
        frappe.throw('Wrong day')
    client = recorder.Recorder(settings)
    try:
        bearer = token(settings, client)
        hours = client.hours_with_recordings(bearer, camera, begin, end)
        alerts = client.alerts(bearer, [camera], begin, end)
    except recorder.RecorderError as error:
        if error.status == 401:
            frappe.cache().delete_value(TOKEN_KEY)
        frappe.throw('The camera recorder could not be reached. Try again in a minute.')
    return {
        'hours': [{'start': h, 'seconds': s, 'play': rules.playlist(camera, h, h + 3600)} for h, s in hours],
        'alerts': [dict(a, play=rules.playlist(camera, max(begin, a['start'] - 5), a['end'] + 5))
                   for a in alerts if a['camera'] == camera],
    }
