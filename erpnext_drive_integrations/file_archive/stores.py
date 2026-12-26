"""The two stores of the archive (P397): a folder (a mounted share) or an S3 bucket. Without Frappe.

A store holds sealed copies under names of our own making (32 hex digits). No name of a person's file, and nothing a
person typed, ever becomes part of a path or an address.

Each store carries a mark with an id of its own, written once at the set-up. The ERP remembers both ids. A store without
its mark is not used: a share that is not mounted is an empty folder on this server's own disk, and a file "moved" there
would be lost with the server.

Written with AI assistance (Claude Code).
"""
import errno
import hashlib
import hmac
import os
import re
import socket
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests

CHUNK = 1024 * 1024
MARK = 'archive-store-id'
NAME = re.compile(r'[0-9a-f]{32}')
MARK_ID = re.compile(rb'[0-9a-f]{32}')
TIMEOUT = (10, 120)


class StoreError(Exception):
    """The store refused or did not answer. The text never carries a key or a file's name."""


class StoreMissing(StoreError):
    """The store is not there, or it is not the one that was set up."""


class StoreFull(StoreError):
    """No room left."""


class NoCopy(StoreError):
    """The store answers, and has no such copy."""


class SamePlace(ValueError):
    """Both stores are one place."""


def _place(name):
    if name == MARK:
        return name
    if not NAME.fullmatch(name):
        raise ValueError('name')
    return f'copies/{name[:2]}/{name}'


