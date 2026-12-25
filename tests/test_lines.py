"""What the grey lines of YouTube Music say, in every language that Musify speaks."""

import datetime

import pytest

from musify import lines, words
from musify.lines import how_many, is_count, only_number, parse_day, parse_duration, parse_length, read_line, without_kind
from musify.words import LANGUAGES, speak

TODAY = datetime.date(2026, 12, 24)

# As the site has it: album, single and EP; plays, views, listeners; songs; days; a day ago; lengths.
SAID = {
    "en": (("Album", "Single", "EP"), ("1.2M plays", "33M views", "83 views", "18.2M monthly audience", "1.2M subscribers"), "1,040 songs • 2 hours, 49 minutes",
           ("Dec 16", "Apr 2, 2025"), ("1d ago", "15h ago"), ("3 hr 16 min", "8 min 49 sec")),
    "de": (("Album", "Single", "EP"), ("1,2 Mio. Wiedergaben", "33 Mio. Aufrufe", "83 Aufrufe", "18,2 Mio. Zuschauer/Monat", "1,2 Mio. Abonnenten"),
           "1.040 Songs • 2 Stunden, 49 Minuten", ("16. Dez.", "02.04.2025"), ("vor 1 Tag", "vor 15 Std."), ("3 Std., 16 Min.", "8 Min., 49 Sek.")),
    "fr": (("Album", "Single", "EP"), ("1,2 M de lectures", "33 M de vues", "83 vues", "18,2 M auditeurs/mois", "120 k abonnés"),
           "1\u202f040 titres • 2 heures et 49 minutes", ("16 déc.", "2 avr. 2025"), ("il y a 1 j", "il y a 15 h"), ("3\u202fh 16 min", "8 min 49\u202fs")),
    "it": (("Album", "Singolo", "EP"), ("1,2 Mln riproduzioni", "33 Mln di visualizzazioni", "83 visualizzazioni", "18,2 Mln ascoltatori mensili", "120K iscritti"),
           "1040 brani • 2 ore e 49 minuti", ("16 dic", "2 apr 2025"), ("1 g fa", "15 h fa"), ("3 h 16 min", "8 min 49 s")),
    "es": (("Álbum", "Single", "EP"), ("1,2 M reproducciones", "33 M de visualizaciones", "83 visualizaciones", "18,2 M usuarios mensuales", "120 K suscriptores"),
           "1040 canciones • 2 horas y 49 minutos", ("16 dic", "2 abr 2025"), ("hace 1 d", "hace 15 h"), ("3 h 16 min", "8 min 49 s")),
    "pt": (("Álbum", "Single", "EP"), ("Tocou 1,2 mi vezes", "33 mi de visualizações", "83 visualizações", "18,2 mi ouvintes mensais", "120 mil inscritos"),
           "1.040 músicas • 2 horas e 49 minutos", ("16 de dez.", "2 de abr. de 2025"), ("há 1 dia", "há 15 h"), ("3 h 16 min", "8 min 49 s")),
    "sv": (("Album", "Singel", "EP"), ("1,2 mn uppspelningar", "33 mn visningar", "83 visningar", "18,2 mn lyssnare per månad", "120 tn prenumeranter"),
           "1 040 låtar • 2 timmar, 49 minuter", ("16 dec.", "2 apr. 2025"), ("för 1 d sedan", "för 15 tim sedan"), ("3 tim 16 min", "8 min 49 s")),
    "pl": (("Album", "Singiel", "EP"), ("1,2 mln odtworzeń", "33 mln wyświetleń", "83 wyświetlenia", "18,2 mln odbiorców miesięcznie", "120 tys. subskrybentów"),
           "1040 utworów • 2 godziny i 49 minut", ("16 gru", "2 kwi 2025"), ("1 dzień temu", "15 godz. temu"), ("3 godz. i 16 min", "8 min i 49 sek.")),
    "ru": (("Альбом", "Сингл", "EP"), ("1,2 млн прослушиваний", "33 млн просмотров", "83 просмотра", "18,2 млн слушателей в месяц", "120 тыс. подписчиков"),
           "1 040 треков • 2 часа 49 минут", ("16 дек.", "2 апр. 2025\u202fг."), ("1 дн. назад", "15 ч назад"), ("3 ч 16 мин", "8 мин 49 с")),
    "tr": (("Albüm", "Single", "EP"), ("1,2 Mn dinlenme", "33 Mn görüntüleme", "83 görüntüleme", "Aylık kitle: 18,2 Mn", "120 B abone"),
           "1.040 şarkı • 2 saat 49 dakika", ("16 Ara", "2 Nis 2025"), ("1 gün önce", "15 sa. önce"), ("3 sa. 16 dk.", "8 dk. 49 sn.")),
    "ko": (("앨범", "싱글", "EP"), ("120만회 재생", "조회수 3300만회", "조회수 83회", "월간 시청자 1820만명", "구독자 12만명"),
           "1,040곡 • 2시간 49분", ("12월 16일", "2025. 4. 2."), ("1일 전", "15시간 전"), ("3시간 16분", "8분 49초")),
    "ja": (("アルバム", "シングル", "EP"), ("再生回数 120万 回", "3300万回視聴", "83回視聴", "月間視聴者数: 1820万 人", "チャンネル登録者数 12万人"),
           "1,040 曲 • 2 時間 49 分", ("12月16日", "2025/04/02"), ("1 日前", "15 時間前"), ("3 時間 16 分", "8 分 49 秒")),
    "zh": (("专辑", "单曲", "迷你专辑"), ("播放次数：120万", "3300万次观看", "83次观看", "每月听众：1820万", "12万位订阅者"),
           "1,040 首歌曲 • 2小时49分钟", ("12月16日", "2025年4月2日"), ("1天前", "15小时前"), ("3小时16分钟", "8分钟49秒")),
    "zh-TW": (("專輯", "單曲", "EP"), ("播放次數：120萬", "觀看次數：3300萬次", "觀看次數：83次", "1820萬位每月觀眾", "12萬位訂閱者"),
              "1,040 首歌 • 2 小時 49 分鐘", ("12月16日", "2025年4月2日"), ("1 天前", "15 小時前"), ("3 小時 16 分鐘", "8 分鐘 49 秒")),
    "zh-HK": (("專輯", "單曲", "EP"), ("1.2M 次播放", "收看次數：33M 次", "收看次數：83 次", "每月 18.2M 位觀眾", "120K 位訂閱者"),
              "1,040 首歌曲 • 2 小時 49 分鐘", ("12月16日", "2025年4月2日"), ("1 日前", "15 小時前"), ("3 小時 16 分鐘", "8 分鐘 49 秒")),
    "vi": (("Đĩa nhạc", "Đĩa đơn", "Đĩa nhạc mở rộng (EP)"), ("1,2 Tr lượt phát", "33 Tr lượt xem", "83 lượt xem", "18,2 Tr khán thính giả/tháng", "120 N người đăng ký"),
           "1.040 bài hát • 2 tiếng, 49 phút", ("16 thg 12", "2 thg 4, 2025"), ("1 ngày trước", "15 giờ trước"), ("3 tiếng 16 phút", "8 phút 49 giây")),
    "id": (("Album", "Single", "EP"), ("1,2 jt pemutaran", "33 jt x ditonton", "83 x ditonton", "18,2 jt audiens bulanan", "120 rb subscriber"),
           "1.040 lagu • 2 jam, 49 menit", ("16 Des", "2 Apr 2025"), ("1 h lalu", "15 jam lalu"), ("3 j, 16 mnt", "8 mnt, 49 dtk")),
    "th": (("อัลบั้ม", "ซิงเกิล", "EP"), ("เล่น 1.2 ล้าน ครั้ง", "การดู 33 ล้าน ครั้ง", "การดู 83 ครั้ง", "มีผู้ชมรายเดือน 18.2 ล้าน คน", "ผู้ติดตาม 1.2 แสน คน"),
           "1,040 เพลง • 2 ชั่วโมง และ 49 นาที", ("16 ธ.ค.", "2 เม.ย. 2025"), ("1 วันที่แล้ว", "15 ชม. ที่แล้ว"), ("3 ชม. 16 นาที", "8 นาที 49 วิ")),
    "hi": (("एल्\u200dबम", "सिंगल", "ईपी"), ("12 लाख बार चलाया गया", "3.3 क॰ व्यू", "83 व्यू", "हर महीने 1.82 क॰ दर्शक", "1.2 लाख सदस्य"),
           "1,040 गाने • 2 घंटे और 49 मिनट", ("16 दिस॰", "2 अप्रैल 2025"), ("1 दिन पहले", "15 घं॰ पहले"), ("3 घं॰ 16 मि॰", "8 मि॰ 49 से॰")),
    "fa": (("آلبوم", "تک آهنگ", "پخش فوق\u200cالعاده"), ("1.2 میلیون بار پخش", "\u200f33 میلیون بازدید", "\u200f83 بازدید", "\u202b18.2 میلیون مخاطب ماهانه", "120 هزار مشترک"),
           "\u202b1,040 ترانه • 2 ساعت و 49 دقیقه", ("16 دسامبر", "2 آوریل 2025"), ("1 روز پیش", "15 ساعت پیش"), ("3 ساعت 16 دقیقه", "8 دقیقه 49 ثانیه")),
    "he": (("אלבום", "סינגל", "EP"), ("\u202b1.2M\u200f\u202c הפעלות", "\u202b33M\u200f\u202c צפיות", "\u202b83\u202c צפיות", "קהל של \u202b18.2M\u200f\u202c צופים בחודש", "\u200f\u202b120K\u200f\u202c\u200f \u200fמנויים\u200f"),
           "1,040 שירים • שעתיים, 49 דקות", ("16 בדצמ׳", "2 באפר׳ 2025"), ("לפני יום אחד (1)", "לפני 15 שע׳"), ("3 שע׳ 16 דק׳", "8 דק׳ 49 שנ׳")),
}
NUMBERS = {  # of the first of the counts above
    "en": "1.2M", "de": "1,2 Mio.", "fr": "1,2 M", "it": "1,2 Mln", "es": "1,2 M", "pt": "1,2 mi", "sv": "1,2 mn", "pl": "1,2 mln", "ru": "1,2 млн", "tr": "1,2 Mn", "ko": "120만",
    "ja": "120万", "zh": "120万", "zh-TW": "120萬", "zh-HK": "1.2M", "vi": "1,2 Tr", "id": "1,2 jt", "th": "1.2 ล้าน", "hi": "12 लाख", "fa": "1.2 میلیون", "he": "1.2M",
}
everywhere = pytest.mark.parametrize("code", SAID)


