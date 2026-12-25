"""Lyrics in another language: which one it is, what has to be fetched, and the engine itself."""

import gzip
import hashlib
import json

import pytest

from musify.translate import LIST, TARGETS, Translator, TranslatorError, language_of, target_for


@pytest.mark.parametrize(("language", "text"), [
    ("es", "La mañana entra por la ventana\nQuédate un poco más conmigo\nque la noche es larga y no tengo sueño"),
    ("fr", "Le matin entre par la fenêtre\nReste encore un peu avec moi\nla nuit est longue et je n'ai pas sommeil"),
    ("de", "Der Morgen kommt durchs Fenster\nBleib noch ein bisschen bei mir\ndie Nacht ist lang und ich bin nicht müde"),
    ("tr", "Sabah pencereden giriyor\nBiraz daha kal yanımda\ngece uzun ve benim uykum yok"),
    ("id", "Pagi datang lewat jendela\nTinggallah sebentar lagi denganku\nmalam masih panjang dan aku belum mengantuk"),
    ("ko", "아침이 창문으로 들어와\nbaby stay with me\n조금만 더 내 곁에 있어줘"),
    ("ja", "朝が窓から入ってくる\nもう少しそばにいて"),
    ("zh", "早晨从窗户进来\n再陪我一会儿\n我们还没说完这个梦"),
    ("zh_hant", "早晨從窗戶進來\n再陪我一會兒\n我們還沒說完這個夢"),
    ("bn", "সকাল আসে জানালা দিয়ে\nআরেকটু থাকো আমার পাশে"),
    ("hi", "सुबह खिड़की से आती है\nथोड़ी देर और मेरे पास रहो\nरात लंबी है और मुझे नींद नहीं"),
    ("ru", "Утро входит в окно\nПобудь ещё немного со мной\nночь длинна, и я не хочу спать"),
    ("uk", "Ранок заходить у вікно\nПобудь ще трохи зі мною\nніч довга, і я не хочу спати"),
    ("ar", "الصباح يدخل من النافذة\nابق معي قليلا بعد\nالليل طويل ولا أريد أن أنام"),
    ("el", "Το πρωί μπαίνει από το παράθυρο\nΜείνε λίγο ακόμα μαζί μου"),
    ("en", "Morning comes in through the window\nStay a little longer with me\nthe night is long and I can't sleep"),
    ("de", "Der Morgen kommt durchs Fenster\nStay a little longer with me\nBleib noch ein bisschen bei mir\nthe night is long and I can't sleep"),
])
def test_the_language_of_a_song(language, text):
    assert language_of(text) == language


@pytest.mark.parametrize("text", [
    "", "♪", "La la la\nna na na", "Ooh, ooh\nYeah, yeah",
    "Subah khidki se aati hai\nThodi der aur mere paas raho\nraat lambi hai aur mujhe neend nahi",  # Hindi in Latin letters
    "Shokal ashe janala diye\nArektu thako amar pashe\ntomake chhara ghum ashe na ar ami jani",  # and Bengali
])
def test_songs_that_nobody_could_translate(text):
    assert language_of(text) is None


@pytest.mark.parametrize(("name", "target"), [("de_AT.UTF-8", "de"), ("bn_BD", "bn"), ("pt_BR", "pt"), ("zh_CN.UTF-8", "zh"), ("zh_TW", "zh_hant"),
                                              ("zh_HK", "zh_hant"), ("nn_NO", "nb"), ("C", None), ("eo", None), ("en_GB", "en")])
def test_the_languages_of_the_desktop(name, target):
    assert target_for(name) == target


def test_every_target_has_a_name_that_browsers_know():
    assert "en" in TARGETS and "bn" in TARGETS and len(TARGETS) > 50
    assert all(code.replace("_hant", "").isalpha() for code in TARGETS)


# ---- models

def variant(pair, name, size, status="Release", **more):
    base = f"models/{pair}/{name}"
    names = more or {"vocab": "vocab.spm.gz"}
    return {"architecture": name, "releaseStatus": status, "files": {
        "model": {"path": f"{base}/model.bin.gz", "uncompressedSize": size, "uncompressedHash": hashlib.sha256(b"model " + pair.encode()).hexdigest()},
        "lexicalShortlist": {"path": f"{base}/lex.bin.gz"}, **{part: {"path": f"{base}/{file}"} for part, file in names.items()}}}


MODELS = {"baseUrl": "https://models.example", "models": {
    "ko-en": [variant("ko-en", "base", 900), variant("ko-en", "small", 500), variant("ko-en", "tiny", 100, status=None)],
    "en-bn": [variant("en-bn", "tiny", 100)],
    "en-ja": [variant("en-ja", "tiny", 100, srcVocab="srcvocab.spm.gz", trgVocab="trgvocab.spm.gz")],
}}


class Web:
    """A place with models. `size` and `read` are what the translator uses of the network."""

    def __init__(self):
        self.asked = []
        self.broken = False

    def size(self, address):
        self.asked.append(("size", address))
        return len(self.data(address))

    def read(self, address):
        self.asked.append(("read", address))
        if self.broken:
            raise OSError("no network")
        data = self.data(address)
        yield data[:5]
        yield data[5:]

    def data(self, address):
        if address == LIST:
            return json.dumps(MODELS).encode()
        pair, name, file = address.removeprefix("https://models.example/models/").split("/")
        return gzip.compress(f"{file.split('.')[0]} {pair}".encode(), mtime=0)


