"""The small web server for phones that are used as a remote."""

import io
import json
import socket
import time

import cairo
import pytest
from gi.repository import GLib, Soup

from musify import remote as remotes
from musify.remote import Remote, RemoteError

KEY, OTHER_KEY = "k7pm2-qxd9a", "zzzzz-22222"


def picture(width, height):
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    context = cairo.Context(surface)
    context.set_source_rgb(0.8, 0.2, 0.1)
    context.paint()
    drawn = io.BytesIO()
    surface.write_to_png(drawn)
    return drawn.getvalue()


COVERS = {"ab12": (picture(900, 600), "image/png"), "cd34": (b"not a picture", "image/webp")}


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "that never happened"
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)


def pump(seconds):
    end = time.monotonic() + seconds
    until(lambda: time.monotonic() >= end, seconds + 1)


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def remote():
    remote = Remote(COVERS.get, lambda work: work(), free_port())
    remote.heard = []
    remote.tell = remote.heard.append
    remote.open(KEY)
    remote.here = f"127.0.0.1:{remote.port}"
    yield remote
    remote.close()


def fetch(address, method="GET"):
    """Gives (status, headers, body), without following anything."""
    session, got = Soup.Session(), []
    message = Soup.Message.new(method, address)
    message.add_flags(Soup.MessageFlags.NO_REDIRECT)

    def fetched(_session, result):
        headers = {}
        message.get_response_headers().foreach(lambda name, value: headers.update({name.lower(): value}))
        got.append((int(message.get_status()), headers, bytes(session.send_and_read_finish(result).get_data() or b"")))
    session.send_and_read_async(message, GLib.PRIORITY_DEFAULT, None, fetched)
    until(lambda: got)
    return got[0]


class Phone:
    """What the page on a phone does, as far as the connection goes."""

    def __init__(self, address):
        self.heard, self.on, self.refused = [], False, False
        self._session = Soup.Session()
        self._session.websocket_connect_async(Soup.Message.new("GET", address), None, None, GLib.PRIORITY_DEFAULT, None, self._opened)
        until(lambda: self.on or self.refused)

    def _opened(self, session, result):
        try:
            self.line = session.websocket_connect_finish(result)
        except GLib.Error:
            self.refused = True
            return
        self.on = True
        self.line.connect("message", lambda _line, _kind, text: self.heard.append(text.get_data().decode()))
        self.line.connect("closed", lambda _line: setattr(self, "on", False))

    def say(self, wish):
        self.line.send_text(wish if isinstance(wish, str) else json.dumps(wish))


def phone(remote, key=KEY):
    return Phone(f"ws://{remote.here}/{key}/live")


# ---- what it gives out

def test_the_page_is_there_for_whoever_has_the_key(remote):
    status, headers, page = fetch(f"http://{remote.here}/{KEY}/")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert b"<title>Musify</title>" in page
    assert headers["referrer-policy"] == "no-referrer", "the servers with the pictures must not learn the key"
    assert headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff"
    for part in ("default-src 'none'", "script-src 'self'", "style-src 'self'", "img-src 'self' https:", "base-uri 'none'", "frame-ancestors 'none'"):
        assert part in headers["content-security-policy"]


@pytest.mark.parametrize("name, kind, start", [
    ("phone.js", "text/javascript", b"(() => {"), ("phone.css", "text/css", b":root[data-theme="), ("icon.png", "image/png", b"\x89PNG")])
def test_everything_the_page_needs_is_there(remote, name, kind, start):
    assert name.encode() in fetch(f"http://{remote.here}/{KEY}/")[2], "the page asks for it"
    status, headers, content = fetch(f"http://{remote.here}/{KEY}/{name}")
    assert status == 200
    assert headers["content-type"].startswith(kind)
    assert content.startswith(start)


def test_an_address_typed_without_the_last_stroke_leads_there(remote):
    status, headers, _body = fetch(f"http://{remote.here}/{KEY}")
    assert (status, headers["location"]) == (301, f"/{KEY}/")


@pytest.mark.parametrize("path", ["", "favicon.ico", f"{OTHER_KEY}/", f"{OTHER_KEY}/phone.js", f"{KEY}/nothing", f"{KEY}/../{KEY}/x"])
def test_without_the_key_there_is_nothing_to_see(remote, path):
    status, _headers, body = fetch(f"http://{remote.here}/{path}")
    assert status == 404
    assert b"scan the code" in body, "it says how to get there"
    assert KEY.encode() not in body