@pytest.fixture(autouse=True)
def in_december(monkeypatch):
    monkeypatch.setattr(lines, "today", lambda: TODAY)
    yield
    speak("en")


def text(said):
    return {"text": said}


def link(said, kind="ARTIST", page="UCann"):
    return {"text": said, "navigationEndpoint": {"browseEndpoint": {"browseId": page, "browseEndpointContextSupportedConfigs": {
        "browseEndpointContextMusicConfig": {"pageType": f"MUSIC_PAGE_TYPE_{kind}"}}}}}


def line(*groups):
    """The groups with a bullet between them. A group is one part or a list of parts."""
    runs = []
    for group in groups:
        parts = group if isinstance(group, list) else [group]
        runs += [text(" • ")] * bool(runs) + [text(part) if isinstance(part, str) else part for part in parts]
    return runs


def names(info):
    return [artist["name"] for artist in info["artists"]]


def test_every_language_of_the_app_is_here():
    assert set(SAID) == set(LANGUAGES)


@everywhere
def test_albums_singles_and_eps(code):
    speak(code)
    kinds = SAID[code][0]
    assert [read_line(line(kind, link("Ann Example"), "2025"))["kind"] for kind in kinds] == ["Album", "Single", "EP"]
    assert [without_kind(f"{kind} • Ann Example") for kind in kinds] == ["Ann Example"] * 3


