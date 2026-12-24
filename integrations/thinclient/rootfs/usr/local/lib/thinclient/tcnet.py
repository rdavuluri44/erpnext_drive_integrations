"""Does this PC have a network, and which Wi-Fi adapters does it have (P248; owner, 14 December 2026)?

Used by the Wi-Fi page (thinclient-wifi), the enrolment page (thinclient-enrol) and the support report, so all three
say the same thing about the same PC.

- default_route()               True when the PC has a way out (a default route), by cable or by Wi-Fi.
- wifi_devices()                the Wi-Fi network interfaces the kernel made (wlan0, ...).
- pci_wifi_without_driver()     True when a built-in (PCI) Wi-Fi card has no driver.
- usb_wifi_without_driver()     the USB Wi-Fi adapters that have no working driver, as [(USB ID, why)]:
    'driver-cd'  the adapter is still in its "driver CD" mode: it first shows itself as a small disk holding its
                 Windows driver, and must be switched to Wi-Fi (usb_modeswitch does that). A TP-Link dongle with a
                 Realtek 8821CU stayed at 0bda:1a2b on an old PC (owner, 14 December 2026), because the image had no
                 usb_modeswitch and the kernel ignores that disk on purpose (usb-storage's quirk for 0bda:1a2b,
                 "otherwise usb_modeswitch may fail to switch the device into Wi-Fi mode").
    'no-driver'  a Wi-Fi driver of this system is made for the adapter, but none took it (it failed to start).
- wifi_state()                  one word for the pages: 'online', 'wifi' (a card to choose a network with),
                                'wifi-no-driver' (an adapter without a working driver) or 'no-wifi'.
- adapters_text()               the lines for the support report.

Reads /sys and the kernel's module lists only: no command, no network, nothing secret. Written with AI assistance
(Claude).
"""
import fnmatch
import glob
import os
import platform

SYS = os.environ.get('THINCLIENT_SYS', '/sys')
ROUTES = os.environ.get('THINCLIENT_ROUTES', '/proc/net/route')
MODULES = os.environ.get('THINCLIENT_MODULES', '/lib/modules')

# USB IDs that Wi-Fi adapters show while in their "driver CD" mode: the Wi-Fi entries of Debian 13's
# usb-modeswitch-data (20191128-7, 40-usb_modeswitch.rules), which switches each of them.
DRIVER_CD = {
    '0bda:1a2b': 'Realtek (8811CU, 8821CU, 8822BU and others; TP-Link, D-Link and other brands)',
    '0e8d:2870': 'MediaTek',
    '057c:62ff': 'AVM Fritz!WLAN',
    '057c:84ff': 'AVM Fritz!WLAN',
    '0ace:2011': 'ZyDAS',
    '0ace:20ff': 'ZyDAS',
    '148f:2578': 'Ralink',
}
WIRELESS_PATH = '/net/wireless/'   # where the kernel keeps its Wi-Fi drivers (modules.dep)


def read(path):
    try:
        with open(path, encoding='ascii', errors='replace') as handle:
            return handle.read().strip()
    except OSError:
        return ''


def default_route():
    try:
        with open(ROUTES, encoding='ascii') as handle:
            return any(line.split()[1] == '00000000' for line in handle.read().splitlines()[1:] if line.split())
    except OSError:
        return False


def wifi_devices():
    found = glob.glob(os.path.join(SYS, 'class/net/*/wireless'))
    return sorted(os.path.basename(os.path.dirname(p)) for p in found)


def pci_wifi_without_driver():
    """A PCI network controller of class 0x0280 (wireless) that no driver took."""
    for device in glob.glob(os.path.join(SYS, 'bus/pci/devices/*')):
        if read(os.path.join(device, 'class')).startswith('0x0280') and not os.path.exists(os.path.join(device, 'driver')):
            return True
    return False


