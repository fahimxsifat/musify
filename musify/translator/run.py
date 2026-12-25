# SPDX-License-Identifier: MIT
"""Runs the translation engine once: {"models", "lines"} on its input, {"lines"} on its output.

The engine is a WebAssembly program, which can reach nothing but the data it is given.
"""

import base64
import json
import os
import pathlib
import sys

import gi

gi.require_version("JavaScriptCore", "6.0")
from gi.repository import JavaScriptCore  # noqa: E402

HERE = pathlib.Path(__file__).parent


class Engine:
    def __init__(self):
        self._context = JavaScriptCore.Context()

    def run(self, code):
        value = self._context.evaluate(code, -1)
        problem = self._context.get_exception()
        if problem:
            sys.exit(problem.report())
        return value

    def give(self, name, path):
        """Makes the bytes of a file known under a name."""
        data = base64.b64encode(pathlib.Path(path).read_bytes()).decode()
        self._context.set_value("given", JavaScriptCore.Value.new_string(self._context, data))
        self.run(f"var {name} = Uint8Array.fromBase64(given); given = null;")


def main():
    os.nice(5)  # the music goes first
    asked = json.load(sys.stdin)
    engine = Engine()
    engine.give("ENGINE", HERE / "engine.wasm")
    engine.run((HERE / "start.js").read_text(encoding="utf-8"))
    engine.run((HERE / "engine.js").read_text(encoding="utf-8"))
    for model in asked["models"]:
        engine.run("var vocabs = [];")
        for path in model["vocabs"]:
            engine.give("vocab", path)
            engine.run("vocabs.push(vocab);")
        engine.give("model", model["model"])
        engine.give("shortlist", model["shortlist"])
        engine.run("load(model, shortlist, vocabs);")
    said = engine.run(f"JSON.stringify(translate({json.dumps(asked['lines'])}))").to_string()
    json.dump({"lines": json.loads(said)}, sys.stdout)


main()
