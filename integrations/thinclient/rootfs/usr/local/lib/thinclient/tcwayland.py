"""The Web browser's own Wayland socket, with a security context (P219; owner, 10 December 2026).

The Web browser does not connect to sway's main socket. thinclient-web-ctl makes a second socket for it in the session
folder and hands it to sway with the wp-security-context-v1 protocol (wayland-protocols, staging). sway then treats
every program that connects through that socket as sandboxed and hides from it what could reach the Desk: screen
capture (screencopy, export-dmabuf), fake keyboard and pointer input (virtual-keyboard, virtual-pointer), reading the
clipboard in the background (data-control), the list of other windows (foreign-toplevel), layer-shell surfaces, the
session lock and shortcut inhibiting (sway 1.10.1, sway/server.c: is_privileged and filter_global).

This is a small Wayland client written against the wire protocol, with the standard library only (no new package in
the image): get the registry, bind wp_security_context_manager_v1, create_listener(listening socket, close fd),
set_sandbox_engine, set_app_id, set_instance_id, commit, and a round trip to see that sway accepted it. sway keeps
accepting connections on the socket after this client disconnects, until the close fd's other end is closed: the
caller keeps that end (an ordinary pipe) for as long as the session lives and closes it at the wipe.

Flatpak's common/flatpak-run-wayland.c does the same with libwayland. Written with AI assistance (Claude).
"""
import os
import socket
import struct

MANAGER = 'wp_security_context_manager_v1'
ENGINE = 'thinclient'               # the sandbox engine's name (free text; sway 1.10.1 does not read it)
APP_ID = 'thinclient-web'
TIMEOUT = 5.0
MAX_MESSAGE = 4096


class WaylandError(RuntimeError):
    """The compositor could not be reached, has no security context, or refused the request."""


def _string(text):
    data = text.encode('utf-8') + b'\0'
    return struct.pack('=I', len(data)) + data + b'\0' * (-len(data) % 4)


def message(obj, opcode, payload=b''):
    """One request: the object id, then the size (high 16 bits) and the opcode (low 16 bits), then the arguments."""
    return struct.pack('=II', obj, ((8 + len(payload)) << 16) | opcode) + payload


def parse_string(payload, offset):
    (size,) = struct.unpack_from('=I', payload, offset)
    start = offset + 4
    text = payload[start:start + size - 1].decode('utf-8', 'replace') if size else ''
    return text, start + size + (-size % 4)


class Connection:
    """A Wayland client connection that only knows the few messages this module needs."""

    def __init__(self, path, timeout=TIMEOUT):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(path)
        except OSError as exc:
            self.sock.close()
            raise WaylandError(f'the compositor does not answer on its socket ({exc.__class__.__name__})') from None
        self.buffer = b''
        self.next_id = 2

    def new_id(self):
        oid = self.next_id
        self.next_id += 1
        return oid

    def send(self, data, fds=()):
        if fds:
            socket.send_fds(self.sock, [data], list(fds))
        else:
            self.sock.sendall(data)

    def events(self):
        """Read the next event: (object id, opcode, payload)."""
        while True:
            if len(self.buffer) >= 8:
                obj, word = struct.unpack_from('=II', self.buffer)
                size = word >> 16
                if size < 8 or size > MAX_MESSAGE:
                    raise WaylandError('the compositor sent a message this client cannot read')
                if len(self.buffer) >= size:
                    payload, self.buffer = self.buffer[8:size], self.buffer[size:]
                    return obj, word & 0xffff, payload
            try:
                chunk = self.sock.recv(MAX_MESSAGE)
            except OSError as exc:
                raise WaylandError(f'the compositor connection failed ({exc.__class__.__name__})') from None
            if not chunk:
                raise WaylandError('the compositor closed the connection')
            self.buffer += chunk

    def roundtrip(self, on_event=None):
        """wl_display.sync, then read until its callback is done. A protocol error from the compositor raises."""
        callback = self.new_id()
        self.send(message(1, 0, struct.pack('=I', callback)))
        while True:
            obj, opcode, payload = self.events()
            if obj == 1 and opcode == 0:            # wl_display.error(object, code, message)
                _obj, code = struct.unpack_from('=II', payload)
                text, _ = parse_string(payload, 8)
                raise WaylandError(f'the compositor refused the request (error {code}: {text})')
            if obj == callback and opcode == 0:     # wl_callback.done
                return
            if on_event:
                on_event(obj, opcode, payload)

    def close(self):
        self.sock.close()


def create_listener(display_path, listen_path, gid=None, instance_id='1', connection=None):
    """Make a listening socket at listen_path (group gid, mode 0660), register it with the compositor as a sandboxed
    socket, and return the close fd's write end: keep it open for as long as new connections may come; close it to
    make the compositor stop accepting on the socket. Raises WaylandError."""
    conn = connection or Connection(display_path)
    listener = None
    read_end = write_end = None
    try:
        registry = conn.new_id()
        conn.send(message(1, 1, struct.pack('=I', registry)))   # wl_display.get_registry
        found = {}

        def on_global(obj, opcode, payload):
            if obj == registry and opcode == 0:                  # wl_registry.global(name, interface, version)
                (name,) = struct.unpack_from('=I', payload)
                interface, offset = parse_string(payload, 4)
                (version,) = struct.unpack_from('=I', payload, offset)
                if interface == MANAGER:
                    found['name'], found['version'] = name, version
        conn.roundtrip(on_global)
        if 'name' not in found:
            raise WaylandError('the compositor has no security context (wp_security_context_manager_v1)')
        manager = conn.new_id()
        conn.send(message(registry, 0, struct.pack('=I', found['name']) + _string(MANAGER) +
                          struct.pack('=II', 1, manager)))            # wl_registry.bind (untyped new_id)

        try:
            os.unlink(listen_path)
        except FileNotFoundError:
            pass
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(listen_path)
        if gid is not None and hasattr(os, 'chown'):
            os.chown(listen_path, -1, gid)
        os.chmod(listen_path, 0o660)
        listener.listen(16)
        read_end, write_end = os.pipe()

        context = conn.new_id()
        conn.send(message(manager, 1, struct.pack('=I', context)), fds=(listener.fileno(), read_end))
        conn.send(message(context, 1, _string(ENGINE)))           # set_sandbox_engine
        conn.send(message(context, 2, _string(APP_ID)))           # set_app_id
        conn.send(message(context, 3, _string(str(instance_id)))) # set_instance_id
        conn.send(message(context, 4))                            # commit
        conn.send(message(context, 0))                            # destroy (the listener stays)
        conn.send(message(manager, 0))                            # destroy
        conn.roundtrip()
        done, write_end = write_end, None
        return done
    except OSError as exc:
        raise WaylandError(f'the Web socket could not be made ({exc.__class__.__name__})') from None
    finally:
        if listener is not None:
            listener.close()            # the compositor has its own copy
        for fd in (read_end, write_end):
            if fd is not None:
                os.close(fd)
        conn.close()