def usb_devices():
    """[(USB ID 'vvvv:pppp', [(modalias, has a driver)] for each interface)], from /sys/bus/usb/devices. An interface
    is a folder of its device with a bInterfaceClass file (sysfs names it '1-2:1.0'; the name is not read)."""
    out = []
    base = os.path.join(SYS, 'bus/usb/devices')
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        device = os.path.join(base, name)
        vendor, product = read(os.path.join(device, 'idVendor')), read(os.path.join(device, 'idProduct'))
        if not vendor or not product:
            continue   # an interface listed on its own, not a device
        interfaces = []
        for sub in sorted(os.listdir(device)):
            folder = os.path.join(device, sub)
            if os.path.isfile(os.path.join(folder, 'bInterfaceClass')):
                interfaces.append((read(os.path.join(folder, 'modalias')), os.path.exists(os.path.join(folder, 'driver'))))
        out.append((f'{vendor.lower()}:{product.lower()}', interfaces))
    return out


def wireless_aliases(release=None):
    """The USB patterns of this kernel's Wi-Fi drivers, from modules.dep (which drivers are Wi-Fi ones) and
    modules.alias (which devices each one is made for)."""
    folder = os.path.join(MODULES, release or platform.release())
    wireless = set()
    try:
        with open(os.path.join(folder, 'modules.dep'), encoding='utf-8', errors='replace') as handle:
            for line in handle:
                path = line.split(':', 1)[0]
                if WIRELESS_PATH in '/' + path:
                    wireless.add(os.path.basename(path).split('.ko', 1)[0].replace('-', '_'))
        with open(os.path.join(folder, 'modules.alias'), encoding='utf-8', errors='replace') as handle:
            return [parts[1] for parts in (line.split() for line in handle)
                    if len(parts) == 3 and parts[0] == 'alias' and parts[1].startswith('usb:')
                    and parts[2].replace('-', '_') in wireless]
    except OSError:
        return []


def usb_wifi_without_driver(devices=None, aliases=None):
    """[(USB ID, 'driver-cd' or 'no-driver')], each adapter once."""
    devices = usb_devices() if devices is None else devices
    found = []
    for usb_id, interfaces in devices:
        if usb_id in DRIVER_CD:
            found.append((usb_id, 'driver-cd'))
            continue
        loose = [alias for alias, bound in interfaces if alias and not bound]
        if not loose:
            continue
        if aliases is None:
            aliases = wireless_aliases()
        if any(fnmatch.fnmatchcase(alias, pattern) for alias in loose for pattern in aliases):
            found.append((usb_id, 'no-driver'))
    return found


def usb_text(found):
    """'0bda:1a2b (still in its driver CD mode)' for each adapter, joined."""
    return ', '.join(f'{usb_id} (still in its driver CD mode)' if why == 'driver-cd' else usb_id for usb_id, why in found)


def wifi_state():
    if default_route():
        return 'online'
    if wifi_devices():
        return 'wifi'
    if pci_wifi_without_driver() or usb_wifi_without_driver():
        return 'wifi-no-driver'
    return 'no-wifi'


def adapters_text():
    """The support report's lines: each Wi-Fi interface and its driver, and every adapter without a working driver."""
    out = []
    for name in wifi_devices():
        driver = os.path.basename(os.path.realpath(os.path.join(SYS, 'class/net', name, 'device/driver')))
        out.append(f'Wi-Fi interface: {name}, driver {driver or "(none)"}')
    if not out:
        out.append('Wi-Fi interface: none (the kernel made no Wi-Fi interface)')
    for usb_id, why in usb_wifi_without_driver():
        kind = DRIVER_CD.get(usb_id, '')
        out.append(f'USB Wi-Fi adapter without a working driver: {usb_id}'
                   + (f', still in its driver CD mode ({kind}): usb_modeswitch did not switch it'
                      if why == 'driver-cd' else ', a Wi-Fi driver is made for it but none took it (see the kernel lines)'))
    if pci_wifi_without_driver():
        out.append('built-in (PCI) Wi-Fi card without a driver: yes')
    out.append('network: ' + ('a way out (default route)' if default_route() else 'no way out (no default route)'))
    return '\n'.join(out)
