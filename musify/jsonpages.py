# SPDX-License-Identifier: MIT
"""Finding things in the large answers of YouTube, whose parts move around. They are looked for by name."""


def find_all(node, key):
    """Every value stored under `key`, anywhere below `node`, in document order."""
    if isinstance(node, dict):
        if key in node:
            yield node[key]
        for value in node.values():
            yield from find_all(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from find_all(value, key)


def find(node, key, default=None):
    return next(find_all(node, key), default)


def text_of(node):
    if not isinstance(node, dict):
        return ""
    if "runs" in node:
        return "".join(run.get("text", "") for run in node["runs"])
    return node.get("simpleText") or node.get("content") or ""
