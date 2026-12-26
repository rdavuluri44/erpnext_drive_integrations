#!/usr/bin/env python3
"""The thin client's reusable Debian base (P303): its key, its file manifest, the checks around it.

build.sh makes the installed Debian system (mmdebstrap and stage 1, customize-base.sh) once per key and keeps it in a
cache folder; every build copies it and lays our own files over the copy (stage 2, customize.sh). This tool:

  key        the base's key: SHA-256 of one canonical JSON document holding everything that goes into the base
  manifest   a file list of a folder (path, type, mode, owner, size, link target, content SHA-256; no times) and its
             SHA-256; the same tree gives the same hash
  record     write base.json for a freshly built base (key document, key, manifest hash, packages, times)
  verify     check a cached base against its record before use (a mismatch stops the build; the base is never
             repaired in place)
  same-packages  stage 2's check: /var/lib/dpkg/status and the kernel modules unchanged from the base
  prune      keep the newest N bases and stay under the cache budget (at most 6 GB, owner, 19 December 2026)
  compare    two manifests (or two folders): the paths that differ, for the proof that a cached build equals a
             from-scratch build

Written with AI assistance (Claude Code).
"""
import argparse
import calendar
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import sys
import time
from concurrent.futures import ThreadPoolExecutor

# Bump to retire every cached base on purpose (the format of the base or of its record changed).
FORMAT = 1
# Kept per owner's decision 3 (19 December 2026): two bases (current and previous), at most 6 GB with one work tree.
KEEP_BASES = 2
BUDGET_GB = 6
# The base is made again from scratch at least this often, even when its key is unchanged.
MAX_AGE_DAYS = 7

# mmdebstrap's options, in one place: build.sh reads them from here (mmopts), and they are part of the key.
MMDEBSTRAP_OPTIONS = [
    '--variant=minbase', '--mode=root', '--format=directory',
    '--aptopt=Acquire::Check-Valid-Until "false"',
    '--aptopt=APT::Install-Recommends "false"',
    '--aptopt=Acquire::Retries "3"',
    '--dpkgopt=path-exclude=/usr/share/man/*',
    '--dpkgopt=path-exclude=/usr/share/info/*',
    '--dpkgopt=path-exclude=/usr/share/doc/*',
    '--dpkgopt=path-include=/usr/share/doc/*/copyright',
    '--dpkgopt=path-exclude=/usr/share/locale/*',
    '--dpkgopt=path-include=/usr/share/locale/locale.alias',
]
# The build.env values stage 1 may read; nothing else reaches it (build.sh writes base.env from these only).
BASE_ENV_KEYS = ('TC_SUITE', 'TC_SOURCES', 'TC_PACKAGES', 'TC_DROP_MODULE_DIRS', 'TC_DROP_WIFI_FIRMWARE',
                 'TC_LANGUAGE', 'TC_TAILSCALE_URL', 'TC_TAILSCALE_SHA256', 'TC_OWN_DEBS', 'TC_OWN_DEBS_VERSIONS')
SNAPSHOT = re.compile(r'/(\d{8}T\d{6}Z)(?:/|\s|$)')


def read_env(path):
    """build.env (KEY=shell-quoted value lines, written by thinclient.py render) as a dict."""
    values = {}
    with open(path, encoding='utf-8') as fh:
        text = fh.read()
    # One NAME=value per line; a quoted value may span lines (TC_SOURCES).
    lexer = shlex.shlex(text, posix=True)
    lexer.whitespace_split = True
    lexer.whitespace = '\n'
    lexer.commenters = ''
    for token in lexer:
        name, sep, value = token.partition('=')
        if sep and re.fullmatch(r'[A-Z_][A-Z0-9_]*', name):
            values[name] = value
    return values


def snapshot_epoch(sources):
    """The Debian snapshot's time (from the sources' URLs) as seconds, or None without a snapshot."""
    found = sorted(set(SNAPSHOT.findall(sources)))
    if len(found) != 1:
        return None
    return calendar.timegm(time.strptime(found[0], '%Y%m%dT%H%M%SZ'))


