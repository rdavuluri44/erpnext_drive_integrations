"""The thin client proves itself with its PC's TPM 2.0 (P366, steps 1-4; owner, 22 December 2026: "build to include
below for a tpm proven pc: i) skip admin approve ii) login to vpn well before user signin"; 23 December 2026: "steps 3
and 4 on from day 1 / we do this way").

thinclient-tailnet calls `prove` when the PC must join without a saved node (a new PC, a moved or expired stick, a
reinstall, a vault that did not open), with the control server's code, and once at every start that joined with its
saved node, without a code (to renew its key). The ERP decides (private_network/tpm.py, tpm_proof.py):

  1. `challenge`: the PC sends its node name, its machine key's public half, the code, its TPM's endorsement key (EK,
     the TPM's own identity, made from the standard template) and a new attestation key (AK, restricted, signing only,
     made inside the TPM and never out of it); the ERP answers with a credential only this TPM opens for this AK.
  2. `prove`: the PC opens it (TPM2_ActivateCredential), quotes PCRs 4, 7 and 9 over the secret and its request, and
     sends the quote, the firmware's start log and its command line. The ERP answers "approved" (the admin approved
     this TPM before: no approval page), "renewed", or "recorded" (a TPM it does not know yet: today's page, with the
     TPM's six characters at the end of the code, which the admin then types), or refuses with a code (today's page).

The six characters (`code_letters`) come from the EK alone, so the same PC shows the same six at every start; the
server makes the same from the same EK (tpm_proof.tpm_code). Nothing here is secret: the EK and AK are public keys,
the AK's private half stays in the TPM. Every failure is quiet for the person: the approval page as today.

P394 (owner, 25 December 2026; CONTRACT.md section 14): `challenge` also carries this start's Ed25519 session key
(`session_key`, 64 hex, tcproof). When the ERP's answer says `"session_key": true`, the quote's qualifying data ends
with a zero byte and that key, so the TPM vouches for it, and an "approved" or "renewed" answer means the ERP keeps it
for this thin client's sessions (`kept` in prove's answer). An older ERP does not say so: the bytes stay as before.

`thinclient-tpm report` (P366 step 1, reading the TPMs of our PCs): the TPM's maker, vendor strings, firmware
version, firmware TPM or chip, whether the maker's EK certificate is in it, and the start log's size and programs,
for the record; changes nothing.

Uses tpm2-tools (Debian 13's tpm2-tools, BSD-3-Clause; P366 decision) on /dev/tpmrm0, the kernel's resource manager.
Written with AI assistance (Claude).
"""
import base64
import hashlib
import json
import os
import re
import struct
import subprocess
import urllib.error
import urllib.parse
import urllib.request

TPM_DEVICE = os.environ.get('THINCLIENT_TPM', '/dev/tpmrm0')
TOOLS = os.environ.get('THINCLIENT_TPM_TOOLS', '/usr/bin')
WORK = os.environ.get('THINCLIENT_TPM_WORK', '/run/thinclient/tpm')
EVENT_LOG = os.environ.get('THINCLIENT_EVENT_LOG', '/sys/kernel/security/tpm0/binary_bios_measurements')
CMDLINE = os.environ.get('THINCLIENT_CMDLINE', '/proc/cmdline')
CHALLENGE_PATH = '/api/method/erpnext_drive_integrations.private_network.tpm.challenge'
PROVE_PATH = '/api/method/erpnext_drive_integrations.private_network.tpm.prove'
EK_CERT_INDEX = '0x01c00002'   # the maker's RSA EK certificate (TCG EK Credential Profile)
CODE_PREFIX = b'thinclient-tpm-code-v1\0'    # tpm_proof.CODE_PREFIX
NONCE_PREFIX = b'thinclient-tpm-proof-v1\0'  # tpm_proof.NONCE_PREFIX
CODE_LETTERS = 6
PCRS = 'sha256:4,7,9'
TIMEOUT = 20          # seconds for each call to the ERP
TOOL_TIMEOUT = 60     # seconds for each TPM command (a busy TPM can be slow)
FIRMWARE_TPMS = ('INTC', 'AMD', 'MSFT', 'QCOM', 'HISI')   # makers whose TPM runs in the processor's firmware
APPLICATION = 0x80000003