@everywhere
def test_how_often_it_was_played(code):
    speak(code)
    for count in SAID[code][1]:
        assert is_count(count), count
        for groups in ((link("Ann Example"), count), ("Video", link("Ann Example"), count, "4:22"), (count,)):
            info = read_line(line(*groups))
            assert info["count"] == count and names(info) == ["Ann Example"][:len(groups) - 1]


@everywhere
def test_only_the_number_of_them(code):
    """For a column whose heading says what is counted."""
    speak(code)
    assert only_number(SAID[code][1][0]) == NUMBERS[code].replace(" ", "\u00a0")
    assert only_number(SAID[code][1][2]) == "83"


@pytest.mark.parametrize("said, number", [
    ("4\u00a0641\u00a0982 просмотра", "4\u00a0641\u00a0982"), ("Просмотров: 7\u00a0299\u00a0362\u00a0529", "7\u00a0299\u00a0362\u00a0529"), ("7.299.362.529x ditonton", "7.299.362.529"),
    ("1.1B plays", "1.1B"), ("1 play", "1"), ("54\u00a0M de vues", "54\u00a0M"), ("7,51\u00a0M d’abonnés", "7,51\u00a0M"), ("เล่น 1.1 พันล้าน ครั้ง", "1.1\u00a0พันล้าน"), ("3.2천회", "3.2천"), ("", None), (None, None),
])
def test_only_the_number_of_others(said, number):
    assert only_number(said) == number


