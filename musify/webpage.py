# SPDX-License-Identifier: MIT
"""The web view that shows the interface, and nothing but the interface."""

import concurrent.futures
import contextlib
import json
import os
import secrets
import sys
import time

import gi

gi.require_version("Soup", "3.0")
gi.require_version("WebKit", "6.0")
from gi.repository import Gio, GLib, Soup, WebKit  # noqa: E402

from .bridge import Bridge  # noqa: E402
from .emptybus import empty_bus  # noqa: E402
from .page import build_page  # noqa: E402
from .sound import OUTPUT  # noqa: E402
from .words import for_pages  # noqa: E402

# How many workers there are. What waits for "library" or "account" is done one after the other, and slow files hold up nobody else.
LINES = {None: 8, "files": 4, "library": 1, "account": 1}
ACCOUNT_GETS = 3  # seconds for what is on its way to the listener's account when Musify ends

# YouTube asks apps that embed its player to say who they are by using their app ID as the address.
ADDRESS = "https://app.musify.musify/"

# Music has to keep its place while the window is minimised or on another workspace.
NOT_WHILE_HIDDEN = {"HiddenPageDOMTimerThrottling", "PageVisibilityBasedProcessSuppression"}

# For the web process, which would call itself WebKit, and ask the desktop to keep the screen on for as long as it plays
# music, even with the window put away. Whether the screen may go dark is decided in desktop.py, and it has no other use
# for the desktop's services. For the output, see sound.py.
SURROUNDINGS = {
    "DBUS_SESSION_BUS_ADDRESS": empty_bus,
    "PULSE_PROP": lambda: f"target.object={OUTPUT} application.icon_name=app.musify.Musify",
    "PULSE_PROP_OVERRIDE": lambda: "application.name=Musify",
}

# Only looks, from its own separate world: is YouTube showing an advert right now?
WATCHER = """
(() => {
  let last = null;
  const look = () => {
    const player = document.querySelector('.html5-video-player');
    const advert = !!player && player.classList.contains('ad-showing');
    if (player && advert !== last) { last = advert; webkit.messageHandlers.watcher.postMessage(advert ? 'yes' : 'no'); }
  };
  new MutationObserver(look).observe(document.documentElement, { subtree: true, attributes: true, attributeFilter: ['class'] });
  look();
})();
"""


SAME = {"none": Soup.SameSitePolicy.NONE, "lax": Soup.SameSitePolicy.LAX, "strict": Soup.SameSitePolicy.STRICT}


def baked(cookie):
    """A cookie of a sign-in (see firefox.py), for the web view."""
    lasts = int(cookie["expires"] - time.time()) if cookie["expires"] else -1  # as long as Musify runs
    made = Soup.Cookie.new(cookie["name"], cookie["value"], cookie["domain"], cookie["path"], lasts)
    made.set_secure(cookie["secure"])
    made.set_http_only(cookie["hidden"])
    made.set_same_site_policy(SAME[cookie["same"]])
    return made


@contextlib.contextmanager
def surroundings():
    """What is started meanwhile finds these."""
    before = {name: os.environ.get(name) for name in SURROUNDINGS}
    os.environ.update({name: find() for name, find in SURROUNDINGS.items()})
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value


