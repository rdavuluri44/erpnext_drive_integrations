"""The TPM seal of the thin client's vault to what started (P224; owner, 12 December 2026: "do this", on B and C).

Before P224 the vault (TC_VAULT on a stick, vault.img on an office desktop's TC_DATA) was sealed to the PC's TPM 2.0
with PCR 7 only: the Secure Boot state. Secure Boot checks the boot programs and the kernel, but not the start-up
files (the initrd that holds the image check of P221) nor the kernel command line, so someone who could write to the
stick could replace the checker and the vault still opened.

With systemd-boot (P223) the vault is sealed to three PCRs of the PC's TPM 2.0 (SHA-256 bank):

  PCR 4  the programs the firmware and shim started: shim, systemd-boot (EFI/BOOT/grubx64.efi on a stick) and the
         kernel, each as its Authenticode hash (the firmware's own measurements; a few fixed firmware events first)
  PCR 7  the Secure Boot state: on or off, the PC's key lists (PK, KEK, db, dbx), and which keys approved shim and
         the programs after it (the db entry, shim's SBAT level, Debian's key)
  PCR 9  the kernel command line and the initrd, both measured by Debian's kernel itself (its EFI stub) as it starts

PCR 9 is the same on every PC; PCRs 4 and 7 also hold this PC's own firmware events. So the values a coming start
will have are predicted on the PC itself: its event log (the firmware's list of everything measured since power-on)
is replayed with the new files' hashes in place of the running ones. Each start that can come next (the good slot,
a slot on trial, new boot programs on trial) gets its own TPM token in the vault's LUKS2 header; tokens no start can
use any more are removed once a start was good. A start whose values match no token cannot open the vault: the PC
then starts without its saved state and shows an approval code (thinclient-tailnet), and the support report says
which of the three changed.

Left out on purpose:
  PCRs 0 to 3   the firmware itself, its settings and option ROMs: a BIOS update would lock out every PC
  PCR 5         the partition table and loader.conf: both change in normal use (desktop partitions, P223 entries)
  PCR 12        systemd-boot's copy of the command line: PCR 9 already holds it (the same bytes)
A Secure Boot key update (Windows Update writes dbx and, in 2026, Microsoft's new keys) changes PCR 7: the PC then asks
for approval once, as it did with PCR 7 alone before P224.

Only with systemd-boot ("strong"). A PC started by GRUB (UEFI before P223, or the first start of the move), or whose
event log cannot be replayed to its PCR values, keeps the PCR 7 seal ("secure-boot"); a BIOS PC has no Secure Boot and
keeps the hardware fingerprint where it has no TPM 2.0 (an accepted exception).

The records (TC_DATA/seal.json) hold the expected PCR values of each token, never anything secret.
"""
import hashlib
import json
import os
import struct
import subprocess

EVENT_LOG = os.environ.get('THINCLIENT_EVENT_LOG', '/sys/kernel/security/tpm0/binary_bios_measurements')
PCR_DIR = os.environ.get('THINCLIENT_PCR_DIR', '/sys/class/tpm/tpm0/pcr-sha256')
EFIVARS = os.environ.get('THINCLIENT_EFIVARS', '/sys/firmware/efi/efivars')
LOADER_GUID = '4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'
CRYPTSETUP = os.environ.get('THINCLIENT_CRYPTSETUP', '/usr/sbin/cryptsetup')
CRYPTENROLL = os.environ.get('THINCLIENT_CRYPTENROLL', '/usr/bin/systemd-cryptenroll')
RECORDS = 'seal.json'
STRONG = (4, 7, 9)
SB_ONLY = (7,)
SHA256 = 0x000b
EV_NO_ACTION = 0x3
EV_EVENT_TAG = 0x6
APPLICATION = 0x80000003   # EV_EFI_BOOT_SERVICES_APPLICATION
NAMES = {4: 'the boot programs or the kernel (PCR 4)', 7: 'the Secure Boot settings or keys (PCR 7)',
         9: 'the start-up files or the kernel command line (PCR 9)'}
DIGEST_SIZES = {0x0004: 20, 0x000b: 32, 0x000c: 48, 0x000d: 64, 0x0012: 32}
MAX_TOKENS = 12   # a LUKS2 header has 32 key slots; a few starts are ever possible at once


class SealError(Exception):
    """The coming start's values cannot be predicted here; the caller keeps what it has."""


# ---------- the event log ----------

