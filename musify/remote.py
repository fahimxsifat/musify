# SPDX-License-Identifier: MIT
"""A phone as a remote: a small web server for the page that is on it (musify/phone).

It only runs when the listener wants it to, for computers in the same network, and nobody gets anything
without the key that is in the address. What a phone may do is decided in ui/phones.js.
"""

import contextlib
import fcntl
import io
import ipaddress
import json
import pathlib
import secrets
import socket
import struct

import cairo
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Soup", "3.0")
from gi.repository import Gdk, GLib, Soup  # noqa: E402

from .page import phone_files  # noqa: E402
from .words import spoken, tr  # noqa: E402

PORT = 6874  # "MUSI" on the keys of a telephone
DOORS = 10  # so many ports are tried
MOST_PHONES = 12
LONGEST_WISH = 4096  # bytes
STILL_THERE = 20  # seconds between two questions to a phone, and until it must have answered
SMALL = 144  # pixels, the side of a cover in a list
KEY_LETTERS = "23456789abcdefghjkmnpqrstuvwxyz"  # none that look like another
DEVICES = pathlib.Path("/sys/class/net")
WAYS = pathlib.Path("/proc/net/route")
SIOCGIFADDR, SIOCGIFNETMASK = 0x8915, 0x891B

HEADERS = {
    "Content-Security-Policy": "; ".join([
        "default-src 'none'", "script-src 'self'", "style-src 'self'", "img-src 'self' https:", "connect-src 'self' ws:",
        "form-action 'none'", "base-uri 'none'", "frame-ancestors 'none'"]),
    "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
}
NOTHING_HERE = """<!doctype html><html lang="{language}" dir="{direction}"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Musify</title><h1>{title}</h1>
<p>{text}</p></html>"""


class RemoteError(Exception):
    """Something the listener should be told, in words that make sense to them."""


def nothing_here():
    """The page for a phone that has no key, or an old one."""
    said = spoken()
    return NOTHING_HERE.format(
        language=said["code"], direction=said["direction"], title=tr("There is nothing here"),
        text=tr("On your computer, open the menu of Musify, choose “Phone remote…”, and scan the code you see there.")).encode()


def make_small(picture, side=SMALL):
    """The middle of a picture, as a small one. In music files they can be huge, and a list has many of them."""
    texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(picture))
    loader = Gdk.TextureDownloader.new(texture)
    loader.set_format(Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED)  # as cairo wants it
    pixels, stride = loader.download_bytes()
    width, height = texture.get_width(), texture.get_height()
    large = cairo.ImageSurface.create_for_data(bytearray(pixels.get_data()), cairo.FORMAT_ARGB32, width, height, stride)
    small = cairo.ImageSurface(cairo.FORMAT_RGB24, side, side)
    context = cairo.Context(small)
    scale = side / min(width, height)
    context.scale(scale, scale)
    context.set_source_surface(large, (side / scale - width) / 2, (side / scale - height) / 2)
    context.get_source().set_filter(cairo.FILTER_GOOD)
    context.paint()
    drawn = io.BytesIO()
    small.write_to_png(drawn)
    return drawn.getvalue(), "image/png"


def new_key():
    letters = [secrets.choice(KEY_LETTERS) for _ in range(10)]
    return f"{''.join(letters[:5])}-{''.join(letters[5:])}"


# ---- the network

