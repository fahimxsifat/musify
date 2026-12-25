"""What kind of music somebody plays, as MusicBrainz has it."""

import pytest

from musify.genres import Genres
from musify.library import Library
from musify.listens import Later


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path / "library.db")


@pytest.fixture
def genres(library, web):
    return Genres(library, ask=web, wait=lambda _seconds: None)


def artist(title, count=1, id=True):
    return {"type": "artist", "id": f"UC{title}" if id else None, "title": title, "count": count}


def known(name, score=100, **tags):
    return {"name": name, "score": score, "tags": [{"name": tag.replace("_", " "), "count": n} for tag, n in tags.items()]}


def found(*artists):
    return 200, {"artists": list(artists)}


def questions(web):
    return [more["params"]["query"] for _method, _address, more in web.asked]


def test_the_genres_that_most_people_name(web, genres):
    web.answers = [found(known("Daft Punk", french=8, electronic=42, vocoder=2, house=22, disco=4, french_house=20))]
    assert genres.of([artist("Daft Punk")]) == [
        {"name": "electronic", "share": 0.5}, {"name": "house", "share": 0.262}, {"name": "french house", "share": 0.238}]


def test_artists_count_as_often_as_they_were_played(web, genres):
    web.answers = [found(known("Miles Davis", jazz=9), known("Nina Simone", jazz=5, soul=5))]
    assert genres.of([artist("Nina Simone", 6), artist("Miles Davis", 2)]) == [{"name": "jazz", "share": 0.625}, {"name": "soul", "share": 0.375}]


def test_only_the_five_most_important_ones(web, genres):
    web.answers = [found(*(known(f"A{n}", **{genre: 1}) for n, genre in enumerate(["pop", "rock", "jazz", "soul", "funk", "folk"])))]
    told = genres.of([artist(f"A{n}", 10 - n) for n in range(6)])
    assert [genre["name"] for genre in told] == ["pop", "rock", "jazz", "soul", "funk"]
    assert told[0]["share"] == round(10 / 45, 3), "the others count as well"


def test_everybody_new_is_asked_about_in_one_question(web, genres):
    genres.of([artist('Guns "N\\" Roses'), artist("Ann")])
    [(method, address, more)] = web.asked
    assert (method, address) == ("GET", "https://musicbrainz.org/ws/2/artist")
    assert more == {"params": {"query": '"Guns N Roses" OR "Ann"', "fmt": "json", "limit": 100}}
    genres.of([artist("Ann"), artist("Ben")])
    assert questions(web)[1:] == ['"Ben"']


def test_so_many_answers_that_somebody_is_missing(web, genres):
    """The famous ones have many others with nearly the same name."""
    web.answers = [(200, {"count": 2650, "artists": [known("Queen", rock=9)]}), found(known("Ann", pop=1))]
    assert genres.of([artist("Queen"), artist("Ann")]) == [{"name": "pop", "share": 0.5}, {"name": "rock", "share": 0.5}]
    assert questions(web) == ['"Queen" OR "Ann"', '"Ann"']


def test_somebody_who_is_missing_twice(web, genres):
    web.answers = [(200, {"count": 2650, "artists": [known("Queen", rock=9)]}), (200, {"count": 900, "artists": [known("Anna", pop=1)]})]
    for _ in range(2):
        assert genres.of([artist("Queen"), artist("Ann")]) == [{"name": "rock", "share": 1}]
    assert len(web.asked) == 2


@pytest.mark.parametrize("answer", [
    found(), found(known("Somebody else", rock=5)), found(known("Ann")), found(known("Ann", seen_live=5)), found(known("Ann", rock=0)),
    (200, {}), (400, {"error": "what?"}),
])
def test_somebody_who_is_not_known_there(web, genres, answer):
    web.answers = [answer]
    assert genres.of([artist("Ann")]) == []
    assert genres.of([artist("Ann")]) == [] and len(web.asked) == 1, "it isn't asked again and again"


def test_spelling_does_not_matter(web, genres):
    web.answers = [found(known("Beyonce", pop=1))]
    assert genres.of([artist("BEYONCÉ")]) == [{"name": "pop", "share": 1}]


def test_names_in_other_scripts(web, genres):
    web.answers = [found({**known("米津玄師", j_pop=3, **{"j-pop": 3}), "aliases": [{"name": "Kenshi Yonezu"}]})]
    assert genres.of([artist("Kenshi Yonezu")]) == [{"name": "j-pop", "share": 1}]


def test_the_same_name_twice(web, genres):
    """More people have something to say about the one who is better known."""
    web.answers = [found(known("Drake", folk=1), known("Drake", score=80, hip_hop=22))]
    assert genres.of([artist("Drake")]) == [{"name": "hip hop", "share": 1}]


def test_what_is_known_is_not_asked_again(web, library, genres):
    web.answers = [found(known("Daft Punk", house=5))]
    first = genres.of([artist("Daft Punk")])
    assert Genres(library, ask=web).of([artist("Daft Punk")]) == first and len(web.asked) == 1


def test_who_was_not_known_is_looked_for_again_a_month_later(web, tmp_path):
    now = [1_800_000_000]
    genres = Genres(Library(tmp_path / "other.db", clock=lambda: now[0]), ask=web, wait=lambda _seconds: None)
    web.answers = [found(), found(known("Ann", pop=1))]
    assert genres.of([artist("Ann")]) == []
    now[0] += 31 * 86400
    assert genres.of([artist("Ann")]) == [{"name": "pop", "share": 1}]
    now[0] += 31 * 86400
    genres.of([artist("Ann")])
    assert len(web.asked) == 2, "what is known stays"


def test_a_server_that_is_busy(web, library):
    """It says so rather often. So it is asked again, after a little more time each time, and then left alone."""
    waited = []
    genres = Genres(library, ask=web, wait=waited.append)
    web.answers = [(503, {"error": "busy"}), (429, {}), (503, {}), found(known("Ann", pop=1))]
    assert genres.of([artist("Ann")]) == [{"name": "pop", "share": 1}]
    assert len(waited) == 3 and waited == sorted(waited)
    web.answers = [(503, {})] * 20
    assert genres.of([artist("Ann"), artist("Ben")]) == [{"name": "pop", "share": 1}], "what is known is shown"
    assert 12 <= len(web.answers) <= 15 and sum(waited) < 20
    web.answers = [found(known("Ben", jazz=1))]
    assert len(genres.of([artist("Ann"), artist("Ben")])) == 2, "at the next visit"


def test_without_a_connection(web, genres):
    web.usual = Later()
    assert genres.of([artist("Ann"), artist("Ben")]) == []
    assert len(web.asked) == 1


def test_it_is_asked_slowly(web, library):
    """MusicBrainz wants at most one question a second."""
    waited = []
    genres = Genres(library, ask=web, wait=waited.append)
    for name in ("Ann", "Ben", "Cleo", "Ann"):
        genres.of([artist(name)])
    assert len(waited) == 2 and all(1 < seconds <= 1.1 for seconds in waited)


def test_the_list_of_genres():
    assert {"pop", "rock", "hip hop", "k-pop", "filmi", "modern classical"} <= Genres.KNOWN and "french" not in Genres.KNOWN
