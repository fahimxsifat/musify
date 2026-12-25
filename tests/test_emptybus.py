"""The bus without any services, which the web process gets instead of the desktop's."""

import time

import gi
import pytest

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from musify.emptybus import empty_bus  # noqa: E402


@pytest.fixture
def member():
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    connection = Gio.DBusConnection.new_for_address_sync(empty_bus(), flags, None, None)
    yield connection
    connection.close_sync(None)


def test_a_program_can_connect_to_it_as_to_any_other(member):
    # This test runs no main loop, so the answers don't need one: whoever connects never waits for the window.
    assert member.get_unique_name()


def test_nobody_answers_there_and_that_is_known_at_once(member):
    began = time.monotonic()
    with pytest.raises(GLib.Error):
        member.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Inhibit", "Inhibit",
                         GLib.Variant("(sua{sv})", ("", 8, {})), None, Gio.DBusCallFlags.NONE, 5000, None)
    assert time.monotonic() - began < 1


def test_there_is_only_one():
    assert empty_bus() == empty_bus()