class Failed(Exception):
    """A step did not work; `code` names it for the log (the ERP's refusal code, or our own)."""

    def __init__(self, code, detail=''):
        super().__init__(detail or code)
        self.code = code


def available():
    return os.path.exists(TPM_DEVICE) and os.path.exists(os.path.join(TOOLS, 'tpm2_createek'))


def _env():
    env = dict(os.environ)
    env.setdefault('TPM2TOOLS_TCTI', 'device:' + TPM_DEVICE)
    return env


def tool(*args):
    try:
        done = subprocess.run([os.path.join(TOOLS, args[0])] + list(args[1:]), capture_output=True,
                              timeout=TOOL_TIMEOUT, env=_env(), cwd=WORK if os.path.isdir(WORK) else None)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Failed('tpm_tool', f'{args[0]}: {exc.__class__.__name__}') from None
    if done.returncode:
        raise Failed('tpm_tool', f'{args[0]} exit {done.returncode}: '
                     + done.stderr.decode(errors='replace')[-200:].replace('\n', ' '))
    return done.stdout.decode(errors='replace')


def path(name):
    return os.path.join(WORK, name)


def _read(name):
    with open(path(name), 'rb') as handle:
        return handle.read()


def keys():
    """The EK and a new AK for this start, made once (kept in WORK, in memory: a TPM context lives until the restart).
    Returns (EK public, AK public), each as tpm2-tools writes it (TPM2B_PUBLIC)."""
    os.makedirs(WORK, mode=0o700, exist_ok=True)
    os.chmod(WORK, 0o700)
    if not os.path.exists(path('ek.ctx')):
        tool('tpm2_createek', '-c', path('ek.ctx'), '-G', 'rsa', '-u', path('ek.pub'))
    if not os.path.exists(path('ak.ctx')):
        tool('tpm2_createak', '-C', path('ek.ctx'), '-c', path('ak.ctx'), '-G', 'rsa', '-g', 'sha256', '-s', 'rsassa',
             '-u', path('ak.pub'), '-n', path('ak.name'))
        flush()
    return _read('ek.pub'), _read('ak.pub')


def flush():
    """Transient objects and sessions left loaded (none on the resource manager; a TPM without one, as in a test)."""
    for kind in ('-t', '-s'):
        try:
            tool('tpm2_flushcontext', kind)
        except Failed:
            pass


def public_area(blob):
    """TPMT_PUBLIC from tpm2-tools' TPM2B_PUBLIC (its size first)."""
    if len(blob) >= 2 and struct.unpack('>H', blob[:2])[0] == len(blob) - 2:
        return blob[2:]
    return blob


def code_letters(ek_public):
    """The six characters the approval page adds to the code (tpm_proof.tpm_code makes the same)."""
    digest = hashlib.sha256(CODE_PREFIX + public_area(ek_public)).digest()
    return base64.b32encode(digest).decode('ascii')[:CODE_LETTERS]


def letters_kept():
    """The six characters from the EK made earlier at this start ('' before): for the page after a restart of the
    service, without a TPM command."""
    try:
        return code_letters(_read('ek.pub'))
    except OSError:
        return ''


def nonce(secret, code, machine_key, name, session_key=''):
    """tpm_proof.nonce: what the quote is over. P394: with the session key (when the ERP takes it), a zero byte and its
    64 hex characters in ASCII at the end."""
    data = NONCE_PREFIX + secret + b'\0' + code.encode() + b'\0' + machine_key.encode() + b'\0' + name.encode()
    if session_key:
        data += b'\0' + session_key.encode('ascii')
    return hashlib.sha256(data).digest()


def ek_certificate():
    """The maker's EK certificate in the TPM (DER), or b'' when it has none (condition e: recorded, not required)."""
    try:
        tool('tpm2_nvread', EK_CERT_INDEX, '-C', 'o', '-o', path('ek.crt'))
        return _read('ek.crt')
    except (Failed, OSError):
        return b''


