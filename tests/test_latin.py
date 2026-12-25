"""Lyrics in other scripts, written so that one can sing along."""

import shutil

import pytest

pytest.importorskip("icu")
from musify.latin import latin  # noqa: E402


def one(text):
    return latin([text])[0]


@pytest.mark.parametrize("written, said", [
    # the examples of the official rules for writing Korean in Latin letters
    ("구미", "gumi"), ("영동", "yeongdong"), ("백암", "baegam"), ("옥천", "okcheon"), ("합덕", "hapdeok"), ("호법", "hobeop"), ("월곶", "wolgot"),
    ("벚꽃", "beotkkot"), ("한밭", "hanbat"), ("구리", "guri"), ("설악", "seorak"), ("칠곡", "chilgok"), ("임실", "imsil"), ("울릉", "ulleung"),
    ("대관령", "daegwallyeong"), ("백마", "baengma"), ("종로", "jongno"), ("왕십리", "wangsimni"), ("별내", "byeollae"),
    ("신라", "silla"), ("해돋이", "haedoji"), ("같이", "gachi"), ("맞히다", "machida"), ("좋고", "joko"), ("놓다", "nota"), ("잡혀", "japyeo"),
    ("낳지", "nachi"), ("독립문", "dongnimmun"), ("압구정", "apgujeong"), ("낙동강", "nakdonggang"),
    # and what songs are made of
    ("사랑을 했다 우리가 만나", "sarangeul haetda uriga manna"), ("좋아해", "joahae"), ("없어", "eopseo"), ("합니다", "hamnida"), ("많이", "mani"),
    ("앉아", "anja"), ("읽어", "ilgeo"), ("잃어", "ireo"), ("않는", "anneun"),
])
def test_korean(written, said):
    assert one(written) == said


@pytest.mark.skipif(not shutil.which("mecab"), reason="needs mecab")
@pytest.mark.parametrize("written, said", [
    ("君の名は", "kimi no na wa"), ("夜に駆ける", "yoru ni kakeru"), ("沈むように溶けてゆくように", "shizumu you ni tokete yuku you ni"),
    ("東京の夜、愛してる", "toukyou no yoru, aishiteru"), ("二人だけの空が広がる", "futari dake no sora ga hirogaru"), ("さよならだけだった", "sayonara dake datta"),
    ("I love you 今日も", "I love you kyou mo"), ("空へ手を伸ばした", "sora e te o nobashita"), ("行かないで", "ikanaide"), ("知らなかった", "shiranakatta"),
    ("僕たちは", "bokutachi wa"), ("好きだよ", "suki da yo"), ("ちょっと待って！", "chotto matte!"), ("「さくら」", "\"sakura\""),
])
def test_japanese(written, said):
    assert one(written) == said


@pytest.mark.parametrize("written, said", [
    ("月亮代表我的心", "yuè liàng dài biǎo wǒ de xīn"), ("Я свободен, словно птица", "Ya svoboden, slovno ptitsa"), ("Любовь моя, ещё", "Lyubov moya, yeshcho"),
    ("Обійми мене", "Obiymy mene"), ("Љубав, човече", "Ljubav, čoveče"), ("σ' αγαπώ", "s' agapó"),
    ("तुम ही हो", "tum hi ho"), ("मेरे सपनों की रानी", "mere sapnon ki rani"), ("दिल की धड़कन", "dil ki dharkan"), ("चलो दोस्त", "chalo dost"),
    ("আমার সোনার বাংলা", "amar sonar bangla"), ("ভালোবাসি তোমায়", "bhalobasi tomay"), ("გაფრინდი", "gaprindi"),
])
def test_other_scripts(written, said):
    assert one(written) == said


def test_lines_that_are_in_latin_letters_need_nothing():
    assert latin(["Déjà vu", "", "123 – ♪", "사랑 baby"]) == [None, None, None, "sarang baby"]


def test_japanese_without_the_program_that_reads_it(monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert latin(["さくら", "東京", "baby"]) == ["sakura", None, None]


def test_scripts_that_leave_out_the_vowels_are_left_alone():
    assert latin(["حبيبي يا نور العين", "אני אוהב אותך", "รักเธอเสมอ"]) == [None, None, None]


@pytest.mark.skipif(not shutil.which("mecab"), reason="needs mecab")
def test_the_whole_song_tells_the_language_of_a_line():
    assert latin(["東京", "さくら"]) == ["toukyou", "sakura"]
    assert latin(["東京", "北京"]) == ["dōng jīng", "běi jīng"]
