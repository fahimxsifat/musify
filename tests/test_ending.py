"""The end of the program: at once, also when one of its threads waits for a computer that hangs."""

import socket
import subprocess
import sys
import textwrap

import pytest


@pytest.fixture
def run(tmp_path):
    """Starts a small program with `musify.ending`. It can reach the test at `sys.argv[1]`."""
    begun = []

    def run(code, *args, within=()):
        program = tmp_path / "program.py"
        program.write_text(textwrap.dedent(code))
        begun.append(subprocess.Popen([*within, sys.executable, program, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                      env={"PYTHONPATH": ":".join(sys.path)}))
        return begun[-1]
    yield run
    for program in begun:
        program.communicate(timeout=10)


@pytest.fixture
def other(tmp_path):
    """Somebody the program is connected to, like the desktop that shows its window."""
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(tmp_path / "desktop"))
        listener.listen()
        listener.settimeout(10)
        yield listener


def test_the_others_notice_at_once(run, other, tmp_path):
    program = run("""
        import socket, sys
        from musify import ending
        desktop = socket.socket(socket.AF_UNIX)
        desktop.connect(sys.argv[1])
        desktop.sendall(b"here")
        with open(sys.argv[2], "w") as kept:
            ending.cut_off()
            input()  # it is still there, as if it couldn't end
            kept.write("all of it")
        print("said")
    """, other.getsockname(), str(tmp_path / "kept"))
    connection, _ = other.accept()
    with connection:
        connection.settimeout(10)
        assert connection.recv(10) == b"here" and connection.recv(10) == b""
    assert program.poll() is None
    assert program.communicate("\n", timeout=10)[0] == "said\n"
    assert (tmp_path / "kept").read_text() == "all of it", "files are left alone"


def test_it_says_how_it_went(run):
    assert run("from musify import ending; ending.leave(3)").wait(10) == 3


def test_it_can_start_anew(run):
    program = run("""
        import os, sys
        from musify import ending
        os.environ["LANGUAGE"] = "de"
        ending.leave(0, [sys.executable, "-c", "import os; print('again', os.environ.get('LANGUAGE'), os.environ['SAID'])"], {"SAID": "something"})
        print("not this")
    """)
    assert program.stdout.read() == "again None something\n" and program.wait(10) == 0


def test_it_starts_anew_although_the_desktop_seems_to_be_gone(run):
    """GLib ends a program whose connection to the desktop's bus breaks. GTK's settings bring a thread along that notices it."""
    program = run("""
        import sys, threading, time
        from gi.repository import Gio, GLib
        from musify import ending
        there = threading.Event()
        def listen():
            global bus
            own = GLib.MainContext()
            own.push_thread_default()
            bus = Gio.bus_get_sync(Gio.BusType.SESSION)
            there.set()
            GLib.MainLoop.new(own, False).run()
        threading.Thread(target=listen, daemon=True).start()
        there.wait()
        cut = ending.cut_off
        ending.cut_off = lambda: (cut(), bus.emit_signal(None, "/", "some.thing", "Else", None), time.sleep(0.5))
        ending.leave(0, [sys.executable, "-c", "print('again')"])
    """, within=["dbus-run-session", "--"])
    assert program.communicate(timeout=10)[0].split() == ["again"]
    assert program.returncode == 0
