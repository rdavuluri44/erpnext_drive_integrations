"""The TPM maker's certificate of a thin client's endorsement key (P366, conditions b and e; owner, 23 December 2026).

A TPM's maker writes a certificate for its endorsement key (EK) into the TPM (NV index 0x01c00002). The proof
(tpm_proof.py) already ties the quote's key to the EK (TPM2_MakeCredential / ActivateCredential, condition b); this
module ties the EK to its maker: the certificate must be for this EK, and its chain must end at one of the makers'
root certificates we ship (`tpm_roots/`, with their source and checksums in `tpm_roots/SOURCES.md`).

`check(certificate, ek_area)` never refuses a PC. It answers how the TPM was trusted at its first approval:
  - {'trust': 'maker', 'maker': 'Intel', 'why': 'maker_certificate'}: the chain ends at a maker's root;
  - {'trust': 'key', 'maker': '', 'why': <reason>}: "pinned by key" (condition e): no certificate, a certificate for
    another key, one we cannot read, a maker we have no root for, an intermediate that could not be fetched (a URL that
    answers 404), or a signature that does not verify. The TPM is then trusted by its key alone, as the admin approved.

Certificates are read with a small DER reader of our own, not a strict X.509 parser: the makers' own certificates
break strict rules (set ordering, trailing bytes, odd values; 22 of the 337 shipped ones), and so do many EK
certificates. Only what the chain needs is read (the signed part, issuer, subject, key, key ids, the issuer's address)
and every signature is checked with the issuer's key. Dates are not checked: makers give EK certificates long or odd
validity, and the certificate says which TPM it is, not for how long.

An intermediate not shipped is fetched by the address in the certificate (Authority Information Access), only from
the makers' hosts (MAKER_HOSTS), over http or https, without redirects, within FETCH_SECONDS, at most FETCH_MAX bytes
and FETCH_COUNT fetches per check. A fetched certificate is never a root.

Written with AI assistance (Claude).
"""
import hashlib
import os
import urllib.parse
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

ROOTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tpm_roots')
MAKERS = ('AMD', 'Intel', 'Infineon', 'Nuvoton', 'STMicro')
# The makers' certificate hosts (an EK certificate's issuer address must be on one of these, or under it).
MAKER_HOSTS = ('amd.com', 'intel.com', 'infineon.com', 'nuvoton.com', 'st.com', 'globalsign.com', 'microsoft.com')
FETCH_SECONDS = 5        # fixed: an admin waits for it at the approval
FETCH_MAX = 16384        # fixed: a certificate is about 1-2 KB
FETCH_COUNT = 2          # fixed: EK certificate -> intermediate -> (shipped) root
DEPTH_MAX = 5
CERT_MAX = 4096

OID_AIA = '1.3.6.1.5.5.7.1.1'
OID_CA_ISSUERS = '1.3.6.1.5.5.7.48.2'
OID_SKI = '2.5.29.14'
OID_AKI = '2.5.29.35'
SIGNATURES = {
    '1.2.840.113549.1.1.5': ('rsa', hashes.SHA1), '1.2.840.113549.1.1.11': ('rsa', hashes.SHA256),
    '1.2.840.113549.1.1.12': ('rsa', hashes.SHA384), '1.2.840.113549.1.1.13': ('rsa', hashes.SHA512),
    '1.2.840.10045.4.3.2': ('ec', hashes.SHA256), '1.2.840.10045.4.3.3': ('ec', hashes.SHA384),
    '1.2.840.10045.4.3.4': ('ec', hashes.SHA512)}


class Unreadable(ValueError):
    pass


# ---------- DER, leniently ----------

def tlv(blob, at=0):
    """(tag, start of content, end) of the DER element at `at`."""
    if at + 2 > len(blob):
        raise Unreadable('short')
    tag, size = blob[at], blob[at + 1]
    at += 2
    if size & 0x80:
        count = size & 0x7f
        if not 0 < count <= 4 or at + count > len(blob):
            raise Unreadable('length')
        size = int.from_bytes(blob[at:at + count], 'big')
        at += count
    if at + size > len(blob):
        raise Unreadable('content')
    return tag, at, at + size


