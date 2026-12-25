# SPDX-License-Identifier: MIT
"""TVs are found in a real network, with everything between two computers that the other tests leave out. See run.sh."""

import os

import pytest

from musify.nearby import Nearby

pytestmark = pytest.mark.skipif(os.environ.get("THROWAWAY") != "yes", reason="only for a container that is thrown away afterwards")

DIAL, CAST = "dial:0d1a1000-0000-4000-8000-000000000001", "cast:0ca50000000000000000000000000001"


class Lounge:
    """YouTube, which knows the screen as soon as it is open."""

    def who_shows(self, code):
        return None

    def ready(self, tvs):
        return {tv["id"] for tv in tvs}


def test_tvs_in_the_network_are_found_and_opened():
    near = Nearby(Lounge())
    told = []
    near.tell = told.append
    assert near.look() == [{"devices": [DIAL, CAST], "name": "Attic TV", "id": "screen-9"}]
    assert len(told) == 2
    assert near.open([DIAL]) == {"id": "screen-9", "name": "Attic TV"}
    assert near.open([CAST]) == {"id": "screen-9", "name": "Attic, too"}