def key_document(env, base_script, builder, tools_mirror, fallback_epoch):
    """Everything that goes into the base. The base's own SOURCE_DATE_EPOCH is the snapshot's time, so two builds
    of the same snapshot make the same base whatever their commit; without a snapshot it is the build's, and part of
    the key (such a base is not reproducible anyway)."""
    with open(base_script, 'rb') as fh:
        script_sha = hashlib.sha256(fh.read()).hexdigest()
    epoch = snapshot_epoch(env.get('TC_SOURCES', ''))
    return {
        'format': FORMAT,
        'suite': env['TC_SUITE'],
        'sources': env['TC_SOURCES'].split('\n'),
        'packages': env['TC_PACKAGES'].split(','),
        'mmdebstrap_options': MMDEBSTRAP_OPTIONS,
        'builder_image': builder,
        'tools_mirror': tools_mirror,
        'base_script_sha256': script_sha,
        'drop_module_dirs': env['TC_DROP_MODULE_DIRS'].split(),
        'drop_wifi_firmware': env['TC_DROP_WIFI_FIRMWARE'],
        'language': env['TC_LANGUAGE'],
        'tailscale': {'url': env['TC_TAILSCALE_URL'], 'sha256': env['TC_TAILSCALE_SHA256']},
        # Our own Debian packages (thinclient.py OWN_DEBS, 24 December 2026): their SHA-256s and versions
        'own_debs': {'files': env['TC_OWN_DEBS'].split('\n'), 'versions': env['TC_OWN_DEBS_VERSIONS']},
        'base_epoch': epoch if epoch is not None else int(fallback_epoch),
    }


def key_of(doc):
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _file_sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _xattrs(path):
    try:
        names = sorted(os.listxattr(path, follow_symlinks=False))
    except (OSError, AttributeError):
        return ''
    out = []
    for n in names:
        try:
            out.append(f'{n}={os.getxattr(path, n, follow_symlinks=False).hex()}')
        except OSError:
            pass
    return ','.join(out)


def manifest_lines(top, exclude=()):
    """One line per path under top, sorted: path, type, mode, uid:gid, size, link target or content SHA-256, xattrs.
    File times are left out on purpose. exclude: top-level folder names to skip (as mksquashfs -e does)."""
    entries, files = [], []
    for d, dirs, names in os.walk(top):
        rel_d = os.path.relpath(d, top)
        if rel_d == '.':
            dirs[:] = [x for x in dirs if x not in exclude]
        for name in sorted(dirs + names):
            p = os.path.join(d, name)
            rel = os.path.normpath(os.path.join(rel_d, name))
            st = os.lstat(p)
            entries.append((rel, st, p))
            if stat.S_ISREG(st.st_mode):
                files.append(p)
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        shas = dict(zip(files, pool.map(_file_sha, files)))
    lines = []
    for rel, st, p in entries:
        m = st.st_mode
        if stat.S_ISREG(m):
            kind, what, size = 'f', shas[p], st.st_size
        elif stat.S_ISLNK(m):
            kind, what, size = 'l', os.readlink(p), 0
        elif stat.S_ISDIR(m):
            kind, what, size = 'd', '', 0
        elif stat.S_ISCHR(m) or stat.S_ISBLK(m):
            kind, what, size = ('c' if stat.S_ISCHR(m) else 'b'), f'{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}', 0
        else:
            kind, what, size = 'o', '', 0
        lines.append(f'{rel}\t{kind}\t{stat.S_IMODE(m):04o}\t{st.st_uid}:{st.st_gid}\t{size}\t{what}\t{_xattrs(p)}')
    lines.sort()
    return lines


def manifest_hash(lines):
    return hashlib.sha256(('\n'.join(lines) + '\n').encode('utf-8', 'surrogateescape')).hexdigest()


def write_manifest(lines, path):
    with open(path, 'w', encoding='utf-8', errors='surrogateescape') as fh:
        fh.write('\n'.join(lines) + '\n')


def read_manifest(path):
    with open(path, encoding='utf-8', errors='surrogateescape') as fh:
        return [line for line in fh.read().split('\n') if line]