class Engine:
    def __init__(self):
        self.asked = []

    def __call__(self, models, lines):
        self.asked.append((models, lines))
        return [f"in other words: {line}" for line in lines]


def said(line):
    return f"in other words: {line}"


@pytest.fixture
def web():
    return Web()


@pytest.fixture
def engine():
    return Engine()


@pytest.fixture
def translator(tmp_path, web, engine):
    return Translator(tmp_path / "models", web, engine)


KOREAN = ["아침이 창문으로 들어와", "", "baby stay with me", "조금만 더 내 곁에 있어줘", "아침이 창문으로 들어와", "♪"]


def test_a_language_has_to_be_fetched_once(translator, web, engine):
    offer = translator.translate(KOREAN, "en")
    assert offer == {"from": "ko", "to": "en", "needs": sum(web.size(f"https://models.example/models/ko-en/small/{file}") for file in ("model.bin.gz", "lex.bin.gz", "vocab.spm.gz"))}
    assert not engine.asked and not [a for a in web.asked if a[0] == "read" and a[1] != LIST]
    done = []
    found = translator.translate(KOREAN, "en", fetch=True, progress=lambda got, of: done.append((got, of)))
    assert found["from"] == "ko" and found["lines"][0] == said(KOREAN[0])
    assert done[-1] == (offer["needs"], offer["needs"]) and len(done) > 2
    web.asked.clear()
    assert translator.translate(KOREAN, "en")["lines"] == found["lines"]
    assert not web.asked, "what is there needs no network"


def test_only_what_needs_it_is_translated(translator, engine):
    lines = translator.translate(KOREAN, "en", fetch=True)["lines"]
    assert lines == [said(KOREAN[0]), None, None, said(KOREAN[3]), said(KOREAN[0]), None]
    [(models, asked)] = engine.asked
    assert asked == [KOREAN[0], KOREAN[3]], "nothing twice, and nothing that is in that language already"
    assert [model["name"] for model in models] == ["ko-en"]


def test_a_translation_that_says_the_same_is_left_out(tmp_path, web):
    translator = Translator(tmp_path, web, lambda models, lines: ["A little more", "사랑해 "])
    assert translator.translate(["조금만 더", "사랑해"], "en", fetch=True)["lines"] == ["A little more", None]


def test_other_languages_go_by_way_of_english(translator, engine):
    found = translator.translate(KOREAN, "bn", fetch=True)
    assert found["to"] == "bn"
    [(models, asked)] = engine.asked
    assert [model["name"] for model in models] == ["ko-en", "en-bn"]
    assert "baby stay with me" in asked


def test_models_with_a_vocabulary_for_each_language(translator, engine):
    translator.translate(["Morning comes in through the window", "Stay a little longer with me tonight"], "ja", fetch=True)
    [([model], _lines)] = engine.asked
    assert [open(path, "rb").read() for path in model["vocabs"]] == [b"srcvocab en-ja", b"trgvocab en-ja"]
    assert open(model["model"], "rb").read() == b"model en-ja" and open(model["shortlist"], "rb").read() == b"lex en-ja"


def test_nothing_to_translate(translator, web):
    assert translator.translate(["Morning comes in through the window", "Stay a little longer with me"], "en") is None
    assert translator.translate(["♪", ""], "en") is None
    assert not web.asked
    assert translator.translate(["Sabah pencereden giriyor", "Biraz daha kal yanımda", "gece uzun ve benim uykum yok"], "en") is None, "nobody offers that"


def test_what_arrives_damaged_is_not_used(translator, web, monkeypatch):
    monkeypatch.setattr(web, "data", lambda address, data=web.data: data(address) if address == LIST else gzip.compress(b"something else"))
    with pytest.raises(TranslatorError, match="damaged"):
        translator.translate(KOREAN, "en", fetch=True)
    monkeypatch.undo()
    assert "needs" in translator.translate(KOREAN, "en"), "it can be tried again"


def test_without_a_network(translator, web):
    web.broken = True
    with pytest.raises(TranslatorError, match="Can't reach"):
        translator.translate(KOREAN, "en")


def test_the_room_they_take_and_making_room(translator):
    assert translator.room() == 0
    translator.translate(KOREAN, "en", fetch=True)
    assert translator.room() > 0
    translator.clear()
    assert translator.room() == 0 and "needs" in translator.translate(KOREAN, "en")


# ---- the engine

def test_the_engine_starts_on_this_computer():
    from musify.translate import run_engine
    assert run_engine([], []) == []


def test_a_file_that_is_no_model_does_no_harm(tmp_path):
    from musify.translate import run_engine
    junk = tmp_path / "junk"
    junk.write_bytes(b"this is no model" * 100)
    with pytest.raises(TranslatorError):
        run_engine([{"name": "xx-en", "model": str(junk), "shortlist": str(junk), "vocabs": [str(junk)]}], ["la mañana"])