def parse_log(blob):
    """The firmware's TCG event log (crypto-agile format) as (pcr, type, sha256 digest, data), in order."""
    if len(blob) < 32:
        raise SealError('the event log is empty')
    off = 8 + 20                      # the first event is in the old SHA-1 format and only names the log's format
    size = struct.unpack_from('<I', blob, off)[0]
    header = blob[off + 4:off + 4 + size]
    if not header.startswith(b'Spec ID Event03'):
        raise SealError('the event log is not in the crypto-agile format')
    off += 4 + size
    events = []
    while off + 12 <= len(blob):
        pcr, kind, count = struct.unpack_from('<III', blob, off)
        off += 12
        digest = None
        for _ in range(count):
            alg = struct.unpack_from('<H', blob, off)[0]
            if alg not in DIGEST_SIZES:
                raise SealError(f'the event log uses an unknown hash ({alg:#x})')
            if alg == SHA256:
                digest = blob[off + 2:off + 2 + 32]
            off += 2 + DIGEST_SIZES[alg]
        if off + 4 > len(blob):
            break
        size = struct.unpack_from('<I', blob, off)[0]
        data = blob[off + 4:off + 4 + size]
        off += 4 + size
        if count == 0 and size == 0:
            break                     # the zeroes after the last event
        if digest is None and kind != EV_NO_ACTION:
            raise SealError('the event log has no SHA-256 digests')
        events.append((pcr, kind, digest, data))
    return events


def replay(events, pcr):
    value = b'\0' * 32
    for number, kind, digest, _ in events:
        if number == pcr and kind != EV_NO_ACTION:
            value = hashlib.sha256(value + digest).digest()
    return value


def read_log():
    with open(EVENT_LOG, 'rb') as handle:
        return parse_log(handle.read())


def measured():
    """This start's PCR values, as the kernel reads them from the TPM: {pcr: bytes}."""
    out = {}
    for pcr in STRONG:
        with open(os.path.join(PCR_DIR, str(pcr)), encoding='ascii') as handle:
            out[pcr] = bytes.fromhex(handle.read().strip())
    return out


def loader():
    """'systemd-boot' when systemd-boot started this system (its LoaderInfo variable), else ''."""
    try:
        with open(os.path.join(EFIVARS, f'LoaderInfo-{LOADER_GUID}'), 'rb') as handle:
            text = handle.read()[4:].decode('utf-16-le', 'replace')
    except OSError:
        return ''
    return 'systemd-boot' if text.startswith('systemd-boot') else ''


def tagged(data, name):
    """An EV_EVENT_TAG of the kernel's EFI stub carries its name after an 8-byte header."""
    return data[8:].rstrip(b'\0') == name


def check(events, now):
    """The log must give the PCR values the TPM holds, and PCR 9 must be the stub's two events (the command line, then
    the initrd), and PCR 4 must end with three programs (shim, systemd-boot, the kernel). Raises SealError if not."""
    for pcr in STRONG:
        if replay(events, pcr) != now[pcr]:
            raise SealError(f'the event log does not add up to PCR {pcr}')
    nine = [(kind, data) for pcr, kind, _, data in events if pcr == 9 and kind != EV_NO_ACTION]
    if [k for k, _ in nine] != [EV_EVENT_TAG, EV_EVENT_TAG] or not tagged(nine[0][1], b'LOADED_IMAGE::LoadOptions') \
            or not tagged(nine[1][1], b'Linux initrd'):
        raise SealError('PCR 9 does not hold exactly the command line and the initrd')
    if len([1 for pcr, kind, _, _ in events if pcr == 4 and kind == APPLICATION]) < 3:
        raise SealError('PCR 4 holds fewer than three programs')


def mode():
    """('strong', events) when this start can be sealed to PCRs 4, 7 and 9; else ('secure-boot', reason)."""
    if loader() != 'systemd-boot':
        return 'secure-boot', 'not started by systemd-boot'
    try:
        events = read_log()
        check(events, measured())
    except (OSError, ValueError, SealError) as exc:
        return 'secure-boot', str(exc)
    return 'strong', events


# ---------- what a coming start will measure ----------

