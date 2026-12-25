# SPDX-License-Identifier: MIT
"""A bus like the desktop's, with none of the desktop's services on it."""

import functools
import threading

from gi.repository import Gio, GLib

# What every bus can do itself. Whatever else is asked for gets an error at once.
METHODS = """<node><interface name="org.freedesktop.DBus">
  <method name="Hello"><arg type="s" direction="out"/></method>
  <method name="AddMatch"><arg type="s" direction="in"/></method>
  <method name="RemoveMatch"><arg type="s" direction="in"/></method>
  <method name="ListNames"><arg type="as" direction="out"/></method>
</interface></node>"""
ANSWERS = {"Hello": GLib.Variant("(s)", (":1.1",)), "ListNames": GLib.Variant("(as)", ([],))}


@functools.cache
def empty_bus():
    """The bus's address. It opens with the first call and lasts as long as the program.

    It has a thread of its own: a program that connects to it never waits for this one's window.
    """
    context = GLib.MainContext.new()
    members = set()

    def answer(_member, _sender, _path, _interface, method, _values, call):
        call.return_value(ANSWERS.get(method))

    def joined(_server, member):
        member.register_object("/org/freedesktop/DBus", Gio.DBusNodeInfo.new_for_xml(METHODS).interfaces[0], answer, None, None)
        member.connect("closed", lambda *_: members.discard(member))
        members.add(member)
        return True

    def run():
        context.push_thread_default()
        server.start()
        GLib.MainLoop.new(context, False).run()

    context.push_thread_default()  # the server belongs to the context it is made in
    server = Gio.DBusServer.new_sync(f"unix:abstract=musify-{GLib.uuid_string_random()}", Gio.DBusServerFlags.AUTHENTICATION_REQUIRE_SAME_USER,
                                     Gio.dbus_generate_guid(), None, None)
    context.pop_thread_default()
    server.connect("new-connection", joined)
    threading.Thread(target=run, name="musify-bus", daemon=True).start()
    return server.get_client_address()
