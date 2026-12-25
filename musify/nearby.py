# SPDX-License-Identifier: MIT
"""The TVs in the home network: which are there, and how YouTube opens on them.

There are two ways. Most makers have DIAL: a question that everybody hears, and then a few pages that the TV itself has.
Others have Google Cast, which is found like a printer and talks in small messages. In the end both say which screen of
YouTube's they are, and lounge.py takes over. Nothing here goes beyond the home network, and only when somebody wants
to choose a TV."""

import contextlib
import http.client
import json
import selectors
import socket
import ssl
import struct
import threading
import time
import uuid
from urllib.parse import urlsplit
from xml.etree import ElementTree

from . import web
from .lounge import TvError
from .words import tr

DIAL, CAST = ("239.255.255.250", 1900), ("224.0.0.251", 5353)  # where everybody listens
DIAL_QUESTION = b"\r\n".join([
    b"M-SEARCH * HTTP/1.1", b"HOST: 239.255.255.250:1900", b'MAN: "ssdp:discover"', b"MX: 1", b"ST: urn:dial-multiscreen-org:service:dial:1", b"", b"",
])
CAST_SERVICE = (b"_googlecast", b"_tcp", b"local")
POINTER, TEXT, PLACE = 12, 16, 33  # kinds of records
CAST_QUESTION = (struct.pack("!6H", 0, 0, 1, 0, 0, 0) + b"".join(bytes([len(part)]) + part for part in CAST_SERVICE) + b"\0"
                 + struct.pack("!HH", POINTER, 0x8001))  # the answer is only for the one who asks
ASKS_AT = (0, 0.5, 1.3)  # seconds. Such questions get lost now and then
LOOKS_FOR = 3
ANSWERS_WITHIN = 3
OPENS_WITHIN = 25
ASKS_AGAIN = 2
PAUSES = (2, 2, 1, 1, 1, 2, 2, 5, 5, 10)  # until YouTube is open there, which may take a while
LONGEST = 1 << 18  # bytes of a page
LONGEST_MESSAGE = 1 << 16

NOT_SENSIBLE = (OSError, ValueError, LookupError, TypeError, AttributeError, struct.error, http.client.HTTPException, ElementTree.ParseError)


class Nearby:
    """`tell` hears who was found so far, whenever there is somebody new."""

    def __init__(self, lounge, dial=DIAL, cast=CAST):
        self.tell = lambda found: None
        self._lounge, self._questions = lounge, ((DIAL_QUESTION, dial), (CAST_QUESTION, cast))
        self._lock = threading.Lock()
        self._found = {}  # device → the way to it

    # All of this takes a while, so it belongs on a worker thread.

    def look(self, wanted=()):
        """Who is there: [{"devices": one for each way to it, "name", "id": of the screen, if it has said so}].
        With `wanted` devices, it is over as soon as all of them are there."""
        begun, here, seen, visits = time.monotonic(), {}, set(), []

        def enough():
            return bool(wanted) and here.keys() >= set(wanted)

        def welcome(way):
            with self._lock:
                new = way.device not in here
                here[way.device] = self._found[way.device] = way
                found = _listed(self._found)
            if new:
                self.tell(found)

        def visit(place):
            with contextlib.suppress(*NOT_SENSIBLE):
                if way := Dial.at(place):
                    welcome(way)
        for data, host in self._answers(begun, enough):
            with contextlib.suppress(*NOT_SENSIBLE):
                if not data.startswith(b"HTTP/"):
                    for way in cast_devices(data, host):
                        welcome(way)
                elif (place := described_at(data, host)) and place not in seen:
                    seen.add(place)
                    visits.append(threading.Thread(target=visit, args=(place,), daemon=True))
                    visits[-1].start()
        for thread in visits:
            if not enough():
                thread.join(max(0, begun + LOOKS_FOR + 2 * ANSWERS_WITHIN - time.monotonic()))
        with self._lock:
            if not wanted:
                self._found = here
            return _listed(here)

    def open(self, devices):
        """Opens YouTube on the TV with these ways to it. Gives the screen like `Lounge.link`."""
        if len(self._ways(devices)) < len(devices):
            self.look(devices)
        ways = self._ways(devices)
        if not ways:
            raise TvError(tr("Can't find that TV in your network. Is it switched on?"))
        name = ways[0].name
        for way in ways:
            with contextlib.suppress(*NOT_SENSIBLE):
                if screen := way.open(self._lounge):
                    return {"id": screen, "name": name}
        raise TvError(tr("“{name}” doesn't open YouTube. Open it there yourself, and try again.", name=name))

    def _ways(self, devices):
        with self._lock:
            return [self._found[device] for device in devices if device in self._found]

    def _answers(self, begun, enough):
        """Asks in every network that this computer is in, and gives (what somebody says, their address)."""
        with contextlib.ExitStack() as afterwards, selectors.DefaultSelector() as ears:
            mouths = []
            for number, _name in socket.if_nameindex():
                mouth = afterwards.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                mouth.setblocking(False)
                with contextlib.suppress(OSError):
                    mouth.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, struct.pack("4s4si", b"", b"", number))
                    mouths.append(mouth)
                    ears.register(mouth, selectors.EVENT_READ)
            asks = [begun + when for when in ASKS_AT]
            while (now := time.monotonic()) < begun + LOOKS_FOR and not enough():
                if asks and now >= asks[0]:
                    asks.pop(0)
                    for mouth in mouths:
                        for question, everybody in self._questions:
                            with contextlib.suppress(OSError):
                                mouth.sendto(question, everybody)
                for ear, _ in ears.select(max(0, min([now + 0.2, begun + LOOKS_FOR, *asks[:1]]) - now)):
                    with contextlib.suppress(OSError):
                        data, (host, _port) = ear.fileobj.recvfrom(LONGEST_MESSAGE)
                        yield data, host


