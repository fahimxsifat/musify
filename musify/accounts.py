# SPDX-License-Identifier: MIT
"""The page of the preferences where accounts are connected: the one at YouTube Music, see accountpage.py, and those at Last.fm,
ListenBrainz and Discord."""

import weakref

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .accountpage import NAME, AccountPage  # noqa: E402
from .forms import Form  # noqa: E402
from .keeper import why  # noqa: E402
from .listens import SERVICES, AccountError  # noqa: E402
from .words import tr  # noqa: E402

ASK_EVERY = 3000  # milliseconds between two looks at whether the listener has said yes in the browser


class Accounts(Adw.PreferencesPage):
    def __init__(self, window, preferences):
        super().__init__(title=tr("Accounts"), name="accounts", icon_name="avatar-default-symbolic")
        self._window = window
        self._music = Adw.ActionRow(title=NAME, use_markup=False, activatable=True)
        self._music.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        self._opened = None  # the page about it, as long as it is there
        preferences.on(self._music, "activated", lambda _row: self.open_music(preferences))
        own = Adw.PreferencesGroup(title=tr("Your library"), description=tr("Your likes, playlists, albums and artists, the same here as on your other devices."))
        own.add(self._music)
        self.add(own)
        group = Adw.PreferencesGroup(title=tr("Share what you listen to"), description=(
            tr("Last.fm and ListenBrainz keep a list of the songs you have heard, and Discord shows your friends what is playing. "
            "Only the accounts you connect are told.")))
        self._rows = {}
        for key, name in NAMES.items():
            row = Adw.ActionRow(title=name, use_markup=False)
            preferences.on(row, "activated", lambda _row, key=key: preferences.push_subpage(FORMS[key](window, preferences)))
            leave = Gtk.Button(label=tr("Disconnect"), valign=Gtk.Align.CENTER)
            preferences.on(leave, "clicked", lambda _button, key=key: self._leave(key))
            arrow = Gtk.Image(icon_name="go-next-symbolic")
            row.add_suffix(leave)
            row.add_suffix(arrow)
            group.add(row)
            self._rows[key] = row, leave, arrow
        self.add(group)
        self.refresh()

    def open_music(self, preferences):
        page = AccountPage(self._window, preferences)
        self._opened = weakref.ref(page)
        preferences.push_subpage(page)

    def refresh(self):
        about = self._window.api.account.about()
        self._music.set_subtitle(why(about) or tr("Connected as {name}", name=about["name"]) if about else tr("Not connected"))
        if page := self._opened and self._opened():
            page.refresh()
        accounts, discord = self._window.api.listens.accounts(), self._window.api.discord.connected
        for key, (row, leave, arrow) in self._rows.items():
            account = accounts.get(key) or (key == "discord" and discord)
            fine = bool(account) and (key == "discord" or not account["refused"])
            row.set_subtitle(tr("Not connected") if not account else tr("Not accepted any more. Connect it again.") if not fine else
                             tr("Friends see what you play") if key == "discord" else tr("Connected as {name}", name=account["name"]))
            row.set_activatable(not fine)
            arrow.set_visible(not fine)
            leave.set_visible(bool(account))

    def _leave(self, key):
        api = self._window.api
        api.discord.leave() if key == "discord" else api.listens.leave(key)
        self.refresh()


class ServiceForm(Form):
    """What a service has to know."""

    def __init__(self, window, preferences, service):
        super().__init__(window, preferences, NAMES[service])
        self._service, self._listens = service, window.api.listens

    def _attempt(self, work, good):
        """Slow work. `good` hears what came of it."""
        def run():
            try:
                return work(), None
            except AccountError as problem:
                return None, str(problem)

        def done(came):
            result, problem = came
            if problem:
                self._show()
                self._window.say(problem)
            else:
                good(result)
        self._window.later(run, done)

    def _connected(self, _result=None):
        self._leave()
        self._window.accounts_changed()
        account = self._listens.accounts().get(self._service)
        service = NAMES[self._service]
        self._window.say(tr("Connected to {service} as {name}", service=service, name=account["name"]) if account else tr("Connected to {service}", service=service))


class ListenBrainzForm(ServiceForm):
    def __init__(self, window, preferences):
        super().__init__(window, preferences, "listenbrainz")
        self._link(tr("Open your ListenBrainz settings"), tr("Your user token is there"), "https://listenbrainz.org/settings/")
        self._token = self._field(tr("User token"), Adw.PasswordEntryRow)
        self._server = self._field(tr("Address of another server (optional)"), needed=False)
        self._show()

    def _begin(self):
        self._show(tr("Connecting…"))
        token, server = self._token.get_text(), self._server.get_text()
        self._attempt(lambda: self._listens.connect("listenbrainz", token=token, server=server), self._connected)


class LastFmForm(ServiceForm):
    def __init__(self, window, preferences):
        super().__init__(window, preferences, "lastfm")
        self._group.set_description(tr("Last.fm wants a key from every app. Yours is free, and made in a minute."))
        self._link(tr("Make a key"), tr("Any name will do. The rest can stay empty."), "https://www.last.fm/api/account/create")
        self._key = self._field(tr("API key"))
        self._secret = self._field(tr("Shared secret"), Adw.PasswordEntryRow)
        self._show()

    def _begin(self):
        self._show(tr("Connecting…"))
        key, secret = self._key.get_text(), self._secret.get_text()
        self._attempt(lambda: self._listens.ask_lastfm(key, secret), self._ask)

    def _ask(self, address):
        self._show(tr("Waiting for your yes in the browser…"))
        self._window.open_link(address)
        self._look_soon()

    def _look_soon(self):
        GLib.timeout_add(ASK_EVERY, self._look)

    def _look(self):
        if not self._left:
            self._attempt(self._listens.finish_lastfm, lambda yes: self._connected() if yes else self._look_soon())
        return GLib.SOURCE_REMOVE


class DiscordForm(ServiceForm):
    def __init__(self, window, preferences):
        super().__init__(window, preferences, "discord")
        self._group.set_description(tr("Discord wants an ID from every app. Yours is free, and made in a minute."))
        self._link(tr("Make an application"), tr("Friends will see the name you give it, such as Musify. Then copy its application ID."),
                   "https://discord.com/developers/applications")
        self._application = self._field(tr("Application ID"))
        self._show()

    def _begin(self):
        self._show(tr("Connecting…"))
        typed = self._application.get_text()
        self._attempt(lambda: self._window.api.discord.connect(typed), self._connected)


NAMES = {**{key: service.name for key, service in SERVICES.items()}, "discord": "Discord"}
FORMS = {"listenbrainz": ListenBrainzForm, "lastfm": LastFmForm, "discord": DiscordForm}