def authenticode(blob):
    """The SHA-256 the firmware measures for a program (and compares with db and dbx): the PE file without its
    checksum, its certificate table entry and the certificates."""
    if blob[:2] != b'MZ':
        raise SealError('not an EFI program')
    pe = struct.unpack_from('<I', blob, 0x3c)[0]
    if blob[pe:pe + 4] != b'PE\0\0':
        raise SealError('not an EFI program')
    optional = pe + 24
    magic = struct.unpack_from('<H', blob, optional)[0]
    checksum = optional + 64
    directory = optional + (112 if magic == 0x20b else 96) + 8 * 4   # data directory 4: the certificate table
    cert_offset, cert_size = struct.unpack_from('<II', blob, directory)
    headers = struct.unpack_from('<I', blob, optional + 60)[0]
    digest = hashlib.sha256()
    digest.update(blob[:checksum])
    digest.update(blob[checksum + 4:directory])
    digest.update(blob[directory + 8:headers])
    count, size_optional = struct.unpack_from('<H', blob, pe + 6)[0], struct.unpack_from('<H', blob, pe + 20)[0]
    table = pe + 24 + size_optional
    sections = sorted(struct.unpack_from('<II', blob, table + 40 * i + 16)[::-1] for i in range(count))
    done = headers
    for offset, size in sections:
        if size:
            digest.update(blob[offset:offset + size])
            done = max(done, offset + size)
    end = cert_offset if cert_size else len(blob)
    if end > done:
        digest.update(blob[done:end])
    return digest.digest()


def file_hash(path, pe=False):
    with open(path, 'rb') as handle:
        blob = handle.read()
    return authenticode(blob) if pe else hashlib.sha256(blob).digest()


def entry(root, path):
    """A systemd-boot Type #1 entry: (kernel file, [initrd files], the command line systemd-boot gives the kernel).
    systemd-boot puts "initrd=<path>" first for each initrd line, with backslashes, then the options lines."""
    kernel, initrds, options = None, [], []
    with open(path, encoding='utf-8') as handle:
        for line in handle:
            key, _, value = line.strip().partition(' ')
            value = value.strip()
            if key == 'linux':
                kernel = value
            elif key == 'initrd':
                initrds.append(value)
            elif key == 'options' and value:
                options.append(value)
    if not kernel or not initrds:
        raise SealError(f'{os.path.basename(path)} names no kernel or no initrd')
    words = ['initrd=' + i.replace('/', '\\') for i in initrds] + options
    files = [os.path.join(root, p.lstrip('/\\').replace('\\', '/')) for p in [kernel] + initrds]
    return files[0], files[1:], ' '.join(words)


def initrd_digest(blobs):
    """What the kernel's EFI stub measures into PCR 9 for an entry's initrd lines: systemd-boot hands the kernel all of
    them as one, each but the last padded with zeros to a multiple of 4 bytes (systemd `src/boot/boot.c`
    `initrd_prepare()`; the last one's pad is kept out of the size since systemd issue 35439). Found in the test of
    22 December 2026: a start with two initrd lines (a test stick's add-on last) was predicted without the padding, so
    its seal did not open. A release boot line has one initrd line: nothing is padded."""
    joined = hashlib.sha256()
    blobs = list(blobs)
    for i, blob in enumerate(blobs):
        joined.update(blob)
        if i < len(blobs) - 1 and len(blob) % 4:
            joined.update(b'\0' * (4 - len(blob) % 4))
    return joined.digest()


def cmdline_digest(cmdline):
    """What the kernel's EFI stub (PCR 9) and systemd-boot 257 (PCR 12) measure for a Type #1 entry: the command line
    as systemd-boot passes it, in UTF-16 with its closing NUL (seen in the event log, 12 December 2026; systemd's own
    page says "without NUL", which is not what this version does)."""
    return hashlib.sha256((cmdline + '\0').encode('utf-16-le')).digest()


def running(events):
    """This start's shim, systemd-boot and kernel hashes (the last three programs in PCR 4), its command line hash and
    its initrd hash (PCR 9)."""
    programs = [digest for pcr, kind, digest, _ in events if pcr == 4 and kind == APPLICATION][-3:]
    nine = [digest for pcr, kind, digest, _ in events if pcr == 9 and kind == EV_EVENT_TAG]
    return {'shim': programs[0], 'loader': programs[1], 'kernel': programs[2], 'cmdline': nine[0], 'initrd': nine[1]}