def test_only_reading_is_possible(remote):
    assert fetch(f"http://{remote.here}/{KEY}/", "POST")[0] == 405
    assert fetch(f"http://{remote.here}/{KEY}/", "HEAD")[0] == 200


def test_covers_of_music_files_come_from_here(remote):
    status, headers, content = fetch(f"http://{remote.here}/{KEY}/art/ab12")
    assert (status, headers["content-type"], content) == (200, "image/png", COVERS["ab12"][0])
    assert headers["cache-control"] == "max-age=86400"
    assert fetch(f"http://{remote.here}/{KEY}/art/ef56")[0] == 404
    assert fetch(f"http://{remote.here}/{KEY}/art/small/ef56")[0] == 404


def test_in_lists_they_are_small(remote):
    status, headers, content = fetch(f"http://{remote.here}/{KEY}/art/small/ab12")
    assert (status, headers["content-type"]) == (200, "image/png")
    small = cairo.ImageSurface.create_from_png(io.BytesIO(content))
    assert (small.get_width(), small.get_height()) == (144, 144)
    assert len(content) < 3000
    red = bytes(small.get_data()[72 * small.get_stride() + 72 * 4:][:3])
    assert red[2] > 180 and red[1] < 70, "it is still the same picture"


def test_a_cover_that_cannot_be_made_small_comes_as_it_is(remote):
    status, headers, content = fetch(f"http://{remote.here}/{KEY}/art/small/cd34")
    assert (status, headers["content-type"], content) == (200, "image/webp", b"not a picture")


# ---- phones

def test_a_phone_comes_wishes_for_something_and_goes(remote):
    one = phone(remote)
    until(lambda: remote.heard)
    assert remote.phones == [1]
    one.say({"do": "seek", "value": 61.5})
    until(lambda: len(remote.heard) == 2)
    one.line.close(1000, None)
    until(lambda: len(remote.heard) == 3)
    assert remote.heard == [{"phone": 1, "on": True}, {"phone": 1, "wish": {"do": "seek", "value": 61.5}}, {"phone": 1, "on": False}]
    assert remote.phones == []


def test_a_message_goes_to_all_phones_or_to_one(remote):
    one, two = phone(remote), phone(remote)
    until(lambda: remote.phones == [1, 2])
    remote.say("Grüße 🎵")
    remote.say("only you", 2)
    remote.say("nobody", 3)
    until(lambda: two.heard == ["Grüße 🎵", "only you"])
    assert one.heard == ["Grüße 🎵"]


@pytest.mark.parametrize("nonsense", ["", "hello", "[1]", "7", "null", "{", '{"do": NaN}x'])
def test_nonsense_is_not_passed_on(remote, nonsense):
    one = phone(remote)
    one.say(nonsense)
    one.say({"do": "next"})
    until(lambda: len(remote.heard) == 2)
    assert remote.heard[1]["wish"] == {"do": "next"}


def test_whoever_says_too_much_is_cut_off(remote):
    one = phone(remote)
    one.say({"do": "find", "value": "x" * 5000})
    until(lambda: not one.on)
    until(lambda: remote.phones == [])
    assert all("wish" not in news for news in remote.heard)


def test_without_the_key_there_is_no_connection(remote):
    assert phone(remote, OTHER_KEY).refused
    assert Phone(f"ws://{remote.here}/live").refused
    pump(0.05)
    assert remote.heard == []


def test_there_is_a_limit_to_the_phones(remote, monkeypatch):
    monkeypatch.setattr(remotes, "MOST_PHONES", 2)
    one, two, three = phone(remote), phone(remote), phone(remote)
    until(lambda: not three.on)
    assert (one.on, two.on, remote.phones) == (True, True, [1, 2])
    assert len(remote.heard) == 2


# ---- on and off

def test_when_it_is_switched_off_everybody_is_gone(remote):
    one = phone(remote)
    assert remote.on
    remote.close()
    until(lambda: not one.on)
    assert (remote.on, remote.phones) == (False, [])
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", remote.port), 1)
    remote.say("nobody hears that")
    remote.close()


def test_a_new_key_ends_the_old_one(remote):
    one = phone(remote)
    remote.open(OTHER_KEY)
    until(lambda: not one.on)
    assert fetch(f"http://{remote.here}/{KEY}/")[0] == 404
    assert phone(remote, OTHER_KEY).on


def test_the_same_key_again_changes_nothing(remote):
    one = phone(remote)
    remote.open(KEY)
    pump(0.1)
    assert one.on


