// SPDX-License-Identifier: MIT
// Messages to the rest of the app. See bridge.py for the other end.

class Problem extends Error {} // says in plain words what went wrong

// What to tell the listener. A fault in this program has no words for them.
const explain = (problem) => (problem instanceof Problem ? problem.message : tr('Something went wrong. Please try again.'));

function send(message) {
  return window.webkit.messageHandlers.musify.postMessage(JSON.stringify({ key: HANDED.key, ...message }))
    .then(JSON.parse, (problem) => { throw new Problem(problem?.message || String(problem)); });
}

// api.search('daft punk') runs Api.search, away from the window's own thread.
const api = new Proxy({}, { get: (_, name) => (...args) => send({ call: name, args }) });

// desk.open('https://…') asks the window for something.
const desk = new Proxy({}, { get: (_, name) => (...args) => send({ do: name, args }) });
