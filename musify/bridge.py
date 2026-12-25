# SPDX-License-Identifier: MIT
"""Carries messages between the interface and the rest of the app.

A message is JSON: {"key", "call": name, "args"} for the Api, which may be slow and therefore runs
on a worker, or {"key", "do": name, "args"} for the window, which runs right away. Calls run side by
side, except for those that change something. The key matters: YouTube's frame sits on the same
page and could otherwise send messages too.
"""

import json
import secrets
import sys
import traceback

from .api import ApiError
from .words import tr


class Bridge:
    """`run(work, queue)` does something on a worker, after what waits in the same queue already if there is one."""

    def __init__(self, key, api, actions, run):
        self._key = key
        self._api = api
        self._actions = actions
        self._run = run

    def receive(self, text, answer):
        """`answer(ok, value)` gets JSON when it went well, and otherwise the problem in words."""
        try:
            message = json.loads(text)
        except ValueError:
            message = None
        if not self._allowed(message):
            answer(False, tr("That message can't be understood"))
        elif message.get("do") in self._actions:
            self._try(self._actions[message["do"]], message["args"], answer)
        elif isinstance(message.get("call"), str):
            name = message["call"]
            self._run(lambda: self._try(self._api.call, (name, message["args"]), answer), self._api.queue(name, message["args"]))
        else:
            answer(False, tr("That message can't be understood"))

    def _allowed(self, message):
        if not isinstance(message, dict) or not isinstance(message.get("args"), list):
            return False
        key = message.get("key")
        return isinstance(key, str) and secrets.compare_digest(key.encode(), self._key.encode())

    @staticmethod
    def _try(work, args, answer):
        try:
            value = json.dumps(work(*args))
        except ApiError as error:
            answer(False, str(error))
        except Exception:
            traceback.print_exc(file=sys.stderr)
            answer(False, tr("Something went wrong. Please try again."))
        else:
            answer(True, value)