@everywhere
def test_the_number_of_songs(code):
    speak(code)
    assert how_many(SAID[code][2]) == 1040
    assert how_many(f"{SAID[code][1][1]} • {SAID[code][2]}") == 1040, "after how often it was looked at"
    assert how_many("Ann Example • " + SAID[code][2].split(" • ")[0]) == 1040


@everywhere
def test_days(code):
    speak(code)
    assert [parse_day(day) for day in SAID[code][3]] == ["2026-12-16", "2025-04-02"]
    assert [parse_day(day) for day in SAID[code][4]] == ["2026-12-23", "2026-12-24"]
    for day in SAID[code][3] + SAID[code][4]:
        info = read_line(line("Podcast", day, link("Night Talk", "PODCAST_SHOW_DETAIL_PAGE", "MPSPnight")))
        assert info["published"] and names(info) == ["Night Talk"], day
        assert read_line(line(SAID[code][1][2], day))["published"], day


@everywhere
def test_other_texts_are_no_days(code):
    speak(code)
    for other in (*SAID[code][1], *SAID[code][0], SAID[code][2].split(" • ")[0], "Ann Example", "blink-182", "The Jackson 5", "1999", "4:22", "May", ""):
        assert parse_day(other) is None, other


@everywhere
def test_lengths(code):
    speak(code)
    assert [parse_length(length) for length in SAID[code][5]] == [3 * 3600 + 16 * 60, 8 * 60 + 49]


@everywhere
def test_people_and_what_is_between_them(code):
    """The words between their names are different everywhere. But names and other words take turns."""
    speak(code)
    between = {"en": " & ", "ja": "、", "he": " ו-", "fa": "، "}.get(code, " xx ")
    assert names(read_line(line("Song", [link("Ann"), ", ", link("Ben"), between, link("Cleo")], "4:22"))) == ["Ann", "Ben", "Cleo"]
    assert names(read_line(line("Song", [link("Ann"), between, "Ben"], "4:22"))) == ["Ann", "Ben"], "not everybody has a page"
    assert names(read_line(line([ "Ann", ", ", "blink-182", between, "The Jackson 5"]))) == ["Ann", "blink-182", "The Jackson 5"]


def test_the_kind_is_nobody():
    """A word that Musify doesn't know, before somebody with a page."""
    info = read_line(line("Something new", link("Ann Example"), "2025"))
    assert names(info) == ["Ann Example"] and info["kind"] is None and info["year"] == "2025"
    assert names(read_line(line(link("Ann Example"), "Something new"))) == ["Ann Example"]


