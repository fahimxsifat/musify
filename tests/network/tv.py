# SPDX-License-Identifier: MIT
"""Two TVs on the computer "attic". What GNOME and Fedora have for that answers those who look for one: GSSDP for the first one,
and Avahi for the one with Google Cast, about which run.sh tells it."""

import pathlib
import sys

import gi

gi.require_version("GSSDP", "1.6")
from gi.repository import GLib, GSSDP  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).parents[2]))
from tests.home_network import CastTv, DialTv  # noqa: E402


class Room:
    screen, code = "screen-9", ""

    def switch(self, on):
        pass


HERE = "10.9.0.2"
dial = DialTv(Room(), name="Attic TV", host=HERE)
dial.says_id = True
cast = CastTv(Room(), name="Attic, too", host=HERE, port=8009)
client = GSSDP.Client.new_for_address(None, 0, GSSDP.UDAVersion.VERSION_1_1)
group = GSSDP.ResourceGroup.new(client)
for kind in ("upnp:rootdevice", "urn:dial-multiscreen-org:service:dial:1"):
    group.add_resource_simple(kind, f"uuid:{dial.number}::{kind}", f"{dial.address}/dd.xml")
group.set_available(True)
print("on", flush=True)
GLib.MainLoop().run()