def compare(a_lines, b_lines, ignore=()):
    """The paths that differ between two manifests: only in A, only in B, and changed (with the fields that differ).
    ignore: regular expressions of paths whose difference is documented and accepted."""
    pat = [re.compile(x) for x in ignore]
    a = {line.split('\t', 1)[0]: line for line in a_lines}
    b = {line.split('\t', 1)[0]: line for line in b_lines}
    names = ('type', 'mode', 'owner', 'size', 'content', 'xattrs')
    report = {'only_a': [], 'only_b': [], 'changed': [], 'ignored': []}
    for path in sorted(set(a) | set(b)):
        if a.get(path) == b.get(path):
            continue
        if any(p.search(path) for p in pat):
            report['ignored'].append(path)
        elif path not in b:
            report['only_a'].append(path)
        elif path not in a:
            report['only_b'].append(path)
        else:
            fa, fb = a[path].split('\t')[1:], b[path].split('\t')[1:]
            report['changed'].append({'path': path, 'fields': [n for n, x, y in zip(names, fa, fb) if x != y]})
    return report


def _dpkg_and_modules(root):
    status = os.path.join(root, 'var/lib/dpkg/status')
    mods = os.path.join(root, 'usr/lib/modules')
    return _file_sha(status), manifest_hash(manifest_lines(mods)) if os.path.isdir(mods) else ''


def cmd_key(a):
    env = read_env(a.env)
    doc = key_document(env, a.base_script, a.builder, a.tools_mirror, a.epoch)
    k = key_of(doc)
    with open(a.out, 'w', encoding='utf-8') as fh:
        json.dump({'key': k, 'document': doc}, fh, indent=1, sort_keys=True)
    if a.base_env:
        with open(a.base_env, 'w', encoding='utf-8') as fh:
            fh.write(''.join(f'{n}={shlex.quote(env[n])}\n' for n in BASE_ENV_KEYS))
    print(k)


def cmd_mmopts(a):
    sys.stdout.write('\0'.join(MMDEBSTRAP_OPTIONS) + '\0')


def cmd_record(a):
    with open(a.key_json, encoding='utf-8') as fh:
        keyed = json.load(fh)
    lines = manifest_lines(os.path.join(a.base, 'root'))
    write_manifest(lines, os.path.join(a.base, 'manifest.txt'))
    status_sha, modules_sha = _dpkg_and_modules(os.path.join(a.base, 'root'))
    record = {
        'format': FORMAT, 'key': keyed['key'], 'document': keyed['document'],
        'manifest_sha256': manifest_hash(lines), 'paths': len(lines),
        'dpkg_status_sha256': status_sha, 'modules_sha256': modules_sha,
        'built_at': int(time.time()), 'build_seconds': a.seconds,
    }
    with open(os.path.join(a.base, 'base.json'), 'w', encoding='utf-8') as fh:
        json.dump(record, fh, indent=1, sort_keys=True)
    print(f"base {keyed['key'][:12]}: {len(lines)} paths, manifest {record['manifest_sha256'][:16]}")


def load_record(base):
    with open(os.path.join(base, 'base.json'), encoding='utf-8') as fh:
        return json.load(fh)


def cmd_verify(a):
    """Exit 0: the base is its record. 3: different (marked bad). 4: older than MAX_AGE_DAYS (make it again)."""
    rec = load_record(a.base)
    if rec.get('format') != FORMAT or rec.get('key') != os.path.basename(os.path.normpath(a.base)):
        print('base check: the record does not belong to this cache entry', file=sys.stderr)
        return 3
    age = (time.time() - rec['built_at']) / 86400
    if age > MAX_AGE_DAYS and not a.ignore_age:
        print(f'base check: built {age:.1f} days ago (more than {MAX_AGE_DAYS}): make it again')
        return 4
    started = time.time()
    lines = manifest_lines(os.path.join(a.base, 'root'))
    got = manifest_hash(lines)
    if got != rec['manifest_sha256']:
        want = read_manifest(os.path.join(a.base, 'manifest.txt'))
        diff = compare(want, lines)
        for kind in ('only_a', 'only_b', 'changed'):
            for item in diff[kind][:10]:
                print(f'  {kind}: {item}', file=sys.stderr)
        with open(os.path.join(a.base, 'BAD'), 'w', encoding='utf-8') as fh:
            fh.write(f'manifest {got} is not the recorded {rec["manifest_sha256"]}\n')
        print('base check: the cached base is not its record; marked bad, the build stops', file=sys.stderr)
        return 3
    print(f'base check: {len(lines)} paths match the record ({time.time() - started:.0f} s)')
    return 0