def predict(events, shim, loader_hash, kernel, initrd, cmdline):
    """The PCR values of a start with these files (hashes) and this command line: {pcr: bytes}. PCR 7 is left out
    (None) when shim changes: a new shim can be approved by another db key, and brings its own SBAT level and
    Debian key; its start is then sealed to PCRs 4 and 9 only, until it is good (refresh seals it fully)."""
    now = running(events)
    apps =[i for i, (pcr, kind, _, _) in enumerate(events) if pcr == 4 and kind == APPLICATION][-3:]
    targets = dict(zip(apps, (shim, loader_hash, kernel)))
    nine = [i for i, (pcr, kind, _, _) in enumerate(events) if pcr == 9 and kind == EV_EVENT_TAG]
    targets[nine[0]] = cmdline
    targets[nine[1]] = initrd
    changed = [(pcr, kind, targets.get(i, digest), data) for i, (pcr, kind, digest, data) in enumerate(events)]
    return {4: replay(changed, 4), 9: replay(changed, 9), 7: replay(events, 7) if shim == now['shim'] else None}


# ---------- the vault's tokens ----------

def run(args):
    return subprocess.run(args, capture_output=True)


def header(target):
    done = run([CRYPTSETUP, 'luksDump', '--dump-json-metadata', target])
    if done.returncode:
        raise SealError('the vault header cannot be read')
    return json.loads(done.stdout)


def tpm_tokens(target):
    """{token id: (keyslot, [pcrs])} of the vault's systemd TPM tokens."""
    out = {}
    for number, token in header(target).get('tokens', {}).items():
        if token.get('type') == 'systemd-tpm2' and token.get('keyslots'):
            out[int(number)] = (int(token['keyslots'][0]), sorted(int(p) for p in token.get('tpm2-pcrs', [])))
    return out


def pcr_argument(values):
    """systemd-cryptenroll's --tpm2-pcrs= with each expected value: 4:sha256=<hex>+9:sha256=<hex>; a PCR given
    without a value is read from the TPM now."""
    parts = []
    for pcr in sorted(values):
        value = values[pcr]
        parts.append(str(pcr) if value is None else f'{pcr}:sha256={value.hex()}')
    return '+'.join(parts)


def enroll(target, values, unlock_key_file=None):
    """A new TPM token for these PCR values ({pcr: bytes or None for "as now"}); returns its key slot."""
    before = set(k for k, _ in tpm_tokens(target).values())
    # A vault just made is opened with its random key, which is then removed: only the TPM opens it afterwards.
    unlock = ['--unlock-key-file=' + unlock_key_file, '--wipe-slot=password'] if unlock_key_file \
        else ['--unlock-tpm2-device=auto']
    done = run([CRYPTENROLL, *unlock, '--tpm2-device=auto', '--tpm2-pcrs=' + pcr_argument(values), target])
    if done.returncode:
        raise SealError('the TPM did not take the seal: ' + done.stderr.decode(errors='replace')[-200:].replace('\n', ' '))
    after = set(k for k, _ in tpm_tokens(target).values())
    new = sorted(after - before)
    if len(new) != 1:
        raise SealError('the new seal could not be found in the vault header')
    return new[0]


def opens_with(target, keyslot):
    """Whether this start's TPM opens the vault through this key slot's token (nothing is opened)."""
    for number, (slot, _) in tpm_tokens(target).items():
        if slot == keyslot:
            done = run([CRYPTSETUP, 'open', '--test-passphrase', '--token-only', '--token-id', str(number), target])
            return done.returncode == 0
    return False


def wipe(target, keyslots):
    if keyslots:
        done = run([CRYPTENROLL, '--wipe-slot=' + ','.join(str(k) for k in sorted(keyslots)), target])
        if done.returncode:
            raise SealError('an old seal could not be removed: ' + done.stderr.decode(errors='replace')[-200:])


# ---------- the records ----------

def records_path(data):
    return os.path.join(data, RECORDS)


def load(data):
    try:
        with open(records_path(data), encoding='utf-8') as handle:
            got = json.load(handle)
        return got if isinstance(got, dict) and isinstance(got.get('tokens'), dict) else {'tokens': {}}
    except (OSError, ValueError):
        return {'tokens': {}}