def facts():
    """Step 1's reading: {manufacturer, vendor, firmware, kind}."""
    try:
        text = tool('tpm2_getcap', 'properties-fixed')
    except Failed:
        return {}
    values = {}
    for key, raw in re.findall(r'(TPM2_PT_[A-Z0-9_]+):\s*\n\s*raw:\s*0x([0-9A-Fa-f]+)', text):
        values[key] = int(raw, 16)

    def chars(number):
        return bytes.fromhex(f'{number:08x}').decode('ascii', 'replace').replace('\0', '').strip()
    maker = chars(values.get('TPM2_PT_MANUFACTURER', 0)) if 'TPM2_PT_MANUFACTURER' in values else ''
    vendor = ''.join(chars(values[f'TPM2_PT_VENDOR_STRING_{i}']) for i in range(1, 5)
                     if f'TPM2_PT_VENDOR_STRING_{i}' in values)
    version = values.get('TPM2_PT_FIRMWARE_VERSION_1')
    firmware = f'{version >> 16}.{version & 0xffff}' if version is not None else ''
    return {'manufacturer': maker, 'vendor': vendor, 'firmware': firmware,
            'kind': ('firmware' if maker.upper() in FIRMWARE_TPMS else 'chip') if maker else ''}


def activate(credential):
    """TPM2_ActivateCredential: the secret of the ERP's credential, which only this TPM opens for this AK. The EK's
    policy needs a policy session with PolicySecret(endorsement)."""
    with open(path('credential'), 'wb') as handle:
        handle.write(credential)
    for name in ('session.ctx', 'secret'):
        if os.path.exists(path(name)):
            os.unlink(path(name))
    tool('tpm2_startauthsession', '--policy-session', '-S', path('session.ctx'))
    try:
        tool('tpm2_policysecret', '-S', path('session.ctx'), '-c', 'e')
        tool('tpm2_activatecredential', '-c', path('ak.ctx'), '-C', path('ek.ctx'), '-i', path('credential'),
             '-o', path('secret'), '-P', 'session:' + path('session.ctx'))
    finally:
        try:
            tool('tpm2_flushcontext', path('session.ctx'))
        except Failed:
            pass
    return _read('secret')


def quote(qualifying):
    """A quote of PCRs 4, 7 and 9 (SHA-256) by the AK over `qualifying`: (TPMS_ATTEST, TPMT_SIGNATURE)."""
    for name in ('quote.msg', 'quote.sig'):
        if os.path.exists(path(name)):
            os.unlink(path(name))
    tool('tpm2_quote', '-c', path('ak.ctx'), '-l', PCRS, '-q', qualifying.hex(), '-m', path('quote.msg'),
         '-s', path('quote.sig'), '-g', 'sha256')
    flush()
    return _read('quote.msg'), _read('quote.sig')


def start_log():
    with open(EVENT_LOG, 'rb') as handle:
        return handle.read()


def cmdline():
    try:
        with open(CMDLINE, encoding='utf-8', errors='replace') as handle:
            return handle.read().strip()
    except OSError:
        return ''


def base_url(desk):
    parts = urllib.parse.urlsplit(desk or '')
    if parts.scheme != 'https' or not parts.hostname:
        return ''
    return f'https://{parts.netloc}'


def post(url, fields, opener=None):
    """POST a form to the ERP; its answer's "message", or Failed with the ERP's refusal code."""
    request = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method='POST', headers={
        'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json',
        'User-Agent': 'thinclient-tpm/1'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=TIMEOUT) as answer:
            data = json.loads(answer.read().decode('utf-8', 'replace') or '{}')
    except urllib.error.HTTPError as error:
        try:
            code = str(json.loads(error.read().decode('utf-8', 'replace')).get('code') or '')
        except (ValueError, AttributeError, OSError):
            code = ''
        raise Failed(code or f'http_{error.code}') from None
    except (urllib.error.URLError, OSError, ValueError):
        raise Failed('erp_unreachable') from None
    message = data.get('message') if isinstance(data, dict) else None
    if not isinstance(message, dict) or message.get('ok') is not True:
        raise Failed('erp_answer')
    return message


