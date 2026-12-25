# SPDX-License-Identifier: MIT
"""What the grey lines of YouTube Music say, such as "Song • Ann Example • 4:22 • 1.2M plays", in every language that Musify speaks.

Links tell the most, as they lead to somebody or to an album. The rest is known by its words. Whatever isn't known is left out.
"""

import datetime
import functools
import re
import unicodedata

from .jsonpages import find
from .words import spoken

SEPARATOR = " • "
PEOPLE = ("ARTIST", "USER_CHANNEL", "PODCAST_SHOW_DETAIL_PAGE")

ALBUM_KINDS = {
    "Album": ["Album", "Álbum", "Albüm", "Альбом", "앨범", "アルバム", "专辑", "專輯", "Đĩa nhạc", "อัลบั้ม", "एल्बम", "آلبوم", "אלבום"],
    "Single": ["Single", "Singolo", "Singel", "Singiel", "Сингл", "싱글", "シングル", "单曲", "單曲", "Đĩa đơn", "ซิงเกิล", "सिंगल", "تک آهنگ", "סינגל"],
    "EP": ["EP", "Đĩa nhạc mở rộng (EP)", "迷你专辑", "ईपी", "پخش فوقالعاده"],
}
OTHER_KINDS = [
    "Song", "Titel", "Titre", "Brano", "Canción", "Música", "Låt", "Utwór", "Композиция", "Şarkı", "노래", "曲", "歌曲", "Bài hát", "Lagu", "เพลง", "गाना", "ترانه", "שיר",
    "Video", "Vidéo", "Vídeo", "Film", "Видео", "동영상", "動画", "视频", "影片", "วิดีโอ", "वीडियो", "ویدیو", "סרטון",
    "Artist", "Künstler", "Artiste", "Artista", "Wykonawca", "Исполнитель", "Sanatçı", "아티스트", "アーティスト", "音乐人", "藝人", "歌手", "Nghệ sĩ", "Artis", "ศิลปิน", "कलाकार", "هنرمند", "אומן/ית",
    "Playlist", "Lista de reproducción", "Spellista", "Playlista", "Плейлист", "Oynatma listesi", "재생목록", "プレイリスト", "播放列表", "播放清單", "Danh sách phát", "เพลย์ลิสต์", "प्लेलिस्ट",
    "فهرست پخش", "פלייליסט",
    "Episode", "Folge", "Épisode", "Puntata", "Episodio", "Episódio", "Avsnitt", "Odcinek", "Выпуск", "Bölüm", "에피소드", "エピソード", "分集", "單集", "Tập podcast", "ตอน", "एपिसोड", "قسمت", "פרק",
    "Podcast", "Pódcast", "Podd", "Подкаст", "팟캐스트", "ポッドキャスト", "播客", "พอดแคสต์", "पॉडकास्ट", "پادکست", "פודקאסט",
    "Profile", "Profil", "Profilo", "Perfil", "Профиль", "프로필", "プロフィール", "个人资料", "個人檔案", "個人資料", "Hồ sơ", "โปรไฟล์", "प्रोफ़ाइल", "نمایه", "פרופיל",
    "Chart", "Charts", "Lista", "Liste", "Чарт", "차트", "チャート", "排行榜", "Tangga lagu", "ชาร์ต", "فهرست", "מצעד",
]
SONGS = re.compile(
    r"\b(songs?|tracks?|titel|titres?|bran[oi]|canci(ón|ones)|músicas?|låt(ar)?|utw(ór|ory|orów)|трек(а|ов)?|şarkı|lagu)\b|곡|曲|首歌|bài hát|เพลง|गान[ाे]|ترانه|שיר", re.IGNORECASE)