class Page:
    """`actions` are what the interface may ask of the window; `handed` makes what it starts with.
    `simple` draws everything without the graphics card."""

    def __init__(self, api, actions, cover, handed, open_link, crashed, scripts=(), simple=False):
        self._api = api
        self._actions = {**actions, "ready": self._now_ready}
        self._ready = False
        self._waiting = []
        self._cover = cover
        self._handed = handed
        self._open_link = open_link
        self._lines = {queue: concurrent.futures.ThreadPoolExecutor(workers, f"musify-{queue}") for queue, workers in LINES.items()}
        self._bridge = None
        self._closed = False

        # Nothing of YouTube's is kept between runs. It also keeps the web view from adding a second
        # entry to the desktop's media controls, next to the app's own.
        self._session = session = WebKit.NetworkSession.new_ephemeral()
        self._sign_ins = []  # that have to be brought to it: (cookies, what is done after that)
        self._signed_in = False
        session.connect("download-started", lambda _session, download: download.cancel())

        messages = WebKit.UserContentManager()
        messages.register_script_message_handler_with_reply("musify", None)
        messages.connect("script-message-with-reply-received::musify", self._heard)
        messages.register_script_message_handler("watcher", "watcher")
        messages.connect("script-message-received::watcher", self._watched)
        everywhere, start, end = (WebKit.UserContentInjectedFrames.ALL_FRAMES, WebKit.UserScriptInjectionTime.START,
                                  WebKit.UserScriptInjectionTime.END)
        messages.add_script(WebKit.UserScript.new_for_world(
            WATCHER, everywhere, end, "watcher", ["https://www.youtube.com/embed/*"], None))
        for script in scripts:
            messages.add_script(WebKit.UserScript.new(script, WebKit.UserContentInjectedFrames.TOP_FRAME, start, None, None))

        self.view = WebKit.WebView(
            web_context=self._context(), network_session=session, user_content_manager=messages, settings=self._settings(simple),
            website_policies=WebKit.WebsitePolicies(autoplay=WebKit.AutoplayPolicy.ALLOW), hexpand=True, vexpand=True)
        self.view.connect("decide-policy", self._decide)
        self.view.connect("permission-request", lambda _view, request: (request.deny(), True)[1])
        self.view.connect("context-menu", lambda _view, _menu, hit: not hit.context_is_editable())
        self.view.connect("script-dialog", lambda *_: True)
        self.view.connect("enter-fullscreen", lambda *_: True)
        self.view.connect("web-process-terminated", lambda _view, reason: self._closed or crashed(reason))

    def _context(self):
        context = WebKit.WebContext()
        context.set_preferred_languages(for_pages())
        context.register_uri_scheme("musify-art", self._give_cover)
        security = context.get_security_manager()
        security.register_uri_scheme_as_secure("musify-art")
        security.register_uri_scheme_as_cors_enabled("musify-art")
        return context

    @staticmethod
    def _settings(simple):
        settings = WebKit.Settings(
            enable_back_forward_navigation_gestures=False, enable_developer_extras=False, enable_page_cache=False,
            media_playback_requires_user_gesture=False, enable_smooth_scrolling=True)
        if simple:
            settings.set_hardware_acceleration_policy(WebKit.HardwareAccelerationPolicy.NEVER)
        features = WebKit.Settings.get_all_features()
        for feature in (features.get(i) for i in range(features.get_length())):
            if feature.get_identifier() in NOT_WHILE_HIDDEN:
                settings.set_feature_enabled(feature, False)
        return settings

    def run(self, work, queue=None):
        """Does something slow away from the window's own thread. For the queues, see `Api.queue`."""
        kept = [work]

        def do():
            try:
                kept[0]()
            except Exception:  # or nobody would ever hear of it
                if queue == "library" or not self._closed:
                    sys.excepthook(*sys.exc_info())
            GLib.idle_add(kept.clear)  # it may know widgets, and those may only go on the window's own thread
        if not self._closed:
            self._lines[queue].submit(do)

    def close(self):
        self._closed = True
        for queue in (None, "files"):
            self._lines[queue].shutdown(wait=False, cancel_futures=True)
        self._lines["library"].shutdown()  # what the listener changed last is still saved
        concurrent.futures.wait([self._lines["account"].submit(lambda: None)], ACCOUNT_GETS)
        self._lines["account"].shutdown(wait=False, cancel_futures=True)
        self.view.terminate_web_process()

    # ---- for whom YouTube's player plays

    def sign_in(self, cookies, done=lambda: None):
        """It is for whoever these cookies belong to, from the next time it is opened. Without any, for a visitor."""
        if not cookies and not self._signed_in:
            done()
            return
        self._signed_in = True
        self._sign_ins.append((cookies, done))
        if len(self._sign_ins) == 1:  # and otherwise after those before it, or they would get mixed
            self._next_sign_in()

    def _next_sign_in(self):
        cookies, done = self._sign_ins[0]
        cookies = [cookie for cookie in cookies if not 0 < cookie["expires"] < time.time() + 1]
        left = len(cookies)
        jar = self._session.get_cookie_manager()

        def cleared(data, result):
            with contextlib.suppress(GLib.Error):
                data.clear_finish(result)
            for cookie in cookies:
                jar.add_cookie(baked(cookie), None, added)
            if not cookies:
                finished()

        def added(_jar, result):
            nonlocal left
            with contextlib.suppress(GLib.Error):
                jar.add_cookie_finish(result)
            left -= 1
            if not left:
                finished()

        def finished():
            self._sign_ins.pop(0)
            if not self._closed:
                self._signed_in = bool(cookies or self._sign_ins)
                done()
                if self._sign_ins:
                    self._next_sign_in()
        self._session.get_website_data_manager().clear(WebKit.WebsiteDataTypes.COOKIES, 0, None, cleared)

    # ---- the page itself

    def load(self, cookies=()):
        """`cookies` are the sign-in for YouTube's player."""
        self._ready = False
        self.sign_in(cookies, self._load)

    def _load(self):
        key = secrets.token_urlsafe(24)
        self._bridge = Bridge(key, self._api, self._actions, self.run)
        page = build_page(secrets.token_urlsafe(16), {"key": key, **self._handed()})
        with surroundings():
            self.view.load_html(page, ADDRESS)

    def tell(self, message):
        """Sends the interface a message; see `HEARD` in main.js. Until it is there, messages wait."""
        if not self._ready:
            self._waiting.append(message)
            return
        self.view.evaluate_javascript(f"window.musify({json.dumps(message)})", -1, None, None, None, None, None)

    def _now_ready(self):
        self._ready = True
        waiting, self._waiting = self._waiting, []
        for message in waiting:
            self.tell(message)

    def _heard(self, _messages, value, reply):
        def answer(good, result):
            def give():
                if good:
                    reply.return_value(value.get_context().evaluate(json.dumps(result), -1))
                else:
                    reply.return_error_message(result)
                return GLib.SOURCE_REMOVE
            GLib.idle_add(give, priority=GLib.PRIORITY_DEFAULT)
        self._bridge.receive(value.to_string(), answer)
        return True

    def _watched(self, _messages, value):
        self.tell({"type": "advert", "on": value.to_string() == "yes"})

    # ---- what may be loaded

    def _decide(self, _view, decision, kind):
        if kind == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:
            address = decision.get_navigation_action().get_request().get_uri()
            decision.ignore()
            if address.startswith(("https://", "http://")):
                self._open_link(address)
            return True
        if kind == WebKit.PolicyDecisionType.RESPONSE and decision.is_main_frame_main_resource():
            if decision.get_request().get_uri() != ADDRESS:
                decision.ignore()
                return True
        return False

    def _give_cover(self, request):
        """musify-art://cover/<song>: the picture that belongs to a song on this computer."""
        def find():
            found = self._cover(request.get_path().strip("/"))
            GLib.idle_add(give, found, priority=GLib.PRIORITY_DEFAULT)

        def give(found):
            if not found:
                request.finish_error(GLib.Error.new_literal(Gio.io_error_quark(), "no cover", Gio.IOErrorEnum.NOT_FOUND))
                return GLib.SOURCE_REMOVE
            data, kind = found
            stream = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
            response = WebKit.URISchemeResponse.new(stream, len(data))
            response.set_content_type(kind)
            headers = Soup.MessageHeaders.new(Soup.MessageHeadersType.RESPONSE)
            headers.append("Access-Control-Allow-Origin", "*")  # so the page can read the cover's colours
            headers.append("Cache-Control", "max-age=86400")
            response.set_http_headers(headers)
            request.finish_with_response(response)
            return GLib.SOURCE_REMOVE
        self.run(find, "files")