class FolderStore:
    def __init__(self, path):
        if not os.path.isabs(str(path)):
            raise ValueError('path')
        self.path = str(path)

    def _path(self, name):
        return os.path.join(self.path, *_place(name).split('/'))

    def device(self):
        """The disk or share the folder is on."""
        try:
            return os.stat(self.path).st_dev
        except OSError:
            raise StoreMissing('folder') from None

    def machines(self):
        """The names and addresses of the machine that serves the share; empty for a disk of this server."""
        try:
            with open('/proc/self/mountinfo', encoding='utf-8') as source:
                return _served_by(source.read(), os.path.realpath(self.path))
        except OSError:
            return set()

    def names(self):
        """The names of all copies."""
        try:
            for folder in sorted(os.listdir(os.path.join(self.path, 'copies'))):
                for name in sorted(os.listdir(os.path.join(self.path, 'copies', folder))):
                    if NAME.fullmatch(name):
                        yield name
        except FileNotFoundError:
            self.mark()     # nothing was ever kept here; or the share is not there
        except OSError as error:
            self._raise(error)

    def _raise(self, error):
        if isinstance(error, FileNotFoundError):
            raise (NoCopy('copy') if os.path.isdir(self.path) else StoreMissing('folder')) from None
        if error.errno in (errno.ENOSPC, errno.EDQUOT if hasattr(errno, 'EDQUOT') else errno.ENOSPC):
            raise StoreFull('full') from None
        raise StoreError(f'folder: {type(error).__name__}') from None

    def put(self, name, source, size):
        """Keep `size` bytes from the open file `source`. Whole or not at all: written beside, put to disk, renamed."""
        path = self._path(name)
        beside = path + '.part'       # one left by a step that was cut off is written over
        try:
            if name != MARK:
                self.mark()             # never make folders where the share is not mounted
            self.device()
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            with open(os.open(beside, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_BINARY', 0), 0o600), 'wb') as out:
                written = 0
                while block := source.read(CHUNK):
                    written += out.write(block)
                out.flush()
                os.fsync(out.fileno())
            if written != size:
                raise StoreError('folder: size')
            os.replace(beside, path)
            if os.name == 'posix':
                folder = os.open(os.path.dirname(path), os.O_RDONLY)
                try:
                    os.fsync(folder)
                finally:
                    os.close(folder)
        except OSError as error:
            self._raise(error)
        finally:
            try:
                os.unlink(beside)
            except OSError:
                pass

    def get(self, name):
        """The copy's bytes in pieces."""
        try:
            with open(self._path(name), 'rb') as source:
                if hasattr(os, 'posix_fadvise'):      # from the disk or the share, not from this server's memory
                    os.posix_fadvise(source.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                while block := source.read(CHUNK):
                    yield block
        except OSError as error:
            self._raise(error)

    def delete(self, name):
        """Remove the copy; one that is not there is fine, as long as the store itself is."""
        self.mark()
        for path in (self._path(name), self._path(name) + '.part'):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
            except OSError as error:
                self._raise(error)

    def mark(self):
        return _read_mark(self)

    def keeps_deleted(self):
        """Whether the store keeps what was deleted for a while; a folder cannot say (its snapshots are the NAS's)."""
        return None


class S3Store:
    """An S3 bucket, signed with AWS Signature Version 4 (path style, as MinIO, RustFS and Garage take it)."""

    def __init__(self, url, bucket, access_key, secret_key, region='us-east-1', prefix=''):
        parts = urllib.parse.urlsplit(str(url))
        if parts.scheme not in ('https', 'http') or not parts.hostname or parts.path.strip('/') or parts.query \
                or parts.username or not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', str(bucket)) \
                or not re.fullmatch(r'([A-Za-z0-9_-]+/)*[A-Za-z0-9_-]*', str(prefix)) or not (access_key and secret_key):
            raise ValueError('s3')
        self.base, self.host, self.bucket = f'{parts.scheme}://{parts.netloc}', parts.netloc, bucket
        self.machine = parts.hostname.lower()
        self.prefix = prefix.strip('/')
        self._access, self._secret, self.region = access_key, secret_key, region

    def headers(self, method, path, query, payload_sha256, now=None, extra=None):
        """The signed headers of one request."""
        now = now or datetime.now(timezone.utc)
        stamp, day = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
        signed = {'host': self.host, 'x-amz-content-sha256': payload_sha256, 'x-amz-date': stamp, **(extra or {})}
        names = ';'.join(sorted(signed))
        request = '\n'.join([method, path, query, *(f'{key}:{signed[key]}' for key in sorted(signed)), '', names,
                             payload_sha256])
        scope = f'{day}/{self.region}/s3/aws4_request'
        text = '\n'.join(['AWS4-HMAC-SHA256', stamp, scope, hashlib.sha256(request.encode()).hexdigest()])
        key = b'AWS4' + self._secret.encode()
        for part in (day, self.region, 's3', 'aws4_request'):
            key = hmac.new(key, part.encode(), hashlib.sha256).digest()
        signature = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
        signed.pop('host')
        return {**signed, 'Authorization': f'AWS4-HMAC-SHA256 Credential={self._access}/{scope},SignedHeaders={names},'
                                           f'Signature={signature}'}

    def _call(self, method, place, query='', body=None, sha256=hashlib.sha256(b'').hexdigest(), stream=False):
        path = '/' + '/'.join(part for part in (self.bucket, self.prefix if place else '', place) if part)
        try:
            answer = requests.request(method, self.base + path + (f'?{query}' if query else ''), data=body,
                                      headers=self.headers(method, path, query, sha256), stream=stream,
                                      allow_redirects=False, timeout=TIMEOUT)
        except requests.RequestException as error:
            raise StoreMissing(f's3: {type(error).__name__}') from None
        if 200 <= answer.status_code < 300:
            return answer
        code = _s3_code(answer)
        answer.close()
        if code == 'NoSuchKey':
            raise NoCopy('copy')
        if code == 'NoSuchBucket':
            raise StoreMissing('bucket')
        if answer.status_code == 507 or code in ('InsufficientStorage', 'QuotaExceeded', 'XMinioStorageFull'):
            raise StoreFull('full')
        raise StoreError(f's3: {answer.status_code} {code}')

    def put(self, name, source, size):
        digest, start = hashlib.sha256(), source.tell()
        while block := source.read(CHUNK):
            digest.update(block)
        if source.tell() - start != size:
            raise StoreError('s3: size')
        source.seek(start)
        self._call('PUT', _place(name), body=_Sized(source, size), sha256=digest.hexdigest()).close()

    def get(self, name):
        answer = self._call('GET', _place(name), stream=True)
        try:
            yield from answer.iter_content(CHUNK)
        except requests.RequestException as error:
            raise StoreError(f's3: {type(error).__name__}') from None
        finally:
            answer.close()

    def delete(self, name):
        """Remove the copy; one that is not there is fine."""
        try:
            self._call('DELETE', _place(name)).close()
        except NoCopy:      # some stores say so instead of 204
            pass

    def machines(self):
        return _addresses(self.machine)

    def names(self):
        """The names of all copies."""
        place, more = '/'.join(part for part in (self.prefix, 'copies/') if part), None
        while True:
            asked = {'list-type': '2', 'prefix': place, **({'continuation-token': more} if more else {})}
            answer = self._call('GET', '', query='&'.join(
                f'{key}={urllib.parse.quote(asked[key], safe="-_.~")}' for key in sorted(asked)))
            try:
                page = ET.fromstring(answer.content)
            except ET.ParseError:
                raise StoreError('s3: list') from None
            for key in page.findall('.//{*}Contents/{*}Key'):
                name = (key.text or '').rpartition('/')[2]
                if NAME.fullmatch(name):
                    yield name
            more = page.findtext('{*}NextContinuationToken')
            if page.findtext('{*}IsTruncated') != 'true' or not more:
                return

    def mark(self):
        return _read_mark(self)

    def keeps_deleted(self):
        """Whether the bucket keeps versions: True, False, or None when the key may not ask."""
        try:
            answer = self._call('GET', '', query='versioning=')
        except StoreError:
            return None
        return b'<Status>Enabled</Status>' in answer.content[:4096]


class _Sized:
    """An open file for `requests`, with its length: S3 takes no body of unknown length."""

    def __init__(self, source, size):
        self.source, self.len = source, size

    def read(self, count=-1):
        return self.source.read(count)

    def __iter__(self):
        return iter(lambda: self.source.read(CHUNK), b'')


def _s3_code(answer):
    try:
        found = ET.fromstring(answer.content[:4096]).findtext('.//{*}Code') or ''
    except (ET.ParseError, requests.RequestException):
        found = ''
    return re.sub(r'[^A-Za-z]', '', found)[:40]      # a bare 404 may come from a proxy: it says nothing about a copy


def _addresses(host):
    """The name and every address it has now. A name that cannot be resolved stays a name: such a store does not answer
    either, and is not used."""
    host = host.strip('[]').lower()
    try:
        return {host, *(row[4][0].split('%')[0] for row in socket.getaddrinfo(host, None))}
    except (OSError, UnicodeError):
        return {host}


def _served_by(mounts, path):
    """Who serves the mount `path` lies on, from the text of `/proc/self/mountinfo` (proc(5))."""
    best, found = -1, set()
    for line in mounts.splitlines():
        left, _, right = line.partition(' - ')
        left, right = left.split(' '), right.split(' ')
        if len(left) < 5 or len(right) < 2:
            continue
        point = re.sub(r'\\([0-7]{3})', lambda one: chr(int(one[1], 8)), left[4]).rstrip('/')
        if not (path == point or path.startswith(point + '/')) or len(point) < best:
            continue        # of two mounts on one point the later one is on top
        best, found = len(point), set()
        host = re.match(r'//([^/]+)/|(?:[^@/]*@)?(\[[^\]]+\]|[^:/\[]+):', right[1])
        if host:
            found = _addresses(host[1] or host[2])
        for address in re.findall(r'(?:^|,)addr=([^,]+)', right[2] if len(right) > 2 else ''):
            found |= _addresses(address)
    return found


def _read_mark(store):
    """The store's id. StoreMissing when it has none: then it is not a store that was set up."""
    try:
        found = b''.join(store.get(MARK))[:33]
    except NoCopy:
        raise StoreMissing('not set up') from None
    if not MARK_ID.fullmatch(found):
        raise StoreMissing('not set up')
    return found.decode()


def make(conf):
    """A store from its part of the deployment profile. ValueError when something in it is wrong or missing."""
    conf = dict(conf or {})
    kind = conf.pop('type', None)
    if kind == 'folder' and set(conf) == {'path'}:
        return FolderStore(conf['path'])
    if kind == 's3' and {'url', 'bucket', 'access_key', 'secret_key'} <= set(conf) <= \
            {'url', 'bucket', 'access_key', 'secret_key', 'region', 'prefix'}:
        return S3Store(**conf)
    raise ValueError('store')


def apart(one, two):
    """Refuse two stores that are one place: the same disk or share, or one machine that serves both, whether as a share or
    as a bucket, under whichever name. What this cannot see (a machine with several addresses, two virtual machines on
    one computer) is asked in the administrator's SOP."""
    if isinstance(one, FolderStore) and isinstance(two, FolderStore) and one.device() == two.device():
        raise SamePlace('one disk')
    if one.machines() & two.machines():
        raise SamePlace('one machine')


def ready(stores, ids):
    """Raise unless both stores answer with the ids the set-up remembered, and they are two places."""
    apart(*stores)
    if len(set(ids)) != 2 or not all(ids):
        raise StoreMissing('not set up')
    for store, wanted in zip(stores, ids):
        if store.mark() != wanted:
            raise StoreMissing('another store')