def _listed(ways):
    """Ways to the same address lead to the same TV."""
    tvs = {}
    for way in sorted(ways.values(), key=lambda way: isinstance(way, Cast)):
        tvs.setdefault(way.host, []).append(way)
    found = [{"devices": [way.device for way in same], "name": same[0].name, "id": next((way.screen for way in same if way.screen), None)} for same in tvs.values()]
    return sorted(found, key=lambda tv: tv["name"].casefold())


# ---- DIAL

def described_at(answer, host):
    """Where the page about a device is. None unless the device has it itself: nobody shall send us to somebody else."""
    lines = (line.partition(":") for line in answer.decode("utf-8", "replace").splitlines()[1:])
    place = urlsplit({name.strip().lower(): value.strip() for name, _, value in lines}["location"])
    return place if place.scheme == "http" and place.hostname == host and place.port != 0 else None


def page(place, body=None):
    """(status, {headers}, content). No proxy, and wherever that would lead on to, it isn't followed."""
    with contextlib.closing(http.client.HTTPConnection(place.hostname, place.port or 80, timeout=ANSWERS_WITHIN)) as line:
        headers = {"User-Agent": web.AGENT} | ({} if body is None else {"Content-Type": 'text/plain; charset="utf-8"'})
        line.request("GET" if body is None else "POST", place._replace(scheme="", netloc="", fragment="").geturl() or "/", body, headers)
        answer = line.getresponse()
        content = answer.read(LONGEST + 1)
        if len(content) > LONGEST:
            raise ValueError("that is no description")
        return answer.status, answer.headers, content


def texts(content):
    """{name: text} of the elements. Of those with the same name, the first counts."""
    found = {}
    for element in ElementTree.fromstring(content).iter():
        found.setdefault(element.tag.rpartition("}")[2], (element.text or "").strip())
    return found


class Dial:
    def __init__(self, device, name, app, screen):
        self.device, self.name, self.host, self.screen = device, name, app.hostname, screen
        self._app = app

    @classmethod
    def at(cls, place):
        """None if it doesn't know YouTube."""
        _, headers, about = page(place)
        about = texts(about)
        app = urlsplit(headers["Application-URL"].rstrip("/") + "/YouTube")
        if app.scheme != "http" or app.hostname != place.hostname:
            return None
        status, _, youtube = page(app)
        if status != http.client.OK:
            return None
        youtube = texts(youtube)
        if youtube["state"].startswith("installable"):
            return None
        return cls(f"dial:{about['UDN'].removeprefix('uuid:')}", about.get("friendlyName") or tr("TV"), app, youtube.get("screenId") or None)

    def open(self, lounge):
        """YouTube gets a code that nobody else knows, and shows up in the lounge with it."""
        code = str(uuid.uuid4())
        status, *_ = page(self._app, f"pairingCode={code}&theme=cl")
        if status not in (http.client.OK, http.client.CREATED):
            return None
        for pause in (0, *PAUSES):
            time.sleep(pause)
            if found := lounge.who_shows(code):
                return found["id"]
            if self.screen and lounge.ready([{"id": self.screen}]):
                return self.screen
        return None


# ---- Google Cast

def cast_devices(data, host):
    """Those that have a picture, among the ones that this packet is about."""
    about, ports = {}, {}
    for name, kind, content in records(data):
        if name[1:] == CAST_SERVICE and kind == TEXT:
            about[name] = dict(line.partition("=")[::2] for line in (part.decode("utf-8", "replace") for part in parts(content)))
        elif kind == PLACE:
            ports[name] = struct.unpack_from("!3H", content)[2]
    return [Cast(f"cast:{said['id']}", said.get("fn") or tr("TV"), host, ports.get(name, 8009))
            for name, said in about.items() if said.get("id") and int(said.get("ca") or 1) & 1]


def records(data):
    """(name, kind, content) of the answers in a DNS packet."""
    _number, _flags, questions, *answers = struct.unpack_from("!6H", data)
    at = 12
    for _ in range(questions):
        at = name_at(data, at)[1] + 4
    for _ in range(sum(answers)):
        name, at = name_at(data, at)
        kind, _, _, size = struct.unpack_from("!HHIH", data, at)
        at += 10 + size
        yield name, kind, data[at - size:at]