def children(blob, start, end):
    out = []
    while start < end:
        tag, inner, after = tlv(blob, start)
        out.append((tag, start, inner, after))
        start = after
    return out


def oid(data):
    if not data:
        raise Unreadable('oid')
    parts = [data[0] // 40, data[0] % 40]
    value = 0
    for byte in data[1:]:
        value = value << 7 | byte & 0x7f
        if not byte & 0x80:
            parts.append(value)
            value = 0
    return '.'.join(map(str, parts))


def parse(der):
    """What the chain needs from one certificate (DER; a PEM is read too). Raises Unreadable."""
    begin, end_mark = b'-----BEGIN CERTIFICATE-----', b'-----END CERTIFICATE-----'
    if begin in der:   # PEM, with or without text before it (some tools write a readable header first)
        import base64
        body = der.split(begin, 1)[1].split(end_mark, 1)[0]
        try:
            der = base64.b64decode(b''.join(body.split()), validate=True)
        except ValueError:
            raise Unreadable('PEM') from None
    tag, start, end = tlv(der)
    if tag != 0x30:
        raise Unreadable('not a certificate')
    parts = children(der, start, end)
    if len(parts) < 3 or parts[0][0] != 0x30 or parts[1][0] != 0x30 or parts[2][0] != 0x03:
        raise Unreadable('not a certificate')
    tbs_tag, tbs_start, tbs_inner, tbs_end = parts[0]
    alg = children(der, parts[1][2], parts[1][3])
    if not alg or alg[0][0] != 0x06:
        raise Unreadable('signature algorithm')
    signature = der[parts[2][2] + 1:parts[2][3]]   # BIT STRING: its first byte counts unused bits
    fields = children(der, tbs_inner, tbs_end)
    if fields and fields[0][0] == 0xa0:
        fields = fields[1:]
    if len(fields) < 6:
        raise Unreadable('tbs')
    raw = [der[f[1]:f[3]] for f in fields]
    out = {'der': der[:end], 'tbs': der[tbs_start:tbs_end], 'algorithm': oid(der[alg[0][2]:alg[0][3]]),
           'signature': signature, 'issuer': raw[2], 'subject': raw[4], 'spki': raw[5], 'ski': b'', 'aki': b'',
           'urls': []}
    for field in fields[6:]:
        if field[0] != 0xa3:
            continue
        seq = children(der, field[2], field[3])
        for ext in children(der, seq[0][2], seq[0][3]) if seq else []:
            items = children(der, ext[2], ext[3])
            if not items or items[0][0] != 0x06:
                continue
            ident, value = oid(der[items[0][2]:items[0][3]]), items[-1]
            if value[0] != 0x04:
                continue
            _extension(out, ident, der[value[2]:value[3]])
    return out


def _extension(out, ident, value):
    try:
        if ident == OID_SKI:
            _, start, end = tlv(value)
            out['ski'] = value[start:end]
        elif ident == OID_AKI:
            _, start, end = tlv(value)
            for tag, _, inner, after in children(value, start, end):
                if tag == 0x80:
                    out['aki'] = value[inner:after]
        elif ident == OID_AIA:
            _, start, end = tlv(value)
            for _, _, inner, after in children(value, start, end):
                desc = children(value, inner, after)
                if len(desc) == 2 and oid(value[desc[0][2]:desc[0][3]]) == OID_CA_ISSUERS and desc[1][0] == 0x86:
                    out['urls'].append(value[desc[1][2]:desc[1][3]].decode('ascii', 'replace'))
    except Unreadable:
        pass


def public_key(cert):
    return serialization.load_der_public_key(cert['spki'])


def signed_by(cert, issuer):
    """True when `issuer`'s key made `cert`'s signature."""
    kind, hash_type = SIGNATURES.get(cert['algorithm'], (None, None))
    try:
        key = public_key(issuer)
        if kind == 'rsa' and isinstance(key, rsa.RSAPublicKey):
            key.verify(cert['signature'], cert['tbs'], padding.PKCS1v15(), hash_type())
            return True
        if kind == 'ec' and isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(cert['signature'], cert['tbs'], ec.ECDSA(hash_type()))
            return True
    except (InvalidSignature, ValueError, TypeError):
        return False
    return False


# ---------- the store ----------

class Store:
    """The makers' roots and intermediates: by subject and by key id."""

    def __init__(self):
        self.certs = []

    def add(self, cert, maker, root):
        self.certs.append(dict(cert, maker=maker, root=root))

    def issuers(self, cert):
        return [c for c in self.certs
                if c['subject'] == cert['issuer'] or (cert['aki'] and c['ski'] == cert['aki'])]

    @classmethod
    def folder(cls, folder=ROOTS_DIR, makers=MAKERS):
        store = cls()
        for maker in makers:
            for kind, root in (('RootCA', True), ('IntermediateCA', False)):
                path = os.path.join(folder, maker, kind)
                for entry in sorted(os.listdir(path)) if os.path.isdir(path) else ():
                    try:
                        with open(os.path.join(path, entry), 'rb') as handle:
                            store.add(parse(handle.read()), maker, root)
                    except (OSError, Unreadable):
                        continue
        return store


_STORE = None


def shipped():
    global _STORE
    if _STORE is None:
        _STORE = Store.folder()
    return _STORE


# ---------- fetching an intermediate ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def allowed(url):
    parts = urllib.parse.urlsplit(url or '')
    host = (parts.hostname or '').lower().rstrip('.')
    return parts.scheme in ('http', 'https') and any(host == h or host.endswith('.' + h) for h in MAKER_HOSTS)


def fetch(url):
    """The certificate at a maker's address, or None (not a maker's host, no answer, 404, too big, too slow)."""
    if not allowed(url):
        return None
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(urllib.request.Request(url, headers={'User-Agent': 'thinclient-tpm-check'}),
                         timeout=FETCH_SECONDS) as answer:
            body = answer.read(FETCH_MAX + 1)
    except Exception:  # noqa: BLE001 - any failure is "could not be fetched"
        return None
    return body if 0 < len(body) <= FETCH_MAX else None


# ---------- the check ----------

def _key(trust, why, maker=''):
    return {'trust': trust, 'maker': maker, 'why': why}


def check(certificate, ek_area, store=None, fetcher=fetch):
    """How this EK is trusted (module docstring). Never raises."""
    if not certificate:
        return _key('key', 'no_certificate')
    try:
        cert = parse(bytes(certificate)[:CERT_MAX])
        key = public_key(cert)
    except (Unreadable, ValueError, TypeError):
        return _key('key', 'certificate_unreadable')
    from erpnext_drive_integrations.private_network import tpm_proof
    try:
        ek_n = tpm_proof.rsa_key(ek_area, 'ek_malformed').public_numbers().n
    except tpm_proof.Refused:
        return _key('key', 'certificate_other_key')
    if not isinstance(key, rsa.RSAPublicKey) or key.public_numbers().n != ek_n:
        return _key('key', 'certificate_other_key')
    store = store if store is not None else shipped()
    fetched, why = 0, 'unknown_maker'
    for _ in range(DEPTH_MAX):
        candidates = store.issuers(cert)
        for issuer in candidates:
            if signed_by(cert, issuer):
                if issuer['root']:
                    return _key('maker', 'maker_certificate', issuer['maker'])
                cert = issuer
                break
        else:
            if candidates:
                return _key('key', 'chain_invalid')
            if not cert['urls']:
                return _key('key', why)
            if fetched >= FETCH_COUNT:
                return _key('key', 'chain_unreachable')
            body, fetched = None, fetched + 1
            for url in cert['urls'][:2]:
                body = fetcher(url)
                if body:
                    break
            if not body:
                return _key('key', 'chain_unreachable')
            try:
                issuer = parse(body)
            except Unreadable:
                return _key('key', 'chain_unreachable')
            if issuer['subject'] != cert['issuer'] and not (cert['aki'] and issuer['ski'] == cert['aki']):
                return _key('key', 'chain_invalid')
            if not signed_by(cert, issuer):
                return _key('key', 'chain_invalid')
            cert, why = dict(issuer, maker='', root=False), 'unknown_maker'
            continue
    return _key('key', 'chain_invalid')


def fingerprint(der):
    return hashlib.sha256(der).hexdigest()