def cmd_same_packages(a):
    rec = load_record(a.base)
    status_sha, modules_sha = _dpkg_and_modules(a.root)
    bad = []
    if status_sha != rec['dpkg_status_sha256']:
        bad.append('/var/lib/dpkg/status')
    if modules_sha != rec['modules_sha256']:
        bad.append('/usr/lib/modules')
    if bad:
        print(f"stage 2 changed packages ({', '.join(bad)}); move that step to the base (customize-base.sh)",
              file=sys.stderr)
        return 5
    print('stage 2 check: packages and kernel modules are the base\'s')
    return 0


def _du(path):
    total = 0
    for d, _, names in os.walk(path):
        for n in names:
            try:
                total += os.lstat(os.path.join(d, n)).st_blocks * 512
            except OSError:
                pass
    return total


def cmd_prune(a):
    """Remove bad, unfinished and surplus bases: keep the newest KEEP_BASES good ones (the one in use always), then
    the oldest go while the cache is over its budget."""
    top = os.path.join(a.cache, 'base')
    if not os.path.isdir(top):
        return 0
    good, removed = [], []
    for name in os.listdir(top):
        p = os.path.join(top, name)
        if name == a.keep:
            continue
        if (name.endswith('.tmp') or os.path.exists(os.path.join(p, 'BAD'))
                or not os.path.exists(os.path.join(p, 'base.json'))):
            shutil.rmtree(p, ignore_errors=True)
            removed.append(name)
            continue
        good.append((load_record(p).get('built_at', 0), name))
    good.sort(reverse=True)
    keep_others = KEEP_BASES - (1 if a.keep else 0)
    for _, name in good[keep_others:]:
        shutil.rmtree(os.path.join(top, name), ignore_errors=True)
        removed.append(name)
    good = good[:keep_others]
    while good and _du(a.cache) > BUDGET_GB * 1e9:
        _, name = good.pop()
        shutil.rmtree(os.path.join(top, name), ignore_errors=True)
        removed.append(name)
    for name in removed:
        print(f'cache: removed base {name[:12]}')
    print(f'cache: {_du(a.cache) / 1e9:.1f} GB in {a.cache} (budget {BUDGET_GB} GB)')
    return 0


def cmd_manifest(a):
    lines = manifest_lines(a.dir, exclude=tuple(a.exclude or ()))
    if a.out:
        write_manifest(lines, a.out)
    print(manifest_hash(lines))


def cmd_compare(a):
    def load(x):
        return read_manifest(x) if os.path.isfile(x) else manifest_lines(x)
    report = compare(load(a.a), load(a.b), a.ignore or ())
    print(json.dumps(report, indent=1))
    return 0 if not (report['only_a'] or report['only_b'] or report['changed']) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('key')
    p.add_argument('--env', required=True)
    p.add_argument('--base-script', required=True)
    p.add_argument('--builder', default='host')
    p.add_argument('--tools-mirror', default='')
    p.add_argument('--epoch', type=int, default=0)
    p.add_argument('--out', required=True)
    p.add_argument('--base-env')
    p.set_defaults(fn=cmd_key)
    sub.add_parser('mmopts').set_defaults(fn=cmd_mmopts)
    p = sub.add_parser('record')
    p.add_argument('--base', required=True)
    p.add_argument('--key-json', required=True)
    p.add_argument('--seconds', type=int, default=0)
    p.set_defaults(fn=cmd_record)
    p = sub.add_parser('verify')
    p.add_argument('--base', required=True)
    p.add_argument('--ignore-age', action='store_true')
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser('same-packages')
    p.add_argument('--base', required=True)
    p.add_argument('--root', required=True)
    p.set_defaults(fn=cmd_same_packages)
    p = sub.add_parser('prune')
    p.add_argument('--cache', required=True)
    p.add_argument('--keep', default='')
    p.set_defaults(fn=cmd_prune)
    p = sub.add_parser('manifest')
    p.add_argument('dir')
    p.add_argument('--out')
    p.add_argument('--exclude', action='append')
    p.set_defaults(fn=cmd_manifest)
    p = sub.add_parser('compare')
    p.add_argument('a')
    p.add_argument('b')
    p.add_argument('--ignore', action='append')
    p.set_defaults(fn=cmd_compare)
    a = ap.parse_args(argv)
    return a.fn(a) or 0


if __name__ == '__main__':
    sys.exit(main())
