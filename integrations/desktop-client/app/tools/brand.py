"""Gives wc.exe (CEF's starter) the icon and the version block of wc.dll: Windows shows them in its lists and
notifications.  brand.py <wc.dll> <wc.exe>"""
import ctypes
import ctypes.wintypes as w
import sys

k = ctypes.WinDLL("kernel32", use_last_error=True)
P = ctypes.c_void_p
k.LoadLibraryExW.restype = P
k.LoadLibraryExW.argtypes = [w.LPCWSTR, P, w.DWORD]
k.FreeLibrary.argtypes = [P]
k.FindResourceExW.restype = P
k.FindResourceExW.argtypes = [P, P, P, w.WORD]
k.SizeofResource.argtypes = [P, P]
k.LoadResource.restype = k.LockResource.restype = P
k.LoadResource.argtypes = [P, P]
k.LockResource.argtypes = [P]
k.BeginUpdateResourceW.restype = P
k.BeginUpdateResourceW.argtypes = [w.LPCWSTR, w.BOOL]
k.UpdateResourceW.argtypes = [P, P, P, w.WORD, P, w.DWORD]
k.EndUpdateResourceW.argtypes = [P, w.BOOL]
ENUM_NAMES = ctypes.WINFUNCTYPE(w.BOOL, P, P, P, P)
ENUM_LANGS = ctypes.WINFUNCTYPE(w.BOOL, P, P, P, w.WORD, P)
k.EnumResourceNamesW.argtypes = [P, P, ENUM_NAMES, P]
k.EnumResourceLanguagesW.argtypes = [P, P, P, ENUM_LANGS, P]
ICON, GROUP, VERSION = 3, 14, 16


def fail(what):
    raise ctypes.WinError(ctypes.get_last_error(), what)


def read(path):
    """[(type, name, language, bytes)] of the icons and the version block."""
    module, found = k.LoadLibraryExW(path, None, 2 | 0x20), []
    if not module:
        fail(path)
    for kind in (ICON, GROUP, VERSION):
        names = []

        def name(_m, _t, n, _p):
            names.append(n if n < 65536 else ctypes.wstring_at(n))
            return True
        k.EnumResourceNamesW(module, kind, ENUM_NAMES(name), None)
        for n in names:
            text = ctypes.create_unicode_buffer(n) if isinstance(n, str) else None
            where, langs = ctypes.cast(text, P) if text else n, []

            def lang(_m, _t, _n, number, _p):
                langs.append(number)
                return True
            k.EnumResourceLanguagesW(module, kind, where, ENUM_LANGS(lang), None)
            for number in langs:
                block = k.FindResourceExW(module, kind, where, number)
                size = k.SizeofResource(module, block)
                found.append((kind, n, number, ctypes.string_at(k.LockResource(k.LoadResource(module, block)), size)))
    k.FreeLibrary(module)
    return found


ours, theirs = read(sys.argv[1]), read(sys.argv[2])
if {kind for kind, *_ in ours} != {ICON, GROUP, VERSION}:
    sys.exit("wc.dll has no icon or no version block")
update = k.BeginUpdateResourceW(sys.argv[2], False) or fail("begin")


def put(kind, name, language, data):
    text = ctypes.create_unicode_buffer(name) if isinstance(name, str) else None
    if not k.UpdateResourceW(update, kind, ctypes.cast(text, P) if text else name, language, data, len(data) if data else 0):
        fail("update")


for kind, name, language, _ in theirs:
    put(kind, name, language, None)
for kind, name, language, data in ours:
    put(kind, name, language, data)
if not k.EndUpdateResourceW(update, False):
    fail("end")
if sorted(map(repr, read(sys.argv[2]))) != sorted(map(repr, ours)):
    sys.exit("wc.exe does not hold what was written")
