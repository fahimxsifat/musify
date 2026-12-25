# SPDX-License-Identifier: MIT
"""The page of the preferences about the listener's account at YouTube Music: connecting it, and what is done with it."""

import time
import weakref

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .keeper import why  # noqa: E402
from .listens import AccountError  # noqa: E402
from .signin import GooglePage  # noqa: E402
from .words import ago, plural, tr  # noqa: E402

NAME = "YouTube Music"
SITE = "https://music.youtube.com"
LOOK_EVERY = 500  # milliseconds, at how the comparison is going


class AccountPage(Adw.NavigationPage):
    def __init__(self, window, preferences):
        super().__init__(title=NAME)
        self._window, self._account, self._sync = window, window.api.account, window.api.sync
        self._preferences = weakref.proxy(preferences)  # which have this page; if it had them too, neither would ever go
        self._busy = False  # connecting, or leaving
        self._problem = None  # why the sign-in of Firefox couldn't be used
        self._people = []  # everybody that this sign-in is for
        self._timer = 0
        page = Adw.PreferencesPage()
        for group in (self._whose(), self._ways(), self._library(), self._small_print()):
            page.add(group)
        layout = Adw.ToolbarView(content=page)
        layout.add_top_bar(Adw.HeaderBar())
        self.set_child(layout)
        preferences.on(self, "map", lambda _page: self._watch())
        preferences.on(self, "unmap", lambda _page: self._stop_watching())
        self.refresh()
        self._ask_for_people()

    # ---- what it consists of

    def _button(self, label, run):
        button = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
        self._preferences.on(button, "clicked", lambda _button: run())
        return button

    def _row(self, title, *more, run=None, **about):
        row = Adw.ActionRow(title=title, use_markup=False, activatable=bool(run), **about)
        for part in more:
            row.add_suffix(part)
        if run:
            self._preferences.on(row, "activated", lambda _row: run())
        return row

    @staticmethod
    def _group(*rows, **about):
        group = Adw.PreferencesGroup(**about)
        for row in rows:
            group.add(row)
        return group

    def _whose(self):
        self._face = Adw.Avatar(size=40, show_initials=True)
        self._name = self._row("", self._button(tr("Disconnect"), self._ask_to_leave))
        self._name.add_prefix(self._face)
        self._channel = Adw.ComboRow(title=tr("Channel"), visible=False)
        self._preferences.on(self._channel, "notify::selected", lambda *_: self._choose())
        self._person = self._group(self._name, self._channel)
        return self._person

    def _ways(self):
        self._connecting = Adw.Spinner()
        self._firefox = self._row(tr("Use the sign-in of Firefox"), self._connecting, self._button(tr("Connect"), self._use_firefox))
        self._site = self._row(tr("Open music.youtube.com"), Gtk.Image(icon_name="adw-external-link-symbolic"), run=lambda: self._window.open_link(SITE))
        self._google = self._row(tr("Sign in here"), Gtk.Image(icon_name="go-next-symbolic"), run=self._open_google, subtitle=tr("On Google's own page"))
        self._sign_in = self._group(self._firefox, self._site, self._google)
        return self._sign_in

    def _library(self):
        self._together = Adw.SwitchRow(title=tr("Keep both the same"), subtitle=tr("What you like, save and follow here is in your account too, and the other way round"))
        self._preferences.on(self._together, "notify::active", lambda *_: self._switch())
        self._comparing = Adw.Spinner()
        self._now = self._button(tr("Compare now"), self._window.keeper.compare)
        self._compared = self._row("", self._comparing, self._now)
        self._only_here = self._row("", self._button(tr("Add to your account"), self._add_all), subtitle=tr("Songs, albums, artists, podcasts and playlists of others"))
        self._both = self._group(self._together, self._compared, self._only_here, title=tr("Your library"))
        return self._both

    def _small_print(self):
        return self._group(description=(tr("Musify never sees your password. Google offers no official way into YouTube Music for apps like this one, "
                                        "so it may stop working one day. Your library here would stay.")))

    # ---- how it is

    def refresh(self):
        about, sync = self._account.about(), self._sync
        reason = why(about)
        self._person.set_visible(bool(about))
        if about:
            self._face.set_text(about["name"])
            self._name.set_title(about["name"])
            self._name.set_subtitle(reason or about["handle"] or "")
        self._person.set_sensitive(not self._busy)

        self._sign_in.set_visible(not about or bool(reason))
        self._sign_in.set_description("" if about else tr("Your likes, playlists, albums and artists, the same here as on your phone, and a start page made for you."))
        self._firefox.set_subtitle(self._problem or tr("If you use YouTube Music there. Musify only reads what belongs to youtube.com."))
        self._site.set_visible(bool(self._problem or reason))
        self._connecting.set_visible(self._busy)
        self._sign_in.set_sensitive(not self._busy)

        self._both.set_visible(bool(about) and not reason)
        self._channel.set_visible(bool(about) and not reason and len(self._people) > 1)
        if not about or reason:
            return
        self._together.set_active(sync.on)
        waiting = sync.waiting if sync.on else 0
        self._comparing.set_visible(sync.busy)
        self._now.set_visible(not sync.busy)
        self._compared.set_title(tr("Compared {when}", when=ago(time.time() - sync.compared)) if sync.compared else tr("Not compared yet"))
        self._compared.set_subtitle(self._window.keeper.trouble or (
            plural(waiting, "{n} change still to be sent to your account", "{n} changes still to be sent to your account") if waiting else
            tr("This is done by itself every few hours")))
        more = sync.only_here() if sync.on and sync.compared else 0
        self._only_here.set_visible(more > 0)
        self._only_here.set_title(plural(more, "{n} thing is only in Musify", "{n} things are only in Musify"))

    def _state(self):
        sync = self._sync
        return sync.busy, sync.compared, sync.waiting, self._window.keeper.trouble, ago(time.time() - sync.compared)

    def _watch(self):
        """As long as somebody looks."""
        last = [self._state()]

        def look():
            if last[0] != (now := self._state()):
                last[0] = now
                self.refresh()
            return GLib.SOURCE_CONTINUE
        self._timer = GLib.timeout_add(LOOK_EVERY, look)

    def _stop_watching(self):
        GLib.source_remove(self._timer)

    # ---- connecting

    def _attempt(self, work, failed, good=lambda: None):
        """Slow work for the account."""
        def run():
            try:
                work()
            except AccountError as problem:
                return str(problem)

        def done(problem):
            self._busy = False
            if problem:
                failed(problem)
            else:
                good()
            self.refresh()
        self._busy = True
        self.refresh()
        self._window.later(run, done)

    def _connect(self, work, failed):
        def good():
            self._window.say(tr("Connected to {service} as {name}", service=NAME, name=self._account.about()["name"]))
            self._ask_for_people()
        self._problem = None
        self._attempt(work, failed, good)

    def _use_firefox(self):
        self._connect(self._account.use_browser, lambda problem: setattr(self, "_problem", problem))

    def _open_google(self):
        def got(cookies):
            self._preferences.pop_subpage()
            self._connect(lambda: self._account.use(cookies), self._window.say)
        self._preferences.push_subpage(GooglePage(self._window, self._preferences, got))

    # ---- several channels, or several people

    def _ask_for_people(self):
        def ask():
            try:
                return self._account.profiles()
            except AccountError:  # that shows elsewhere
                return []

        if self._account.about() and not why(self._account.about()):
            self._window.later(ask, self._show_people)

    def _show_people(self, people):
        self._people = []  # filling it is no choice
        self._channel.set_model(Gtk.StringList.new([f"{one['name']} ({one['handle']})" if one["handle"] else one["name"] for one in people]))
        self._channel.set_selected(next((place for place, one in enumerate(people) if one["chosen"]), 0))
        self._people = people
        self.refresh()

    def _choose(self):
        if not self._people:
            return
        people, chosen = self._people, self._people[self._channel.get_selected()]

        def failed(problem):
            self._window.say(problem)
            self._show_people(people)

        def good():
            self._people = [{**one, "chosen": one is chosen} for one in people]
        self._attempt(lambda: self._account.choose(chosen["id"]), failed, good)

    # ---- the library

    def _switch(self):
        if self._together.get_active() != self._sync.on:
            self._sync.on = self._together.get_active()
            self._window.keeper.look()
            self.refresh()

    def _add_all(self):
        self._window.later(self._sync.add_all, lambda _many: self.refresh())

    # ---- leaving

    def _ask_to_leave(self):
        came = self._sync.came
        question = Adw.AlertDialog(heading=tr("Disconnect from {service}?", service=NAME), body=tr("Nothing changes in your account."))
        question.add_response("cancel", tr("Cancel"))
        if came:
            question.set_body(plural(
                came, "{n} song, album or artist came from your account. It can stay in your library here, or go again. Nothing changes in the account.",
                "{n} songs, albums and artists came from your account. They can stay in your library here, or go again. Nothing changes in the account."))
            question.add_response("remove", tr("Disconnect and remove them"))
            question.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        question.add_response("keep", tr("Disconnect and keep them") if came else tr("Disconnect"))
        question.set_default_response("cancel")
        question.set_close_response("cancel")
        self._preferences.on(question, "response", lambda _question, answer: answer != "cancel" and self._leave(answer == "keep"))
        question.present(self)

    def _leave(self, keep):
        def gone():
            self._people = []
        self._attempt(lambda: self._sync.leave(keep), self._window.say, gone)