def test_if_the_usual_door_is_taken_it_takes_the_next(remote):
    other = Remote(lambda song: None, lambda work: work(), remote.port)
    other.open(OTHER_KEY)
    assert remote.port < other.port < remote.port + remotes.DOORS, "that one may be taken as well"
    assert fetch(f"http://127.0.0.1:{other.port}/{OTHER_KEY}/")[0] == 200
    other.close()


def test_if_every_door_is_taken_it_says_so(remote, monkeypatch):
    monkeypatch.setattr(remotes, "DOORS", 1)
    other = Remote(lambda song: None, lambda work: work(), remote.port)
    with pytest.raises(RemoteError, match="another program"):
        other.open(OTHER_KEY)
    assert other.address() is None


# ---- who may come in

@pytest.mark.parametrize("host, welcome", [
    ("127.0.0.1", True), ("192.168.1.77", True), ("10.3.2.1", True), ("169.254.7.7", True),
    ("141.20.5.9", True), ("141.20.6.9", False), ("8.8.8.8", False), ("nonsense", False)])
def test_only_neighbours_may_come_in(monkeypatch, host, welcome):
    monkeypatch.setattr(remotes, "networks", lambda: [remotes.ipaddress.ip_interface("141.20.5.4/24")])
    assert remotes.is_neighbour(host) is welcome


def test_strangers_see_nothing_at_all(remote, monkeypatch):
    monkeypatch.setattr(remotes, "is_neighbour", lambda host: False)
    status, _headers, body = fetch(f"http://{remote.here}/{KEY}/")
    assert (status, body) == (403, b"")
    one = phone(remote)
    until(lambda: not one.on)
    assert remote.heard == []


# ---- where it is

@pytest.fixture
def computer(tmp_path, monkeypatch):
    """Makes up the network devices of a computer: name → (address, whether it is a real device, metric of its way out)."""
    def make(devices):
        folder, table = tmp_path / "net", tmp_path / "route"
        ways = ["Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask"]
        for name, (_address, real, metric) in devices.items():
            (folder / name).mkdir(parents=True)
            if real:
                (folder / name / "device").mkdir()
            ways.append(f"{name}\t0001A8C0\t00000000\t0001\t0\t0\t{metric or 0}\t00FFFFFF")
            if metric is not None:
                ways.append(f"{name}\t00000000\t0101A8C0\t0003\t0\t0\t{metric}\t00000000")
        table.write_text("\n".join(ways) + "\n")
        monkeypatch.setattr(remotes, "DEVICES", folder)
        monkeypatch.setattr(remotes, "WAYS", table)
        monkeypatch.setattr(remotes, "_address_of", lambda name: devices[name][0] and remotes.ipaddress.ip_interface(devices[name][0]))
    return make


@pytest.mark.parametrize("devices, first", [
    ({"lo": ("127.0.0.1/8", False, None), "wlp1s0": ("192.168.1.20/24", True, 600)}, "192.168.1.20"),
    ({"docker0": ("172.17.0.1/16", False, None), "wlp1s0": ("192.168.1.20/24", True, 600), "enp2s0": ("192.168.1.21/24", True, 100)}, "192.168.1.21"),
    ({"wg0": ("10.9.0.2/32", False, 50), "wlp1s0": ("192.168.1.20/24", True, 600)}, "192.168.1.20"),  # a VPN
    ({"enp2s0": (None, True, None), "br0": ("192.168.1.22/24", False, 425), "virbr0": ("192.168.122.1/24", False, None)}, "192.168.1.22"),
    ({"enp2s0": ("192.168.7.1/24", True, None), "wlp1s0": ("192.168.1.20/24", True, 600)}, "192.168.1.20"),  # one that leads nowhere
])
def test_it_knows_the_address_that_phones_can_reach(remote, computer, devices, first):
    computer(devices)
    assert remote.address() == f"{first}:{remote.port}/{KEY}"


def test_without_a_network_there_is_no_address(remote, computer):
    computer({"lo": ("127.0.0.1/8", False, None), "wlp1s0": (None, True, None)})
    assert remote.address() is None


def test_the_networks_of_this_computer_are_found():
    assert all(str(network.ip) != "127.0.0.1" for network in remotes.networks())


# ---- keys

def test_keys_are_easy_to_type_and_hard_to_guess():
    keys = {remotes.new_key() for _ in range(200)}
    assert len(keys) == 200
    for key in keys:
        assert len(key) == 11 and key[5] == "-"
        assert not set(key) - set("23456789abcdefghjkmnpqrstuvwxyz-")