TIMES = re.compile(  # how often something was played or looked at, and by how many
    r"\b(plays?|views?|audience|subscribers?|wiedergaben?|aufrufe?|zuschauer|abonnent(en)?|lectures?|vues?|auditeurs?|abonnés?|riproduzion[ei]|visualizzazion[ei]|iscritt[oi]|"
    r"ascoltator[ei]|reproducci(ón|ones)|visualizaci(ón|ones)|usuarios?|suscriptor(es)?|tocou|visualizaç(ão|ões)|inscritos?|ouvintes?|uppspelning(ar)?|visning(ar)?|lyssnare|"
    r"prenumerant(er)?|odtworze\w+|wyświetle\w+|odbior\w+|subskryb\w+|прослушивани\w+|просмотр\w*|слушател\w+|подписчик\w*|dinlenme|görüntüleme|kitle|abone|lượt (phát|xem)|"
    r"khán thính giả|người đăng ký|pemutaran|ditonton|audiens|pelanggan)\b|재생|조회|시청자|구독자|再生|視聴|登録者|播放|[观觀]看|收看|[听聽][众眾]|[观觀][众眾]|[订訂][阅閱]|เล่น|การดู|ผู้ชม|"
    r"ผู้ติดตาม|चलाया|व्यू|दर्शक|सदस्य|सब्सक्राइबर|پخش|بازدید|مخاطب|مشترک|הפעל|צפי|צופ|מנוי", re.IGNORECASE)
UNITS = {word: seconds for seconds, words in {
    3600: "hr hrs h std stunde stunden tim timme timmar ora ore hora horas heure heures godz godzina godziny godzin ч час часа часов sa saat 시간 時間 小时 小時 giờ tiếng jam j ชม ชั่วโมง "
          "घं घंटा घंटे ساعت שע שעה שעות",
    60: "min mins minute minutes minuten minuto minutos minuti minut minuta minuty minuter мин минута минуты минут dk dakika 분 分 分钟 分鐘 phút mnt menit นาที मि मिनट دقیقه דק דקה דקות",
    1: "sec secs s sek sekunden с сек sn saniye 초 秒 giây dtk detik วิ วินาที से सेकंड ثانیه שנ שניות",
}.items() for word in words.split()}

# A number, and what may stand for thousands or millions. In the East that is one letter, and what is counted follows right after it.
NUMBER = re.compile(r"(\d[\d.,\s]*\d|\d)( ?)([万億亿萬만억천千]|[^\s\d.,:॰׳]+[.॰]?)?")
COUNTERS = {"x", "vezes", "lượt", "بار", "बार", "ครั้ง", "次", "回", "회"}  # words for "times" that come after a number
SO_MANY_SONGS = re.compile(rf"\d[\d.,\s]*(?:{SONGS.pattern})\w*", re.IGNORECASE)
TOPIC = re.compile(r" - (Topic|Thema|Tema|Thème|Temat|Тема|Konu|トピック|주제|主题|主題|Chủ đề|Topik|หัวข้อ|विषय|عنوان|נושא)$")  # "Ann Example - Topic", the channel that YouTube makes for an artist

DAYS = {"s": 0, "m": 0, "h": 0, "d": 1, "w": 7, "mo": 30, "y": 365}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def plain(text):
    """Without the marks that nobody sees, with ordinary spaces and digits."""
    seen = "".join(letter for letter in unicodedata.normalize("NFC", text or "") if unicodedata.category(letter) != "Cf")
    return " ".join(re.sub(r"[^\D0-9]", lambda digit: str(unicodedata.digit(digit[0])), seen).split())


ALBUMS = {plain(word): kind for kind, words in ALBUM_KINDS.items() for word in words}
KINDS = {**{plain(word): word for word in OTHER_KINDS}, **ALBUMS}


# ---- the parts of a line

def page_type(endpoint):
    return find(endpoint, "pageType", "").replace("MUSIC_PAGE_TYPE_", "")


def split_groups(runs):
    """Splits a "Song • Artist & Artist • Album • 5:23" line at its bullets."""
    groups = [[]]
    for run in runs:
        if run.get("text", "").strip() == "•":
            groups.append([])
        else:
            groups[-1].append(run)
    return [group for group in groups if group]


