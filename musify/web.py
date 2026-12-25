# SPDX-License-Identifier: MIT
"""Reaches the internet the way the rest of the desktop does."""

import socket

import requests
from gi.repository import Gio, GLib

from . import __version__

AGENT = f"Musify/{__version__} (music player for Linux)"
DIRECT = "direct://"
NAMES = {"socks": "socks5h", "socks5": "socks5h", "socks4": "socks4a", "socks4a": "socks4a"}  # these also look up the address


def addresses(*place, ask=socket.getaddrinfo, **options):
    """IPv4 comes first. In a home network with half-working IPv6, everything would take ages otherwise."""
    return sorted(ask(*place, **options), key=lambda found: found[0] != socket.AF_INET)


socket.getaddrinfo = addresses


def desktop_proxy(address):
    """The proxy from GNOME's network settings, in the form that `requests` wants."""
    try:
        first = (Gio.ProxyResolver.get_default().lookup(address, None) or [DIRECT])[0]
    except GLib.Error:
        first = DIRECT
    if first == DIRECT:
        return {}
    kind, _, place = first.partition("://")
    return dict.fromkeys(("http", "https"), f"{NAMES.get(kind, kind)}://{place}")


class Session(requests.Session):
    def __init__(self):
        super().__init__()
        self.headers["User-Agent"] = AGENT

    def merge_environment_settings(self, url, proxies, stream, verify, cert):
        settings = super().merge_environment_settings(url, proxies, stream, verify, cert)
        if not {"https", "all"} & settings["proxies"].keys():  # environment variables come first
            settings["proxies"] = {**settings["proxies"], **desktop_proxy(url)}
        return settings