@pytest.mark.parametrize("said, year", [("2014", "2014"), ("2014年", "2014"), ("2014년", "2014"), ("1890", None), ("20145", None)])
def test_years(said, year):
    assert read_line(line(link("Ann Example"), said))["year"] == year


def test_an_album_has_a_page():
    info = read_line(line("Song", link("Ann"), link("1989 (Live)", "ALBUM", "MPREb_x"), "4:22"))
    assert info["album"] == {"name": "1989 (Live)", "id": "MPREb_x"} and names(info) == ["Ann"] and info["duration"] == 262


@pytest.mark.parametrize("said, seconds", [("4:22", 262), ("4.22", 262), ("1:02:03", 3723), ("1.02.03", 3723), ("4.2", None), ("1.2M plays", None), ("", None), (None, None)])
def test_durations(said, seconds):
    """In Indonesian they have a point."""
    assert parse_duration(said) == seconds


def test_what_only_looks_like_a_count():
    assert not is_count("The Views") and not is_count("1989") and not is_count("Blackout 2")
    assert not is_count("Song 2") and not is_count("The Swamp Song (Version 1 - Remastered)") and is_count("41 songs")


@pytest.mark.parametrize("word", ["Topic", "Thema", "หัวข้อ", "عنوان", "主題"])
def test_the_channel_that_youtube_makes_for_an_artist(word):
    """In some languages its name comes with the word for that."""
    info = read_line(line(link(f"Ann Example - {word}"), "1.2M plays"))
    assert names(info) == ["Ann Example"] and info["topic"]
    info = read_line(line(link("Ann - Example"), link("Ben"), "1.2M plays"))
    assert names(info) == ["Ann - Example"] and not info["topic"]


@pytest.mark.parametrize("said, many", [("Ann • 12 tracks", 12), ("1.2M views • 102 songs • 5+ hours", 102), ("Ann", None), ("", None), (None, None), ("Playlist • 2026", None)])
def test_songs_in_english(said, many):
    assert how_many(said) == many


def test_songs_in_a_word_that_is_not_known():
    speak("de")
    assert how_many("Ann • 12 Stücke") == 12 and how_many("12 Stücke • 40 Minuten") == 12


@pytest.mark.parametrize("day, found", [
    ("5s ago", "2026-12-24"), ("59m ago", "2026-12-24"), ("4d ago", "2026-12-20"), ("2w ago", "2026-12-10"), ("1y ago", "2025-12-24"), ("Dec 24", "2026-12-24"), ("Dec 25", "2025-12-25"),
    ("Feb 30", None), ("Feb 29", None), ("Feb 29, 2024", "2024-02-29"), ("Ann Example", None), ("", None),
])
def test_days_in_english(day, found):
    assert parse_day(day) == found


def test_hebrew_has_words_for_one_and_two_hours():
    speak("he")
    assert [parse_length(length) for length in ("1 שעה 3 דק׳", "שעתיים 9 דק׳", "28 דק׳")] == [63 * 60, 129 * 60, 28 * 60]


@pytest.mark.parametrize("said, day", [
    ("לפני שעה (1)", "2026-12-24"), ("לפני שעתיים (2)", "2026-12-24"), ("לפני יום אחד (1)", "2026-12-23"), ("לפני יומיים (2)", "2026-12-22"), ("לפני 3 ימים", "2026-12-21"), ("לפני שבוע (1)", "2026-12-17"),
    ("לפני שבועיים (2)", "2026-12-10"),
])
def test_hebrew_has_words_for_one_and_two_days(said, day):
    """Followed by the number. Older versions of ICU don't have that."""
    speak("he")
    assert parse_day(said) == day


def test_english_is_understood_everywhere():
    """Some answers are asked for in English."""
    speak("ja")
    assert parse_day("Dec 16") == "2026-12-16" and parse_length("1 hr 5 min") == 3900 and words.spoken()["code"] == "ja"