def people_in(group):
    """The names in one part of a line. They take turns with commas, ampersands and words for "and"."""
    return [
        {"name": TOPIC.sub("", run["text"].strip()), "id": find(run, "browseId"), **({"channel": True} if page_type(run) == "USER_CHANNEL" else {})}
        for run in group[::2] if run.get("text", "").strip()
    ]


def without_kind(text):
    """'Playlist • Ann • 12 songs' without its first word."""
    first, separator, rest = text.partition(SEPARATOR)
    return rest if separator and plain(first) in KINDS else text


def read_line(runs):
    """Works out what each part of a grey line means. `topic` says that the artist's own channel is meant."""
    info = {"kind": None, "artists": [], "album": None, "duration": None, "year": None, "count": None, "published": None, "topic": False}
    groups = [(group, [page_type(run.get("navigationEndpoint", {})) for run in group]) for group in split_groups(runs)]
    known = any(kind in PEOPLE for _, kinds in groups for kind in kinds)  # then nobody is without a link
    for group, kinds in groups:
        text = "".join(run.get("text", "") for run in group).strip()
        if "ALBUM" in kinds:
            run = group[kinds.index("ALBUM")]
            info["album"] = {"name": run["text"], "id": find(run, "browseId")}
        elif any(kinds) or not _read_text(text, info):
            if not info["artists"] and (not known or any(kind in PEOPLE for kind in kinds)):
                info["artists"] = people_in(group)
                info["topic"] = any(TOPIC.search(run.get("text", "").strip()) for run in group)
    return info


def _read_text(text, info):
    """Whether a part without a link is something else than a name."""
    if info["kind"] is None and plain(text) in KINDS:
        info["kind"] = KINDS[plain(text)]
    elif parse_duration(text) is not None:
        info["duration"] = parse_duration(text)
    elif year := re.fullmatch(r"((?:19|20)\d{2})[年년]?", text):
        info["year"] = year[1]
    elif is_count(text):
        info["count"] = text
    elif day := parse_day(text):
        info["published"] = day
    else:
        return False
    return True


# ---- numbers

def is_count(text):
    """Whether it says how often something was played, or how many songs or listeners there are."""
    text = plain(text)
    return bool(re.search(r"\d", text) and TIMES.search(text) or SO_MANY_SONGS.fullmatch(text))


def only_number(text):
    """'1.2M' of '1.2M plays', and '120万' of '再生回数 120万 回'."""
    found = NUMBER.search(plain(text))
    if not found:
        return None
    number, space, word = found.groups()
    short = "" if not word or word in COUNTERS or TIMES.search(word) else space + word
    return (number + short).replace(" ", "\u00a0")


def how_many(text):
    """The number of songs in "1.2M views • 1,234 songs • 5 hours" or "Ann • 12 tracks"."""
    parts = [part for part in map(plain, (text or "").split("•")) if re.search(r"\d", part)]
    named = [part for part in parts if SONGS.search(part) and not TIMES.search(part)]
    others = [part for part in parts if not TIMES.search(part) and re.search(r"[^\W\d]", part)]
    said = next(iter(named or others), None)
    return int(re.sub(r"\D", "", re.search(r"\d[\d., ’']*", said)[0])) if said else None


def parse_duration(text):
    """'4:22' in seconds, or '4.22' as it is written in Indonesian."""
    if not re.fullmatch(r"\d{1,3}([:.]\d{2}){1,2}", text or ""):
        return None
    seconds = 0
    for part in re.split("[:.]", text):
        seconds = seconds * 60 + int(part)
    return seconds


def parse_length(text):
    """'1 hr 5 min' in seconds."""
    parts = re.findall(r"(\d+) ?([^\s\d.,॰׳]+)", plain(text).replace("שעתיים", "2 שעות"))
    return sum(int(number) * UNITS.get(unit.casefold(), 0) for number, unit in parts) or None


# ---- days

def today():
    return datetime.date.today()


