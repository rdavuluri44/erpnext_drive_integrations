"""The Windows calls the checks need, by ctypes: processes and what each may do, windows, keys."""
import ctypes
import ctypes.wintypes as w
from ctypes import byref, c_void_p, sizeof

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")


class Entry(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", c_void_p), ("module", w.DWORD),
                ("threads", w.DWORD), ("parent", w.DWORD), ("base", w.LONG), ("flags", w.DWORD), ("name", w.WCHAR * 260)]


kernel32.OpenProcess.restype = w.HANDLE
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
advapi32.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
advapi32.GetSidSubAuthority.restype = ctypes.POINTER(w.DWORD)
advapi32.GetSidSubAuthority.argtypes = [c_void_p, w.DWORD]
advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
advapi32.GetSidSubAuthorityCount.argtypes = [c_void_p]
ntdll.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, c_void_p, w.ULONG, c_void_p]


def processes():
    """{pid: (parent pid, program name)}"""
    snapshot, entry, found = kernel32.CreateToolhelp32Snapshot(2, 0), Entry(size=sizeof(Entry)), {}
    more = kernel32.Process32FirstW(snapshot, byref(entry))
    while more:
        found[entry.pid] = (entry.parent, entry.name)
        more = kernel32.Process32NextW(snapshot, byref(entry))
    kernel32.CloseHandle(snapshot)
    return found


def tree(pid):
    """This process and all below it."""
    everyone, ids = processes(), [pid]
    for parent in ids:
        ids += [p for p, (up, _) in everyone.items() if up == parent and p not in ids]
    return [p for p in ids if p in everyone]


def command_line(pid):
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    buffer = ctypes.create_string_buffer(65536)
    ok = ntdll.NtQueryInformationProcess(handle, 60, buffer, sizeof(buffer), None) == 0
    kernel32.CloseHandle(handle)
    if not ok:
        return ""
    length = ctypes.cast(buffer, ctypes.POINTER(w.USHORT))[0]
    return ctypes.wstring_at(ctypes.cast(buffer, ctypes.POINTER(c_void_p))[1], length // 2)


def rights(pid):
    """What the process may do: {integrity, restricting, privileges}, or None."""
    handle, tok = kernel32.OpenProcess(0x1000, False, pid), w.HANDLE()
    if not handle:
        return None
    ok = advapi32.OpenProcessToken(handle, 8, byref(tok))
    kernel32.CloseHandle(handle)
    if not ok:
        return None

    def info(number):
        size = w.DWORD()
        advapi32.GetTokenInformation(tok, number, None, 0, byref(size))
        buffer = ctypes.create_string_buffer(max(size.value, 8))
        return buffer if advapi32.GetTokenInformation(tok, number, buffer, len(buffer), byref(size)) else None

    def count(number):
        found = info(number)
        return ctypes.cast(found, ctypes.POINTER(w.DWORD))[0] if found else 0

    level = info(25)
    sid = ctypes.cast(level, ctypes.POINTER(c_void_p))[0]
    rid = advapi32.GetSidSubAuthority(sid, advapi32.GetSidSubAuthorityCount(sid)[0] - 1)[0]
    result = {"integrity": hex(rid), "restricting": count(11), "privileges": count(3)}
    kernel32.CloseHandle(tok)
    return result


def kind(pid):
    for part in command_line(pid).split():
        if part.startswith("--type="):
            return part[7:]
    return "browser"
