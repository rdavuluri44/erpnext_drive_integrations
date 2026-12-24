"""The sound and camera devices this PC has, and whether a driver took each one (owner, 22 December 2026: "go as
recommended" to "each PC reports which sound and camera devices it found and whether a driver took them"). For support
only: the support report and tc-diag's "media" section carry these lines; nothing is shown on the PC's screen.

Read from sysfs only, it changes nothing:
  - PCI devices of the multimedia class (0x04): audio (0x0401, 0x0403: a sound device), video (0x0400) and other
    multimedia (0x0480, where many laptops' built-in cameras sit, for example Intel's IPU), each with its driver or
    "(none)";
  - USB devices with an audio (class 01) or video (class 0e, a camera) interface, each with the drivers of those
    interfaces or "(none)";
  - what the kernel made of them: the ALSA sound cards (/sys/class/sound/card*) and the cameras
    (/sys/class/video4linux), each with its driver.
The first line sums it up, so a support person sees at once a device that no driver took. No serial number is read.
Written with AI assistance (Claude).
"""
import os

SYS = os.environ.get('THINCLIENT_SYS', '/sys')
PCI_KINDS = {'0401': 'sound', '0403': 'sound', '0400': 'camera', '0480': 'multimedia (often a built-in camera)'}
USB_KINDS = {'01': 'sound', '0e': 'camera'}
# The kernel's lines about sound and camera drivers (journalctl --grep): a missing firmware file shows here.
KERNEL_LINES = '(?i)snd|sof|hda|soundwire|uvcvideo|ipu[0-9]|intel-ipu|v4l2|camera|webcam'


def _read(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as handle:
            return handle.read(256).strip()
    except OSError:
        return ''


def _driver(path):
    link = os.path.join(path, 'driver')
    return os.path.basename(os.path.realpath(link)) if os.path.exists(link) else ''


def _list(path):
    try:
        return sorted(os.listdir(path))
    except OSError:
        return []


def devices(root=None):
    """One dict per device: bus, where, id (vendor:product), name, kind ('sound', 'camera' or 'multimedia ...'),
    drivers (a list; empty when no driver took it)."""
    root = root or SYS
    found = []
    pci = os.path.join(root, 'bus/pci/devices')
    for name in _list(pci):
        here = os.path.join(pci, name)
        kind = PCI_KINDS.get(_read(os.path.join(here, 'class')).lower().replace('0x', '')[:4])
        if kind:
            driver = _driver(here)
            found.append({'bus': 'pci', 'where': name, 'kind': kind, 'name': '',
                          'id': f"{_read(os.path.join(here, 'vendor'))[2:]}:{_read(os.path.join(here, 'device'))[2:]}",
                          'drivers': [driver] if driver else []})
    usb = os.path.join(root, 'bus/usb/devices')
    seen = {}
    for name in _list(usb):
        if ':' not in name:
            continue
        here = os.path.join(usb, name)
        kind = USB_KINDS.get(_read(os.path.join(here, 'bInterfaceClass')).lower())
        if not kind:
            continue
        port = name.split(':')[0]
        entry = seen.get((port, kind))
        if entry is None:
            device = os.path.join(usb, port)
            entry = {'bus': 'usb', 'where': port, 'kind': kind, 'name': _read(os.path.join(device, 'product')),
                     'id': f"{_read(os.path.join(device, 'idVendor'))}:{_read(os.path.join(device, 'idProduct'))}",
                     'drivers': []}
            seen[(port, kind)] = entry
            found.append(entry)
        driver = _driver(here)
        if driver and driver not in entry['drivers']:
            entry['drivers'].append(driver)
    return found


def made(root=None):
    """What the kernel made: [('sound card', 'card0', 'PCH', driver), ('camera', 'video0', 'Integrated Camera', driver)]."""
    root = root or SYS
    out = []
    sound = os.path.join(root, 'class/sound')
    for name in _list(sound):
        if name.startswith('card') and name[4:].isdigit():
            here = os.path.join(sound, name)
            out.append(('sound card', name, _read(os.path.join(here, 'id')), _driver(os.path.join(here, 'device'))))
    video = os.path.join(root, 'class/video4linux')
    for name in _list(video):
        here = os.path.join(video, name)
        out.append(('camera', name, _read(os.path.join(here, 'name')), _driver(os.path.join(here, 'device'))))
    return out


def summary(found, cards):
    def count(kinds):
        group = [d for d in found if d['kind'] in kinds]
        missing = len([d for d in group if not d['drivers']])
        return f"{len(group)} found" + (f", {missing} WITHOUT A DRIVER" if missing else (', all with a driver' if group else ''))
    sound_cards = len([c for c in cards if c[0] == 'sound card'])
    cameras = len([c for c in cards if c[0] == 'camera'])
    others = [d for d in found if d['kind'] not in ('sound', 'camera')]
    text = (f'sound devices: {count(("sound",))}; sound cards made: {sound_cards}. '
            f'camera devices: {count(("camera",))}; cameras made: {cameras}.')
    if others:
        text += f' other multimedia devices: {count(tuple(d["kind"] for d in others))}.'
    return text


def devices_text(root=None):
    """The lines for the support report and tc-diag."""
    found, cards = devices(root), made(root)
    lines = ['summary: ' + summary(found, cards)]
    for d in found:
        name = f' "{d["name"]}"' if d['name'] else ''
        lines.append(f"{d['bus']} {d['where']} {d['id']}{name}: {d['kind']}, driver "
                     f"{', '.join(d['drivers']) or '(none)'}")
    if not found:
        lines.append('no sound or camera device found on the PCI or USB bus')
    for kind, name, label, driver in cards:
        lines.append(f'{kind} {name}: {label or "(no name)"}, driver {driver or "(none)"}')
    return '\n'.join(lines)