def save(data, records):
    path = records_path(data)
    with open(path + '.new', 'w', encoding='utf-8') as handle:
        json.dump(records, handle, indent=1, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(path + '.new', path)


def combo_key(values):
    return '+'.join(f'{p}={values[p].hex()}' for p in sorted(values) if values[p] is not None)


def changed_pcrs(data):
    """After a start that did not open the vault: which of the sealed PCRs differ from every token's values (the
    support report's reason). [] when it cannot tell."""
    try:
        now = measured()
    except OSError:
        return []
    tokens = load(data).get('tokens', {}).values()
    if not tokens:
        return []
    best = None
    for token in tokens:
        expect = {int(p): bytes.fromhex(v) for p, v in token.get('pcrs', {}).items()}
        differ = [p for p in sorted(expect) if expect[p] != now.get(p)]
        if best is None or len(differ) < len(best):
            best = differ
    return best or []


def reason_text(pcrs):
    return '; '.join(NAMES.get(p, f'PCR {p}') for p in pcrs) or 'not known'


# ---------- keeping the tokens right ----------

def seal_new(target, unlock_key_file, data, log):
    """A vault just made (thinclient-tailnet): seal it to this start. Returns 'tpm-boot' (PCRs 4, 7, 9) or 'tpm' (PCR 7).
    The key file is the vault's random key, removed by the caller afterwards."""
    kind, got = mode()
    if kind == 'strong':
        now = measured()
        values = {p: now[p] for p in STRONG}
        slot = enroll(target, values, unlock_key_file)
        records = {'tokens': {str(slot): {'start': 'this start', 'pcrs': {str(p): v.hex() for p, v in values.items()}}}}
        try:
            save(data, records)
        except OSError as exc:   # the records only explain a later failure; the seal itself is made
            log(f'the seal\'s records were not written: {exc}')
        log('the vault is sealed to this PC\'s TPM 2.0 and to what started: PCRs 4, 7 and 9')
        return 'tpm-boot'
    enroll(target, {7: None}, unlock_key_file)
    try:
        save(data, {'tokens': {}})
    except OSError:
        pass
    log('the vault is sealed to this PC\'s TPM 2.0 and its Secure Boot state (PCR 7): ' + got)
    return 'tpm'


def refresh(target, data, starts, log):
    """Make the vault's TPM tokens match the starts that can come next, after this start opened it.

    starts: [(label, shim hash, systemd-boot hash, kernel hash, initrd hash, command line)] for every start that can
    come next (the good slot, a slot on trial, new boot programs on trial). This start's own values are always kept.
    On a PC that can only be sealed to PCR 7 nothing changes. Returns a short text for the log."""
    kind, got = mode()
    if kind != 'strong':
        return 'kept the Secure Boot seal (PCR 7): ' + got
    events = got
    now = measured()
    want = {combo_key({p: now[p] for p in STRONG}): ('this start', {p: now[p] for p in STRONG})}
    for label, shim, loader_hash, kernel, initrd, cmdline in starts:
        values = predict(events, shim, loader_hash, kernel, initrd, cmdline_digest(cmdline))
        values = {p: v for p, v in values.items() if v is not None}
        want.setdefault(combo_key(values), (label, values))
    if len(want) > MAX_TOKENS:
        raise SealError(f'{len(want)} starts are possible at once; at most {MAX_TOKENS} are sealed')
    records = load(data)
    tokens = tpm_tokens(target)
    by_slot = {slot: pcrs for slot, pcrs in tokens.values()}
    have = {}
    for slot, info in records.get('tokens', {}).items():
        if int(slot) in by_slot:
            key = combo_key({int(p): bytes.fromhex(v) for p, v in info.get('pcrs', {}).items()})
            have.setdefault(key, int(slot))
    made = []
    for key, (label, values) in want.items():
        if key in have:
            records['tokens'][str(have[key])]['start'] = label
            continue
        slot = enroll(target, values)
        records['tokens'][str(slot)] = {'start': label, 'pcrs': {str(p): v.hex() for p, v in values.items()}}
        have[key] = slot
        made.append(slot)
    keep = {have[key] for key in want}
    current = have[next(iter(want))]
    if not opens_with(target, current):
        raise SealError('the seal made for this start does not open the vault; nothing was removed')
    stale = set(by_slot) - keep        # tokens no coming start can use, and PCR-7-only tokens from before P224
    records['tokens'] = {s: v for s, v in records['tokens'].items() if int(s) in keep}
    save(data, records)
    wipe(target, stale)
    save(data, records)
    text = f'{len(keep)} seal(s) kept ({", ".join(sorted(set(want[k][0] for k in want)))})'
    if made:
        text += f'; {len(made)} new'
    if stale:
        text += f'; {len(stale)} removed'
    log('vault seal: ' + text)
    return text
