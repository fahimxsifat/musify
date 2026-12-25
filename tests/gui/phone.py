"""A phone in the same network: it shows the page of the remote, in a small window of its own."""

import json

from gi.repository import GLib

from musify.webpage import Page
from tests.gui.driver import HERE, Driver, Gtk, WebKit


class Phone:
    pump, until, js, wait, press, texts, picture = Driver.pump, Driver.until, Driver.js, Driver.wait, Driver.press, Driver.texts, Driver.picture

    def __init__(self, address, size=(390, 780), wait=True):
        self.address = address
        scripts = WebKit.UserContentManager()
        scripts.add_script(WebKit.UserScript.new((HERE / "helpers.js").read_text(encoding="utf-8"), WebKit.UserContentInjectedFrames.TOP_FRAME,
                                                 WebKit.UserScriptInjectionTime.START, None, None))
        self.view = WebKit.WebView(user_content_manager=scripts, network_session=WebKit.NetworkSession.new_ephemeral(), settings=Page._settings(False))
        self.window = Gtk.Window(child=self.view, default_width=size[0], default_height=size[1], decorated=False)
        self.window.present()
        self.load(wait)

    def load(self, wait=True):
        """Opens the page, or opens it anew, and may wait until it knows what plays."""
        self.view.load_uri(f"http://{self.address}/")
        self.until(lambda: self.view.get_uri() and not self.view.is_loading(), what="the page on the phone")
        if wait:
            self.wait("document.documentElement.dataset.ready === 'yes'")

    def tap(self, name, where=None):
        self.press(name, where)

    def type(self, text):
        self.js(f"T.type(T.one('input[type=search]'), {json.dumps(text)})")

    def close(self):
        problems = self.js("T.problems")
        self.view.terminate_web_process()
        self.window.destroy()
        GLib.MainContext.default().iteration(False)
        assert problems == []
