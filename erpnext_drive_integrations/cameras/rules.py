"""Cameras (P87): every decision about who may watch what, and which recorder address a request may reach.

No Frappe here, so it is tested on its own. The recorder (Frigate) is never published: the ERP's web server
forwards only the requests these rules allow, after the ERP has checked the person (see `api.authorize_stream`).

Owner, 29 November 2026: administrators only for now; play only (nothing to download); recordings are kept as
long as the recorder's storage allows (set in `integrations/frigate/config.yml`, not here).
"""
import ipaddress
import re
import urllib.parse

PREFIX = '/cameras/stream/'
DEFAULT_ROLE = 'System Manager'
NAME = re.compile(r'[a-z0-9_]{1,64}')
TIME = r'\d{9,11}(?:\.\d{1,6})?'
# Recordings: Frigate's HLS playlists and their pieces, nothing else under /vod/ (its clip.mp4, export and raw
# recording addresses are download addresses and live elsewhere, so they never match).
VOD = re.compile(r'vod/(?P<camera>[a-z0-9_]{1,64})/start/(?P<start>' + TIME + r')/end/(?P<end>' + TIME + r')/'
                 r'(?P<file>(?:master|index)\.m3u8|[A-Za-z0-9-]{1,48}\.(?:m3u8|m4s|mp4))')
# Live view: go2rtc's MSE socket for one named stream.
LIVE = re.compile(r'live/mse/api/ws')
# Still picture for the camera list.
LATEST = re.compile(r'api/(?P<camera>[a-z0-9_]{1,64})/latest\.(?:jpg|webp)')
LONGEST_PLAYBACK = 24 * 3600


class SettingsError(ValueError):
    """The site's camera settings are missing or wrong; the message names no secret."""


def settings(raw, features=None):
    """Checked camera settings from site config `cloud_cameras`, or None when cameras are not set up here.

    {"recorder_url": "https://100.64.0.10:8971", "recorder_user": "...", "recorder_password": "...",
     "role": "System Manager", "cameras": {"cam1": {"title": "Front gate", "live": "cam1_sub"}}}
    """
    if not raw or (features or {}).get('cameras') is False:
        return None
    if not isinstance(raw, dict):
        raise SettingsError('cloud_cameras must be an object.')
    url = recorder_url(raw.get('recorder_url'))
    user, password = raw.get('recorder_user'), raw.get('recorder_password')
    if not (isinstance(user, str) and re.fullmatch(r'[A-Za-z0-9._-]{1,64}', user)):
        raise SettingsError('cloud_cameras.recorder_user is missing or not a plain user name.')
    if not (isinstance(password, str) and 12 <= len(password) <= 256):
        raise SettingsError('cloud_cameras.recorder_password is missing or too short.')
    role = raw.get('role') or DEFAULT_ROLE
    if not (isinstance(role, str) and 0 < len(role) <= 140):
        raise SettingsError('cloud_cameras.role must be a role name.')
    cameras = {}
    for name, item in (raw.get('cameras') or {}).items():
        item = item if isinstance(item, dict) else {}
        live = item.get('live') or name
        if not (NAME.fullmatch(name) and NAME.fullmatch(live)):
            raise SettingsError('Camera and stream names may hold only a-z, 0-9 and _.')
        title = item.get('title') if isinstance(item.get('title'), str) else name
        cameras[name] = {'name': name, 'title': title.strip()[:80] or name, 'live': live}
    if not cameras:
        raise SettingsError('cloud_cameras.cameras lists no camera.')
    return {'recorder_url': url, 'recorder_user': user, 'recorder_password': password, 'role': role,
            'cameras': cameras}


def recorder_url(value):
    """https://<private or tailnet IP>:<port>, no path. An IP literal keeps the web server from resolving names,
    and a private address keeps the recorder off the internet (its TLS certificate is its own; see README)."""
    if not isinstance(value, str):
        raise SettingsError('cloud_cameras.recorder_url is missing.')
    parts = urllib.parse.urlsplit(value)
    try:
        address = ipaddress.ip_address(parts.hostname or '')
    except ValueError:
        raise SettingsError('cloud_cameras.recorder_url must use an IP address, not a name.')
    tailnet = ipaddress.ip_network('100.64.0.0/10')
    if parts.scheme != 'https' or parts.path not in ('', '/') or parts.query or parts.fragment or parts.username:
        raise SettingsError('cloud_cameras.recorder_url must be https://<address>:<port> and nothing more.')
    if address.version != 4 or not (address.is_private or address in tailnet) or address.is_loopback:
        raise SettingsError('cloud_cameras.recorder_url must be a private or tailnet IPv4 address.')
    if not parts.port:
        raise SettingsError('cloud_cameras.recorder_url must name its port.')
    return 'https://%s:%d' % (address, parts.port)


def may_watch(roles, config):
    return bool(config) and config['role'] in set(roles or ())


def upstream(original_uri, config):
    """The one recorder address this browser request may reach, or None (refused).

    `original_uri` is the request line's target as the web server received it (path and query)."""
    if not isinstance(original_uri, str) or len(original_uri) > 512 or not original_uri.startswith(PREFIX):
        return None
    path, _, query = original_uri[len(PREFIX):].partition('?')
    if '%' in path or '..' in path or '//' in path:
        return None
    cameras = config['cameras']
    vod = VOD.fullmatch(path)
    if vod:
        start, end = float(vod['start']), float(vod['end'])
        if vod['camera'] not in cameras or not (0 < end - start <= LONGEST_PLAYBACK) or query:
            return None
        return config['recorder_url'] + '/' + path
    if LIVE.fullmatch(path):
        params = urllib.parse.parse_qs(query, keep_blank_values=True, strict_parsing=False)
        src = params.get('src') or []
        allowed = {c['live'] for c in cameras.values()}
        if len(src) != 1 or set(params) != {'src'} or src[0] not in allowed:
            return None
        return config['recorder_url'] + '/live/mse/api/ws?src=' + src[0]
    latest = LATEST.fullmatch(path)
    if latest:
        params = urllib.parse.parse_qs(query)
        height = params.get('height') or ['360']
        # `t` only defeats the browser's cache; it is not passed on.
        if latest['camera'] not in cameras or set(params) - {'height', 't'} or len(height) != 1 \
                or not re.fullmatch(r'\d{2,4}', height[0]) or not 90 <= int(height[0]) <= 1080:
            return None
        return config['recorder_url'] + '/' + path + '?height=' + height[0]
    return None


def playlist(camera, start, end):
    """The browser address that plays one stretch of recordings (HLS)."""
    return '%svod/%s/start/%d/end/%d/master.m3u8' % (PREFIX, camera, int(start), int(end))


def live_socket(camera):
    return '%slive/mse/api/ws?src=%s' % (PREFIX, camera['live'])


def still(camera, height=360):
    return '%sapi/%s/latest.jpg?height=%d' % (PREFIX, camera['name'], height)


def day_window(day_start, hours=24):
    """Start and end (epoch seconds) of one day in the viewer's time, given its start."""
    start = int(day_start)
    return start, start + hours * 3600
