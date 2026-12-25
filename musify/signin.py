# SPDX-License-Identifier: MIT
"""Google's own page for signing in to YouTube Music, for those who don't use Firefox for that. Musify never sees the password: when
the page has led to YouTube Music, it takes along what belongs to YouTube, and nothing else."""

import urllib.parse

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import Adw, WebKit  # noqa: E402

from .firefox import PROOFS  # noqa: E402
from .webpage import SAME  # noqa: E402
from .words import for_pages, tr  # noqa: E402

# Where the website's own button leads.
ADDRESS = ("https://accounts.google.com/ServiceLogin?ltmpl=music&service=youtube&uilel=3&passive=true&continue=https%3A%2F%2Fwww.youtube.com%2F"
           "signin%3Faction_handle_signin%3Dtrue%26app%3Ddesktop%26next%3Dhttps%253A%252F%252Fmusic.youtube.com%252F")
ARRIVED = "https://music.youtube.com/"
REFUSED = "/signin/rejected"


def plain(cookie):
    """A cookie of the web view in the form that firefox.py has them in."""
    ends = cookie.get_expires()
    return {"name": cookie.get_name(), "value": cookie.get_value(), "domain": cookie.get_domain(), "path": cookie.get_path(),
            "expires": ends.to_unix() if ends else 0, "secure": cookie.get_secure(), "hidden": cookie.get_http_only(),
            "same": next(name for name, policy in SAME.items() if policy == cookie.get_same_site_policy())}


class GooglePage(Adw.NavigationPage):
    """Its title is where the listener is, so that nobody has to give a password to they don't know whom."""

    def __init__(self, window, preferences, got):
        super().__init__(title=tr("Sign in"))
        self._window, self._got = window, got
        self._over = False
        self._session = WebKit.NetworkSession.new_ephemeral()  # what Google knows is gone after that
        WebKit.WebContext.get_default().set_preferred_languages(for_pages())
        self._view = WebKit.WebView(network_session=self._session, vexpand=True)
        self._spinner = Adw.Spinner()
        header = Adw.HeaderBar()
        header.pack_end(self._spinner)
        self._refused = Adw.Banner(title=tr("Google doesn't allow signing in here. The sign-in of Firefox can be used instead."), button_label=tr("Go back"))
        layout = Adw.ToolbarView(content=self._view)
        layout.add_top_bar(header)
        layout.add_top_bar(self._refused)
        self.set_child(layout)
        preferences.on(self._refused, "button-clicked", lambda _banner: preferences.pop_subpage())
        preferences.on(self._session, "download-started", lambda _session, download: download.cancel())
        preferences.on(self._view, "load-changed", lambda _view, _event: self._moved())
        preferences.on(self._view, "notify::is-loading", lambda *_: self._spinner.set_visible(self._view.is_loading()))
        preferences.on(self._view, "decide-policy", self._decide)
        preferences.on(self._view, "permission-request", lambda _view, request: (request.deny(), True)[1])
        preferences.on(self, "hidden", lambda _page: self._end())
        self._view.load_uri(ADDRESS)

    def _moved(self):
        address = urllib.parse.urlsplit(self._view.get_uri() or "")
        if address.hostname:
            self.set_title(address.hostname)
        self._refused.set_revealed(REFUSED in address.path)
        if address.geturl().startswith(ARRIVED) and not self._over:
            self._session.get_cookie_manager().get_all_cookies(None, self._look)

    def _look(self, jar, result):
        cookies = [plain(cookie) for cookie in jar.get_all_cookies_finish(result) if f".{cookie.get_domain()}".endswith(".youtube.com")]
        if not self._over and any(cookie["name"] in PROOFS for cookie in cookies):
            self._end()
            self._got(cookies)

    def _end(self):
        self._over = True
        self._view.terminate_web_process()

    def _decide(self, _view, decision, kind):
        if kind == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:  # help, or the terms
            self._window.open_link(decision.get_navigation_action().get_request().get_uri())
            decision.ignore()
            return True
        return False