def name_at(data, at):
    """A name there, and where it ends. It may go on at another place, to save room."""
    name, end = [], None
    while size := data[at]:
        if size < 64:
            name.append(data[at + 1:at + 1 + size])
            at += 1 + size
        else:
            end = end or at + 2
            before, at = at, (size & 63) << 8 | data[at + 1]
            if at >= before:
                raise ValueError("that goes round in circles")
    return tuple(name), end or at + 1


def parts(content):
    at = 0
    while at < len(content):
        yield content[at + 1:at + 1 + content[at]]
        at += 1 + content[at]


class Cast:
    YOUTUBE = "233637DE"
    DEVICE = "receiver-0"
    LINE, BEAT, RECEIVER = (f"urn:x-cast:com.google.cast.{name}" for name in ("tp.connection", "tp.heartbeat", "receiver"))
    SCREEN = "urn:x-cast:com.google.youtube.mdx"
    WHICH_SCREEN = {"type": "getMdxSessionStatus", "requestId": 3}

    def __init__(self, device, name, host, port):
        self.device, self.name, self.host, self.screen = device, name, host, None
        self._port = port

    def open(self, _lounge):
        """Asks YouTube there which screen it is, and opens it first if necessary."""
        end, where, launched = time.monotonic() + OPENS_WITHIN, None, False
        with contextlib.closing(Line(self.host, self._port)) as line:
            line.say(self.DEVICE, self.LINE, {"type": "CONNECT", "origin": {}})
            line.say(self.DEVICE, self.RECEIVER, {"type": "GET_STATUS", "requestId": 1})
            while (now := time.monotonic()) < end:
                said = line.hear(min(end, now + ASKS_AGAIN))
                kind = said and said.get("type")
                if kind == "PING":
                    line.say(self.DEVICE, self.BEAT, {"type": "PONG"})
                elif kind == "RECEIVER_STATUS" and not where:
                    app = next((app for app in said["status"].get("applications", []) if app["appId"] == self.YOUTUBE), None)
                    if app:
                        where = app["transportId"]
                        line.say(where, self.LINE, {"type": "CONNECT", "origin": {}})
                        line.say(where, self.SCREEN, self.WHICH_SCREEN)
                    elif not launched:
                        launched = True
                        line.say(self.DEVICE, self.RECEIVER, {"type": "LAUNCH", "appId": self.YOUTUBE, "requestId": 2})
                elif kind == "LAUNCH_ERROR":
                    return None
                elif kind == "mdxSessionStatus" and said["data"].get("screenId"):
                    return str(said["data"]["screenId"])
                elif not said and where:
                    line.say(where, self.SCREEN, self.WHICH_SCREEN)
        return None


class Line:
    """The way to talk to a Cast device: messages in Google's "protocol buffers", with JSON inside.

    Such a device has made its certificate itself, so it can't be checked who it is. That is why it is told nothing but to
    open YouTube."""

    def __init__(self, host, port):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        there = socket.create_connection((host, port), ANSWERS_WITHIN)
        try:
            self._line = context.wrap_socket(there)
        except BaseException:
            there.close()
            raise
        self._data = b""

    def close(self):
        self._line.close()

    def say(self, whom, about, message):
        fields = ((2, "sender-0"), (3, whom), (4, about), (6, json.dumps(message)))
        body = b"\x08\x00" + b"".join(_field(number, text) for number, text in fields[:3]) + b"\x28\x00" + _field(*fields[3])
        self._line.settimeout(ANSWERS_WITHIN)
        self._line.sendall(struct.pack("!I", len(body)) + body)

    def hear(self, until):
        """The next message, or None if there is none by then."""
        while (size := struct.unpack_from("!I", self._data)[0] if len(self._data) >= 4 else None) is None or len(self._data) < 4 + size:
            if size and size > LONGEST_MESSAGE:
                raise ValueError("nobody says that much")
            self._line.settimeout(max(0.01, until - time.monotonic()))
            try:
                more = self._line.recv(LONGEST_MESSAGE)
            except TimeoutError:
                return None
            if not more:
                raise ConnectionError("it has hung up")
            self._data += more
        message, self._data = self._data[4:4 + size], self._data[4 + size:]
        return json.loads(_fields(message).get(6, b"{}"))


def _field(number, text):
    data, size = text.encode(), b""
    left = len(data)
    while left > 127:
        size, left = size + bytes([left & 127 | 128]), left >> 7
    return bytes([number << 3 | 2]) + size + bytes([left]) + data


def _fields(message):
    """{number: value}, for the two kinds of fields that such a message has."""
    found, at = {}, 0

    def size_at(at):
        size = shift = 0
        while True:
            size |= (message[at] & 127) << shift
            shift, at = shift + 7, at + 1
            if message[at - 1] < 128:
                return size, at
    while at < len(message):
        what = message[at]
        value, at = size_at(at + 1)
        if what & 7 == 2:
            value, at = message[at:at + value], at + value
        elif what & 7:
            raise ValueError("that isn't one of the kinds")
        found[what >> 3] = value
    return found
