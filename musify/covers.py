# SPDX-License-Identifier: MIT
"""Covers as files. The desktop's media controls and notifications can only show files."""

import hashlib
import os
import pathlib
import tempfile

import requests

from . import web
from .ytmusic import sized_thumb

KEEP = 60  # files
SIZE = 512  # pixels
OWN = "musify-art://cover/"
KINDS = {b"\xff\xd8\xff": ".jpg", b"\x89PNG": ".png", b"RIFF": ".webp", b"GIF8": ".gif"}


def download(url):
    answer = web.Session().get(url, timeout=(5, 15))
    answer.raise_for_status()
    return answer.content


class CoverFiles:
    """`local_cover(song id)` gives the picture inside a music file as (bytes, type), or None."""

    def __init__(self, folder, local_cover, fetch=download):
        self._folder = pathlib.Path(folder)
        self._local_cover = local_cover
        self._fetch = fetch

    def find(self, track):
        """The path of the song's cover, or None. It may have to be downloaded first."""
        address = track.get("thumb") or ""
        name = hashlib.sha256(address.encode()).hexdigest()[:24]
        for ending in KINDS.values():
            path = self._folder / (name + ending)
            if path.exists():
                os.utime(path)
                return path
        try:
            if address.startswith(OWN):
                song = address.removeprefix(OWN).partition("?")[0]
                picture = (self._local_cover(song) or (b"", ""))[0]
            else:
                picture = self._fetch(sized_thumb(address, SIZE)) if address.startswith("https://") else b""
            ending = next((e for start, e in KINDS.items() if picture.startswith(start)), None)
            return self._keep(name + ending, picture) if ending else None
        except (OSError, requests.RequestException):
            return None

    def _keep(self, name, picture):
        self._folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self._folder, delete=False) as file:
            file.write(picture)
        path = self._folder / name
        os.replace(file.name, path)
        for old in sorted(self._folder.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP:]:
            old.unlink(missing_ok=True)
        return path
