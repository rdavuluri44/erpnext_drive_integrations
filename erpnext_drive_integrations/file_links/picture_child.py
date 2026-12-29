"""Makes one small picture of one file, in a process of its own (P182). Run by `pictures.py` as `python -I picture_child.py <side> <pixels>
<memory MB> <seconds>`: the file comes in by stdin, a JPEG goes out by stdout. It knows no site, no name and no secret.

The decoders are loaded first. Then the process gives up everything but thinking and writing its answer: limits on memory and time, and a
seccomp filter that refuses each system call that is not on a short list. So a file that takes over a decoder can open no file, no socket and no
other program. Where the filter cannot be set, no picture is made.

Exit: 0 a picture, 3 this file has none, anything else: something broke."""
import ctypes
import io
import os
import platform
import struct
import sys

NONE = 3
# read write close fstat lseek mmap mprotect munmap brk rt_sigaction rt_sigprocmask rt_sigreturn mremap madvise getpid gettid tgkill futex
# sched_yield clock_gettime exit exit_group getrandom restart_syscall
CALLS = {'x86_64': (0xC000003E, (0, 1, 3, 5, 8, 9, 10, 11, 12, 13, 14, 15, 25, 28, 39, 186, 234, 202, 24, 228, 60, 231, 318, 219)),
         'aarch64': (0xC00000B7, (63, 64, 57, 80, 62, 222, 226, 215, 214, 134, 135, 139, 216, 233, 172, 178, 131, 98, 124, 113, 93, 94, 278, 128))}
_LOAD, _EQUAL, _GIVE = 0x20, 0x15, 0x06
_KILL, _REFUSE, _ALLOW = 0x80000000, 0x00050001, 0x7FFF0000        # the whole process; "not permitted"; yes


def program(machine):
    """The filter for this kind of processor, or None."""
    if machine not in CALLS:
        return None
    arch, calls = CALLS[machine]
    steps = [(_LOAD, 0, 0, 4), (_EQUAL, 1, 0, arch), (_GIVE, 0, 0, _KILL), (_LOAD, 0, 0, 0)]
    steps += [(_EQUAL, len(calls) - at, 0, call) for at, call in enumerate(calls)]
    return b''.join(struct.pack('HBBI', *step) for step in [*steps, (_GIVE, 0, 0, _REFUSE), (_GIVE, 0, 0, _ALLOW)])


def shut(memory_mb, seconds):
    import resource
    code = program(platform.machine())
    if code is None:
        raise OSError('no filter for this processor')
    for what, most in ((resource.RLIMIT_AS, memory_mb * 1024 * 1024), (resource.RLIMIT_CPU, seconds), (resource.RLIMIT_CORE, 0),
                       (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_NPROC, 0)):
        resource.setrlimit(what, (most, most))

    class Filter(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ushort), ('steps', ctypes.c_char_p)]
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = [ctypes.c_int] + [ctypes.c_ulong] * 4
    found = Filter(len(code) // 8, code)
    if prctl(38, 1, 0, 0, 0) or prctl(22, 2, ctypes.addressof(found), 0, 0):       # no new rights; then the filter
        raise OSError(ctypes.get_errno(), 'the filter was refused')


def picture(data, side, pixels):
    """A PIL picture no larger than side by side, or None."""
    if data[:1024].lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'%PDF-'):
        import pypdfium2
        paper = pypdfium2.PdfDocument(data)
        if not len(paper):
            return None
        sheet = paper[0]
        return sheet.render(scale=min(4, side / max(1, *sheet.get_size()))).to_pil().convert('RGB')
    from PIL import Image, ImageOps
    found = Image.open(io.BytesIO(data), formats=('JPEG', 'PNG', 'WEBP', 'GIF', 'BMP', 'TIFF'))
    if found.width * found.height > pixels:
        return None
    found.draft('RGB', (side * 2, side * 2))
    found = ImageOps.exif_transpose(found)
    found.thumbnail((side, side))
    if found.mode in ('RGBA', 'LA', 'PA', 'P'):
        found = found.convert('RGBA')
        white = Image.new('RGBA', found.size, 'white')
        white.alpha_composite(found)
        found = white
    return found.convert('RGB')


def jpeg(found, side):
    found.thumbnail((side, side))
    out = io.BytesIO()
    found.save(out, 'JPEG', quality=80)
    return out.getvalue()


def warm():
    """Loads every decoder while files may still be opened."""
    import pypdfium2
    from PIL import Image, features
    Image.init()
    features.get_supported()
    small = Image.new('RGB', (8, 8), 'white')
    for name in ('JPEG', 'PNG', 'WEBP', 'GIF', 'BMP', 'TIFF'):
        out = io.BytesIO()
        small.save(out, name)
        picture(out.getvalue(), 4, 100)
    paper = pypdfium2.PdfDocument.new()
    paper.new_page(20, 20)
    paper[0].render(scale=1).to_pil()


def main():
    side, pixels, memory, seconds = (int(one) for one in sys.argv[1:5])
    os.nice(10)
    warm()
    data = sys.stdin.buffer.read()
    shut(memory, seconds)
    try:
        found = picture(data, side, pixels)
        out = jpeg(found, side) if found else b''
    except Exception:  # noqa: BLE001 - a damaged or strange file; its words may hold what is in it
        out = b''
    at = 0
    while at < len(out):
        at += os.write(1, out[at:])
    os._exit(0 if out else NONE)


if __name__ == '__main__':
    main()
