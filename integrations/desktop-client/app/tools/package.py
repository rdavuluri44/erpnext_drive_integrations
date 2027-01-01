"""Puts the app together from the pinned Electron.  package.py --work DIR [--name N] [--version V] [--icons PNG ...] [--config FILE] [--checks]
-> <work>/package (or <work>/package-checks, with tests/e2e/checks.js in it: for the build machine only).
Downloads Electron once, checks its size and SHA-256. Needs Windows and Python, no packages. Written with AI assistance (Claude)."""
import argparse
import ctypes
import ctypes.wintypes as w
import hashlib
import json
import pathlib
import re
import shutil
import struct
import sys
import urllib.request
import zipfile

APP = pathlib.Path(__file__).resolve().parent.parent
REPO = APP.parent.parent.parent
LOCK = json.loads((APP / "electron.lock.json").read_text("utf-8"))
# In the order of Electron's list: no Node start by an environment variable, cookies encrypted, no NODE_OPTIONS, no --inspect, the
# archive checked against the exe, no app but the archive, -, no more rights for file://, WebAssembly as it is.
FUSES, SENTINEL = b"010011001", b"dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX"
ICON, GROUP, VERSION = 3, 14, 16


def own_keys(config):
    """'' or why this config.json makes no package: the example's keys sign for nobody, so only a test site's or a trial package may trust them."""
    keys = lambda c: {str(v) for k, v in (c.get("trusted_phones") or {}).items() if k in ("owner", "admin")}
    example = json.loads((APP / "config.example.json").read_text("utf-8"))
    channels = {config.get("update_channel") or "stable", (config.get("trusted_phones") or {}).get("channel") or "stable"}
    if all(c == "test" or c.startswith("trial") for c in channels) or not keys(config) & keys(example):
        return ""
    return "config.json: trusted_phones holds the example's keys (example_keys). Put in the phones of the owner and the administrator."


def fetch(work):
    zip_ = work / f"electron-{LOCK['version']}.zip"
    if not zip_.exists():
        part = zip_.with_suffix(".part")
        for attempt in range(4):
            try:
                with urllib.request.urlopen(LOCK["url"], timeout=60) as answer, part.open("wb") as out:
                    shutil.copyfileobj(answer, out, 1 << 20)
                break
            except OSError as error:
                print("download failed:", type(error).__name__, file=sys.stderr)
                if attempt == 3:
                    raise
        part.rename(zip_)
    if zip_.stat().st_size != LOCK["size"]:
        sys.exit("Electron: the size is not the pinned one")
    with zip_.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != LOCK["sha256"]:
            sys.exit("Electron: the checksum is not the pinned one")
    return zip_


def asar(files):
    """(the archive, the SHA-256 of its list): the list names every file with its own SHA-256."""
    head, body = {"files": {}}, b""
    for name, data in files.items():
        block = 4 << 20
        blocks = [hashlib.sha256(data[i:i + block]).hexdigest() for i in range(0, max(len(data), 1), block)]
        head["files"][name] = {"size": len(data), "offset": str(len(body)), "integrity": {"algorithm": "SHA256", "hash": hashlib.sha256(data).hexdigest(), "blockSize": block, "blocks": blocks}}
        body += data
    text = json.dumps(head, separators=(",", ":")).encode()
    pad = -len(text) % 4
    pickle = struct.pack("<II", 4 + len(text) + pad, len(text)) + text + bytes(pad)
    return struct.pack("<II", 4, len(pickle)) + pickle + body, hashlib.sha256(text).hexdigest()


def fuses(data):
    at = data.find(SENTINEL) + len(SENTINEL)
    if data.count(SENTINEL) != 1 or data[at] != 1 or data[at + 1] != len(FUSES):
        sys.exit("Electron: its switches are not where they were")
    data[at + 2:at + 2 + len(FUSES)] = FUSES


def icon(pictures):
    """[(number, one picture)] and the list that Windows reads."""
    found = []
    for path in pictures:
        data = pathlib.Path(path).read_bytes()
        width, height = struct.unpack(">II", data[16:24])
        if data[:8] != b"\x89PNG\r\n\x1a\n" or width != height or width > 256:
            sys.exit(f"{path} is not a square PNG file of up to 256 pixels")
        found.append((width, data))
    found.sort(key=lambda f: f[0])
    group = struct.pack("<HHH", 0, 1, len(found))
    for number, (width, data) in enumerate(found, 1):
        group += struct.pack("<BBBBHHIH", width % 256, width % 256, 0, 0, 1, 32, len(data), number)
    return [(n, d) for n, (_, d) in enumerate(found, 1)], group