def parse_day(text):
    """'4d ago', 'Dec 12' or 'Dec 12, 2024', in English or in the listener's language, in the form 2024-12-12. None if it isn't a day."""
    text = plain(text)
    if ago := re.fullmatch(r"(\d+)(s|m|h|d|w|mo|y) ago", text):
        return _back(int(ago[1]) * DAYS[ago[2]])
    if date := re.fullmatch(r"([A-Z][a-z]{2}) (\d{1,2})(?:, (\d{4}))?", text):
        return _day(date[3], MONTHS.index(date[1]) + 1 if date[1] in MONTHS else 0, date[2])
    if date := re.fullmatch(r"(?:(\d{4})[年년] ?)?(\d{1,2})[月월] ?(\d{1,2})[日일]", text) or re.fullmatch(r"(\d{4})[./-] ?(\d{1,2})[./-] ?(\d{1,2})\.?", text):
        return _day(date[1], date[2], date[3])
    if date := re.fullmatch(r"(\d{1,2})[./-] ?(\d{1,2})[./-] ?(\d{4})", text):
        return _day(date[3], date[2], date[1])
    if spoken()["code"] == "en" or not re.search(r"\d", text):
        return None
    if (ago := _without_number(text)) in _long_ago():
        return _back(_long_ago()[ago])
    date = re.fullmatch(r"(\d{1,2})[. ]+(?:de )?(\D.*?)(?:[,. ]+(?:de )?(\d{4})(?: ?г\.?)?)?", text)
    return _day(date[3], _month(date[2]), date[1]) if date else None


def _without_number(text):
    """Hebrew has words of its own for one and two days, and may add the number: "לפני יומיים (2)"."""
    return re.sub(r" \(\d\)$", "", text)


def _back(days):
    return (today() - datetime.timedelta(days=days)).isoformat()


def _day(year, month, day):
    """Without a year it was the last time that there was such a day."""
    try:
        date = datetime.date(int(year or today().year), int(month), int(day))
        return (date if year or date <= today() else date.replace(year=date.year - 1)).isoformat()
    except ValueError:
        return None


def _bare(name):
    return re.sub(r"[.॰׳']", "", plain(name)).casefold()


def _month(name):
    """Its number, by a name that may be shorter or longer than ours. 0 if it is none."""
    names, name = _months(), _bare(name)
    if name in names or name.removeprefix("ב") in names:
        return names.get(name) or names[name.removeprefix("ב")]
    alike = {month for known, month in names.items() if len(name) > 2 and (known.startswith(name) or name.startswith(known))}
    return alike.pop() if len(alike) == 1 else 0


def _by_language(make):
    """Made once for every language."""
    made = functools.lru_cache(make)
    return lambda: made(spoken()["code"])


@_by_language
def _months(code):
    import icu
    names = icu.DateFormatSymbols(icu.Locale(code))
    forms = [names.getMonths(use, width) for use in (names.FORMAT, names.STANDALONE) for width in (names.ABBREVIATED, names.WIDE)]
    return {_bare(name): number for form in forms for number, name in enumerate(form[:12], 1)}


@_by_language
def _long_ago(code):
    """What a language says for a number of hours, days, weeks … ago, with that number of days."""
    import icu
    unit, style, locale = icu.URelativeDateTimeUnit, icu.UDateRelativeDateTimeFormatterStyle, icu.Locale(code)
    units = {unit.SECOND: (0, 60), unit.MINUTE: (0, 60), unit.HOUR: (0, 24), unit.DAY: (1, 31), unit.WEEK: (7, 6), unit.MONTH: (30, 12), unit.YEAR: (365, 30)}
    said = {}
    for form in (style.LONG, style.SHORT, style.NARROW):
        write = icu.RelativeDateTimeFormatter(locale, icu.NumberFormat.createInstance(locale), form, icu.UDisplayContext.CAPITALIZATION_NONE)
        for which, (days, most) in units.items():
            for number in range(1, most):
                said.setdefault(_without_number(plain(write.formatNumeric(-float(number), which))), number * days)
    if code == "he":
        said["לפני יום אחד"] = 1  # as YouTube Music has it, and newer versions of ICU
    return said
