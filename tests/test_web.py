# SPDX-License-Identifier: MIT
"""Reaching the internet from networks that aren't plain and simple."""

import http.server
import socket
import threading

import pytest
from gi.repository import Gio, GLib

from musify import __version__, web
from musify.translate import Network


class Resolver:
    def __init__(self, answer):
        self.answer = answer

    def lookup(self, url, cancellable):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def settings(monkeypatch):
    """What GNOME's network settings say about a proxy."""
    for name in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    return lambda answer: monkeypatch.setattr(Gio.ProxyResolver, "get_default", staticmethod(lambda: Resolver(answer)))


def proxies():
    return web.Session().merge_environment_settings("https://music.youtube.com/x", {}, None, None, None)["proxies"]


def test_no_proxy(settings):
    settings(["direct://"])
    assert "https" not in proxies()


def test_the_proxy_from_the_network_settings_is_used(settings):
    settings(["http://proxy.example:3128", "direct://"])
    assert proxies()["https"] == "http://proxy.example:3128"


def test_a_socks_proxy_also_looks_up_the_names(settings):
    settings(["socks://proxy.example:1080"])
    assert proxies()["https"] == "socks5h://proxy.example:1080"
    settings(["socks5://proxy.example:1080"])
    assert proxies()["https"] == "socks5h://proxy.example:1080"


def test_settings_that_cannot_be_read_mean_no_proxy(settings):
    settings(GLib.Error("the script for the settings isn't there"))
    assert "https" not in proxies()


def test_environment_variables_win(settings, monkeypatch):
    settings(["http://proxy.example:3128"])
    monkeypatch.setenv("https_proxy", "http://other.example:8080")
    assert proxies()["https"] == "http://other.example:8080"


def test_translations_are_fetched_the_same_way(settings):
    asked = []

    class Proxy(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):
            asked.append((self.command, self.path, self.headers["User-Agent"]))
            self.send_response(200)
            self.send_header("Content-Length", "5")
            self.end_headers()

        def do_GET(self):
            self.do_HEAD()
            self.wfile.write(b"model")

        def log_message(self, *_):
            pass
    proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    settings([f"http://127.0.0.1:{proxy.server_port}"])
    address = "http://models.example/ko-en"
    try:
        assert Network().size(address) == 5
        assert b"".join(Network().read(address)) == b"model"
    finally:
        proxy.shutdown()
        proxy.server_close()
    assert asked == [("HEAD", address, web.AGENT), ("GET", address, web.AGENT)]


def test_ipv4_is_tried_first():
    six, four = (socket.AF_INET6, 1, 6, "", ("::1", 443, 0, 0)), (socket.AF_INET, 1, 6, "", ("127.0.0.1", 443))
    assert web.addresses("somewhere", 443, ask=lambda *_, **__: [six, six, four]) == [four, six, six]
    assert socket.getaddrinfo is web.addresses


def test_it_says_who_it_is():
    assert web.Session().headers["User-Agent"].startswith(f"Musify/{__version__}")
