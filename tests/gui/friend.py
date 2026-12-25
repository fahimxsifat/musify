"""Somebody else in the party, with the app's own player and party in a page of their own."""

import json

from musify import words
from musify.page import UI, script
from musify.relay import Relay, RelayError
from musify.webpage import Page
from tests.gui.driver import HERE, Driver, WebKit

PARTS = ("words.js", "format.js", "queue.js", "player.js", "party.js")


class Friend:
    pump, until, js = Driver.pump, Driver.until, Driver.js

    def __init__(self, name, songs, service):
        self.name, self.songs, self.service = name, songs, service
        self.relay = Relay()
        self.relay.tell = lambda news: self.do(f"friend.hears({json.dumps(news)})")
        messages = WebKit.UserContentManager()
        messages.register_script_message_handler_with_reply("wire", None)
        messages.connect("script-message-with-reply-received::wire", self._wire)
        self.view = WebKit.WebView(user_content_manager=messages, network_session=WebKit.NetworkSession.new_ephemeral(), settings=Page._settings(False))
        code = script({"SONGS": songs, "SPOKEN": words.spoken()}, *(file.read_text(encoding="utf-8") for file in (*(UI / part for part in PARTS), HERE / "friend.js")))
        self.view.load_html(f"<meta charset=utf-8><script>{code}</script>", "https://friend.musify/")
        self.until(lambda: self.js("!!window.friend"), what="the friend's page")

    def _wire(self, _messages, value, reply):
        what, *how = json.loads(value.to_string())
        try:
            answer = getattr(self.relay, what)(*how)
        except RelayError as problem:
            reply.return_error_message(str(problem))
        else:
            reply.return_value(value.get_context().evaluate(json.dumps(json.dumps(answer)), -1))
        return True

    def do(self, code):
        self.view.evaluate_javascript(code, -1, None, None, None, None, None)

    def wait(self, expression, **more):
        return self.until(lambda: self.js(expression), what=f"“{expression}” at {self.name}'s", **more)

    @property
    def told(self):
        return self.js("friend.told")

    def play(self, *numbers, at=0):
        """Plays some of the songs, counted from 0."""
        self.do(f"friend.player.playList({json.dumps([self.songs[i] for i in numbers])}, 0, {{ at: {at} }})")
        self.wait("friend.player.status === 'playing'")

    def start(self, open=True):
        """Gives the code of the new party."""
        self.do(f"friend.party.start({json.dumps(self.name)}, {{ open: {json.dumps(open)}, server: {json.dumps(self.service.name)} }})")
        self.wait("friend.party.online && !!friend.party.lead")
        return self.js("friend.party.code")

    def join(self, code):
        self.do(f"friend.party.join({json.dumps(code)}, {json.dumps(self.name)})")
        self.wait("friend.party.role === 'guest'")

    def close(self):
        problems = self.js("friend.problems")
        self.relay.close()
        self.view.terminate_web_process()
        assert problems == []