def _address_of(device):
    """The address of a network device, with its network, or None."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
        try:
            address, mask = (socket.inet_ntoa(fcntl.ioctl(asker, what, struct.pack("256s", device.encode()[:15]))[20:24])
                             for what in (SIOCGIFADDR, SIOCGIFNETMASK))
        except OSError:
            return None
    return ipaddress.ip_interface(f"{address}/{mask}")


def networks():
    """The networks this computer is in. The first is the one where phones most probably are: that of a real device,
    not of a VPN or a virtual machine, with the way to the internet."""
    ways = {}
    for line in WAYS.read_text().splitlines()[1:]:
        device, to, _gate, _flags, _used, _use, metric, *_ = line.split()
        if to == "00000000":
            ways[device] = min(int(metric), ways.get(device, int(metric)))
    found = []
    for device in DEVICES.iterdir():
        address = _address_of(device.name)
        if address and not address.ip.is_loopback:
            real, leads = (device / "device").exists(), device.name in ways
            found.append((not leads, not real, ways.get(device.name, 0), device.name, address))
    return [address for *_, address in sorted(found)]


def is_neighbour(host):
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return not address.is_global or any(address in network.network for network in networks())


# ----

class Remote:
    """`tell` hears {"phone": 1, "on": True} when a phone comes, the same with False when it goes, and {"phone": 1, "wish": {…}}.
    `cover(song)` gives the picture of a music file as (data, kind), and `run(work)` does something slow on another thread."""

    def __init__(self, cover, run, port=PORT):
        self.tell = lambda news: None
        self.port = self._first = port
        self._cover, self._run = cover, run
        self._files = phone_files()
        self._server = self._key = None
        self._lines = {}  # phone → connection
        self._phones = 0  # so many came

    @property
    def on(self):
        return self._server is not None

    @property
    def phones(self):
        return list(self._lines)

    def address(self):
        """What is typed into the phone, without the http:// before it. None if it is off, or if there is no network."""
        found = networks() if self._server else []
        return f"{found[0].ip}:{self.port}/{self._key}" if found else None

    # ---- on and off

    def open(self, key):
        if self._server and key == self._key:
            return
        self.close()
        server = Soup.Server()
        for port in range(self._first, self._first + DOORS):
            try:
                server.listen_all(port, Soup.ServerListenOptions.IPV4_ONLY)
                break
            except GLib.Error:
                continue
        else:
            raise RemoteError(tr("The remote can't be reached, because another program uses its place in the network"))
        self._server, self._key, self.port = server, key, port
        server.add_handler(None, self._give)
        server.add_websocket_handler(f"/{key}/live", None, None, self._came)

    def close(self):
        if not self._server:
            return
        for line in self._lines.values():
            line.close(Soup.WebsocketCloseCode.GOING_AWAY, None)
        self._server.disconnect()
        self._server = self._key = None
        for phone in self.phones:
            self._gone(phone)

    # ---- the page

    def _give(self, _server, message, path, _query):
        if not is_neighbour(message.get_remote_host()):
            message.set_status(Soup.Status.FORBIDDEN, None)
            return
        if message.get_method() not in ("GET", "HEAD"):
            message.set_status(Soup.Status.METHOD_NOT_ALLOWED, None)
            return
        _start, key, *rest = path.split("/")
        name = "/".join(rest)
        if not secrets.compare_digest(key.encode(), self._key.encode()):
            self._answer(message, 404, "text/html; charset=utf-8", nothing_here())
        elif not rest:
            message.get_response_headers().replace("Location", f"/{key}/")
            message.set_status(Soup.Status.MOVED_PERMANENTLY, None)
        elif name in self._files:
            self._answer(message, 200, *self._files[name])
        elif name.startswith("art/"):
            self._give_cover(message, name.removeprefix("art/"))
        else:
            self._answer(message, 404, "text/html; charset=utf-8", nothing_here())

    @staticmethod
    def _answer(message, status, kind, content, headers=HEADERS):
        for name, value in headers.items():
            message.get_response_headers().replace(name, value)
        message.set_response(kind, Soup.MemoryUse.COPY, content)
        message.set_status(status, None)

    def _give_cover(self, message, song):
        def find():
            found = self._cover(song.removeprefix("small/"))
            if found and song.startswith("small/"):
                with contextlib.suppress(GLib.Error, cairo.Error):  # GTK can't read every kind; then it comes as it is
                    found = make_small(found[0])
            GLib.idle_add(give, found, priority=GLib.PRIORITY_DEFAULT)

        def give(found):
            if found:
                content, kind = found
                self._answer(message, 200, kind, content, {**HEADERS, "Cache-Control": "max-age=86400"})
            else:
                self._answer(message, 404, "text/plain", b"")
            message.unpause()
            return GLib.SOURCE_REMOVE
        message.pause()
        self._run(find)

    # ---- phones

    def _came(self, _server, message, _path, line):
        if len(self._lines) >= MOST_PHONES or not is_neighbour(message.get_remote_host()):
            line.close(Soup.WebsocketCloseCode.POLICY_VIOLATION, None)
            return
        self._phones += 1
        phone = self._phones
        line.props.max_incoming_payload_size = LONGEST_WISH
        line.props.keepalive_interval = line.props.keepalive_pong_timeout = STILL_THERE
        line.connect("message", lambda _line, kind, content: self._hear(phone, kind, content))
        line.connect("closed", lambda _line: self._gone(phone))
        self._lines[phone] = line
        self.tell({"phone": phone, "on": True})

    def _hear(self, phone, kind, content):
        try:
            wish = json.loads(content.get_data()) if kind == Soup.WebsocketDataType.TEXT else None
        except ValueError:
            return
        if isinstance(wish, dict) and phone in self._lines:
            self.tell({"phone": phone, "wish": wish})

    def _gone(self, phone):
        if self._lines.pop(phone, None):
            self.tell({"phone": phone, "on": False})

    def say(self, text, phone=None):
        """To one phone, or to all."""
        for number, line in list(self._lines.items()):
            if phone in (None, number) and line.get_state() == Soup.WebsocketState.OPEN:
                line.send_text(text)