def version_block(name, version):
    numbers = [int(n) for n in re.match(r"(\d+)\.(\d+)\.(\d+)", version).groups()] + [0]

    def node(key, value=b"", children=(), text=False):
        body = key.encode("utf-16-le") + b"\0\0"
        body += bytes(-(6 + len(body)) % 4) + value
        for child in children:
            body += bytes(-(6 + len(body)) % 4) + child
        return struct.pack("<HHH", 6 + len(body), len(value) // 2 if text else len(value), int(text)) + body
    high, low = numbers[0] << 16 | numbers[1], numbers[2] << 16 | numbers[3]
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x10000, high, low, high, low, 0x3F, 0, 0x40004, 1, 0, 0, 0)
    words = {"FileDescription": name, "ProductName": name, "FileVersion": version, "ProductVersion": version, "InternalName": "wc", "OriginalFilename": "wc.exe"}
    strings = [node(k, (v + "\0").encode("utf-16-le"), text=True) for k, v in words.items()]
    return node("VS_VERSION_INFO", fixed, [node("StringFileInfo", children=[node("040904b0", children=strings, text=True)], text=True),
                                         node("VarFileInfo", children=[node("Translation", struct.pack("<HH", 0x409, 1200))], text=True)])


class Resources:
    """What Windows shows of a program, and where Electron keeps its archive's checksum."""
    P = ctypes.c_void_p

    def __init__(self):
        P, k = self.P, ctypes.WinDLL("kernel32", use_last_error=True)
        self.k = k
        for name, args, back in (("LoadLibraryExW", [w.LPCWSTR, P, w.DWORD], P), ("FreeLibrary", [P], w.BOOL), ("FindResourceExW", [P, P, P, w.WORD], P), ("SizeofResource", [P, P], w.DWORD),
                                 ("LoadResource", [P, P], P), ("LockResource", [P], P), ("BeginUpdateResourceW", [w.LPCWSTR, w.BOOL], P), ("UpdateResourceW", [P, P, P, w.WORD, P, w.DWORD], w.BOOL), ("EndUpdateResourceW", [P, w.BOOL], w.BOOL)):
            f = getattr(k, name)
            f.argtypes, f.restype = args, back
        self.NAMES, self.LANGS = ctypes.WINFUNCTYPE(w.BOOL, P, P, P, P), ctypes.WINFUNCTYPE(w.BOOL, P, P, P, w.WORD, P)
        k.EnumResourceNamesW.argtypes, k.EnumResourceLanguagesW.argtypes = [P, P, self.NAMES, P], [P, P, P, self.LANGS, P]

    def _name(self, n):
        return (ctypes.cast(ctypes.create_unicode_buffer(n), self.P) if isinstance(n, str) else n)      # the pointer keeps its text

    def read(self, path, kinds):
        module, found = self.k.LoadLibraryExW(str(path), None, 2 | 0x20), {}
        for kind in kinds:
            names = []
            self.k.EnumResourceNamesW(module, self._name(kind), self.NAMES(lambda _m, _t, n, _p: names.append(n if n < 65536 else ctypes.wstring_at(n)) or True), None)
            for n in names:
                langs = []
                t, x = self._name(kind), self._name(n)
                self.k.EnumResourceLanguagesW(module, t, x, self.LANGS(lambda _m, _t, _n, number, _p: langs.append(number) or True), None)
                for number in langs:
                    block = self.k.FindResourceExW(module, t, x, number)
                    found[kind, n, number] = ctypes.string_at(self.k.LockResource(self.k.LoadResource(module, block)), self.k.SizeofResource(module, block))
        self.k.FreeLibrary(module)
        return found

    def write(self, path, changes):
        update = self.k.BeginUpdateResourceW(str(path), False)
        if not update:
            raise ctypes.WinError(ctypes.get_last_error())
        for (kind, name, language), data in changes.items():
            t, n = self._name(kind), self._name(name)
            if not self.k.UpdateResourceW(update, t, n, language, data, len(data) if data else 0):
                raise ctypes.WinError(ctypes.get_last_error())
        if not self.k.EndUpdateResourceW(update, False):
            raise ctypes.WinError(ctypes.get_last_error())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", required=True, type=pathlib.Path)
    p.add_argument("--name", default="WC")
    p.add_argument("--version", default="0.1.0")
    p.add_argument("--icons", nargs="*", default=[REPO / "branding" / "unformat" / f"favicon-{n}.png" for n in (16, 32, 48, 192)])
    p.add_argument("--config", type=pathlib.Path)
    p.add_argument("--checks", action="store_true")
    a = p.parse_args()
    if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}(-[0-9a-z.-]+)?", a.version):
        sys.exit("--version is 1.2.3")
    wrong = a.config and own_keys(json.loads(a.config.read_text("utf-8-sig")))
    if wrong:
        sys.exit(wrong)
    a.work.mkdir(parents=True, exist_ok=True)
    out = a.work / ("package-checks" if a.checks else "package")
    if out.exists():
        shutil.rmtree(out)
    with zipfile.ZipFile(fetch(a.work)) as z:
        for n in z.namelist():
            if n.endswith("/") or n in ("version", "resources/default_app.asar") or n.startswith("locales/") and n != "locales/en-US.pak":
                continue
            target = {"electron.exe": "wc.exe", "LICENSE": "licences/ELECTRON-LICENSE.txt", "LICENSES.chromium.html": "licences/CHROMIUM-LICENSES.html"}.get(n, n)
            if ".." in n or ":" in n:
                sys.exit("Electron: a name in it leads out of the folder")
            (out / target).parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as from_, (out / target).open("wb") as to:
                shutil.copyfileobj(from_, to, 1 << 20)
    shutil.copy(REPO / "LICENSE", out / "licences" / "LICENSE.txt")

    files = {"package.json": json.dumps({"name": "wc", "productName": a.name, "version": a.version, "main": "main.js"}).encode()}
    files |= {f.name: f.read_bytes() for f in sorted((APP / "src").glob("*.js"))}
    if "checks.js" in files:
        sys.exit("src/checks.js: the build machine's own part does not belong there")
    never = REPO / "erpnext_drive_integrations" / "thinclient_sessions" / "web_never.json"
    files["web_never.json"] = never.read_bytes()
    for name in ("grey.js", "grey.json"):      # "Report error": one rule for every client
        files[name] = (REPO / "erpnext_drive_integrations" / "error_reports" / name).read_bytes()
    if a.checks:
        files["checks.js"] = (APP / "tests" / "e2e" / "checks.js").read_bytes()
        files["web_never.json"] = json.dumps({"version": 1, "hosts": {"mail": [], "transfer": ["never.example.com"], "storage": [], "social": []}}).encode()
    archive, checksum = asar(files)
    (out / "resources").mkdir(exist_ok=True)
    (out / "resources" / "app.asar").write_bytes(archive)

    exe = out / "wc.exe"
    data = bytearray(exe.read_bytes())
    fuses(data)
    exe.write_bytes(data)
    del data
    r = Resources()
    changes = {key: None for key in r.read(exe, (ICON, GROUP, VERSION))}
    pictures, group = icon(a.icons)
    changes |= {(ICON, n, 1033): d for n, d in pictures}
    changes[GROUP, 1, 1033] = group
    changes[VERSION, 1, 1033] = version_block(a.name, a.version)
    changes["INTEGRITY", "ELECTRONASAR", 1033] = json.dumps([{"file": "resources\\app.asar", "alg": "SHA256", "value": checksum}]).encode()
    r.write(exe, changes)
    if r.read(exe, (ICON, GROUP, VERSION, "INTEGRITY")) != {k: v for k, v in changes.items() if v is not None}:
        sys.exit("wc.exe does not hold what was written")

    (out / "pages").mkdir()
    for f in (APP / "pages").iterdir():
        if f.suffix in (".html", ".css", ".js", ".svg"):
            shutil.copy(f, out / "pages")
    if a.config:
        shutil.copy(a.config, out / "config.json")
    print(out)


if __name__ == "__main__":
    main()