def prove(desk, name, machine_key, code='', opener=None, log=print, session_key='', key_signer=None):
    """The proof, both halves. {'result': 'approved' | 'renewed' | 'recorded' | 'failed', 'tpm': six, 'code': why,
    'kept': the ERP keeps `session_key` (P394)}. Never raises: the caller shows today's page on anything but
    "approved". Whenever `session_key` was sent, `key_signature` goes with the prove call: `key_signer(id)` with the
    `id` the challenge answered (tcproof.start_signature; CONTRACT.md section 14), left out when it gives none."""
    out = {'result': 'failed', 'tpm': '', 'code': '', 'kept': False}
    session_key = session_key if re.fullmatch(r'[0-9a-f]{64}', session_key or '') else ''
    base = base_url(desk)
    code = re.sub(r'\s+', '', code or '')
    if code.startswith('hskey-authreq-'):
        code = code[len('hskey-authreq-'):]
    if not available():
        out['code'] = 'no_tpm'
        return out
    try:
        ek, ak = keys()
        out['tpm'] = code_letters(ek)
        if not base or not re.fullmatch(r'[0-9a-f]{32}', machine_key or ''):
            raise Failed('no_erp' if not base else 'no_machine_key')
        cert = ek_certificate()
        asked = post(base + CHALLENGE_PATH, {
            'name': name, 'machine_key': machine_key, 'code': code, 'ek': base64.b64encode(ek).decode(),
            'ak': base64.b64encode(ak).decode(), 'ek_cert': base64.b64encode(cert).decode() if cert else '',
            'facts': json.dumps(facts()), **({'session_key': session_key} if session_key else {})}, opener)
        covered = session_key if asked.get('session_key') is True else ''   # P394: an older ERP does not take it
        try:
            credential = base64.b64decode(asked.get('credential') or '', validate=True)
        except ValueError:
            raise Failed('erp_answer') from None
        secret = activate(credential)
        message, signature = quote(nonce(secret, code, machine_key, name, covered))
        challenge_id = str(asked.get('id') or '')
        key_signature = ''
        if session_key and key_signer:
            try:
                key_signature = key_signer(challenge_id) or ''
            except Exception:  # noqa: BLE001 - read only when the proof fails; missing refuses nothing
                key_signature = ''
            key_signature = key_signature if re.fullmatch(r'[0-9a-f]{128}', key_signature) else ''
        answer = post(base + PROVE_PATH, {
            'id': challenge_id, 'secret': base64.b64encode(secret).decode(),
            'quote': base64.b64encode(message).decode(), 'signature': base64.b64encode(signature).decode(),
            'log': base64.b64encode(start_log()).decode(), 'cmdline': cmdline(),
            **({'key_signature': key_signature} if key_signature else {})}, opener)
        if answer.get('result') in ('approved', 'renewed', 'recorded'):
            out['result'] = answer['result']
            out['kept'] = bool(covered) and out['result'] in ('approved', 'renewed')
    except Failed as exc:
        out['code'] = exc.code
        log(f'TPM proof: {exc.code} ({exc})' if str(exc) != exc.code else f'TPM proof: {exc.code}')
    except OSError as exc:   # the start log or a file of the TPM's answers could not be read
        out['code'] = 'tpm_files'
        log(f'TPM proof: tpm_files ({exc.__class__.__name__})')
    return out


def report():
    """`thinclient-tpm report` (step 1): what this PC's TPM is, one line per fact; changes nothing."""
    lines = []
    if not os.path.exists(TPM_DEVICE):
        return ['tpm: none (no TPM 2.0 device)']
    if not available():
        return ['tpm: present, but tpm2-tools are not installed']
    found = facts()
    lines.append('tpm: ' + ', '.join(f'{k} {v or "?"}' for k, v in sorted(found.items())))
    try:
        ek, _ = keys()
        lines.append(f'endorsement key: RSA 2048 from the standard template; code letters {code_letters(ek)}; '
                     f'id {hashlib.sha256(public_area(ek)).hexdigest()[:16]}')
    except Failed as exc:
        lines.append(f'endorsement key: not made ({exc})')
    cert = ek_certificate()
    lines.append(f'maker\'s EK certificate: {"present, " + str(len(cert)) + " bytes" if cert else "none in the TPM"}')
    try:
        blob = start_log()
        apps = programs(blob)
        lines.append(f'start log: {len(blob)} bytes; programs in PCR 4: {len(apps)}'
                     + (f" ({', '.join(a[:12] for a in apps)})" if apps else ''))
    except Exception as exc:  # noqa: BLE001 - a report line, never a traceback (no log, or one tcseal cannot read)
        lines.append(f'start log: not read ({exc})')
    return lines


def programs(blob):
    """The SHA-256 digests of the programs in PCR 4 (EV_EFI_BOOT_SERVICES_APPLICATION), in order."""
    import tcseal   # the same reading as the vault's seal
    return [d.hex() for p, k, d, _ in tcseal.parse_log(blob) if p == 4 and k == APPLICATION]
