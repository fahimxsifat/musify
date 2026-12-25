# SPDX-License-Identifier: MIT
"""What YouTube's own page about a video tells besides the video: how often it was played, who took part in the song, which
part is replayed most, and what people write. The parts of its answers have no fixed place, so they are found by their names."""

import datetime
import re

from .jsonpages import find, find_all, text_of

SKIPPED = 5  # of a hundred parts of a song. Everybody hears its beginning, so that one says nothing
STANDS_OUT = 1.2  # times the average
BEFORE_THE_PEAK = 5  # seconds


def about(page):
    main, side = find(page, "videoPrimaryInfoRenderer") or {}, find(page, "videoSecondaryInfoRenderer") or {}
    liked = [re.search(r"along with ([\d,]+) other", button.get("accessibilityText") or "") for button in find_all(main, "buttonViewModel")]
    description = _words(side.get("attributedDescription") or side.get("description"))
    record = _record(description)
    return {
        "views": _number(text_of(find(main.get("viewCount"), "viewCount"))),
        "likes": next((_number(found[1]) for found in liked if found), None),
        "published": _day(text_of(main.get("dateText")), "%b %d, %Y", r"[A-Z][a-z]{2} \d{1,2}, \d{4}"),
        **{"released": None, "label": "", "rights": "", "credits": [], "description": description}, **record,
        **_replayed(page),
        "comments": next((_token(part) for part in find_all(page, "itemSectionRenderer") if part.get("sectionIdentifier") == "comment-item-section"), None),
    }


def _words(node):
    """What somebody wrote, without the room that they left between their lines."""
    return re.sub(r"\n\s*\n", "\n\n", "\n".join(text_of(node).splitlines())).strip()


def _number(text):
    digits = re.sub(r"\D", "", text or "")
    return int(digits) if digits else None


def _day(text, form, looks):
    found = re.search(looks, text)
    return datetime.datetime.strptime(found[0], form).date().isoformat() if found else None


def _token(node):
    ends = [find(end, "continuationCommand") or {} for end in find_all(node, "continuationItemRenderer")]
    return ends[-1].get("token") if ends else None


# ---- the text that a label sends with a song

def _record(text):
    """Its paragraphs are: who it is from, the song and its artists, the record, the rights, the day it came out, and who did what."""
    label = re.match(r"Provided to YouTube by (.+)", text)
    if not label:
        return {}
    paragraphs = [paragraph.splitlines() for paragraph in re.split(r"\n\s*\n", text)]
    lines = [line for paragraph in paragraphs[2:] for line in paragraph]
    done = next((paragraph for paragraph in paragraphs[3:] if all(re.match(r"[^:]+: .", line) for line in paragraph) and not paragraph[0].startswith(("Released on:", "℗"))), [])
    return {
        "label": label[1].strip(), "rights": next((line for line in lines if line.startswith("℗")), ""),
        "released": next((_day(line, "%Y-%m-%d", r"\d{4}-\d\d-\d\d") for line in lines if line.startswith("Released on:")), None),
        "credits": _credits(done, artists=paragraphs[1][0].split(" · ")[1:] if len(paragraphs) > 1 else []), "description": "",
    }


def _credits(lines, artists):
    """Everybody once, with all they did."""
    people = {}
    for line in lines:
        roles, _, names = line.partition(": ")
        for name in _names(names, artists):
            did = people.setdefault(name, [])
            did += [role for role in (" ".join(role.split()) for role in roles.split(",")) if role not in did]
    return [{"name": name, "roles": [role for role in did if role != "Associated Performer"] or ["Performer"]} for name, did in people.items()]


def _names(text, artists):
    """The names between the commas. An artist may have a comma in theirs."""
    whole = [artist for artist in artists if ", " in artist and artist in text]
    for i, artist in enumerate(whole):
        text = text.replace(artist, f"\0{i}")
    return [whole[int(name[1:])] if name.startswith("\0") else name for name in (name.strip() for name in text.split(", ")) if name]


# ---- the part that is replayed most

def _replayed(page):
    marks = next((marks for marks in find_all(page, "markersList") if marks.get("markerType") == "MARKER_TYPE_HEATMAP"), {}).get("markers") or []
    peaks = [round(float(mark["intensityScoreNormalized"]), 3) for mark in marks]
    rest = peaks[SKIPPED:]
    if not rest or max(rest) < STANDS_OUT * sum(rest) / len(rest):
        return {"peaks": peaks, "peak": None, "best": None}
    peak = SKIPPED + rest.index(max(rest))
    return {"peaks": peaks, "peak": peak, "best": max(0, int(marks[peak]["startMillis"]) / 1000 - BEFORE_THE_PEAK)}


# ---- what people write

def comments(page):
    written = {payload["key"]: payload for payload in find_all(page, "commentEntityPayload")}
    lists = [items for name in ("reloadContinuationItemsCommand", "appendContinuationItemsAction") for part in find_all(page, name) for items in [part.get("continuationItems") or []]]
    keys = [find(thread, "commentKey") for thread in find_all(lists, "commentThreadRenderer")]
    last = [item for items in lists for item in items if "continuationItemRenderer" in item]
    return {
        "count": _number(text_of(find(page, "countText"))), "next": _token(last),
        "items": [_comment(written[key]) for key in keys if key in written],
    }


def _comment(payload):
    said, author = payload.get("properties", {}), payload.get("author", {})
    return {
        "id": said.get("commentId"), "by": author.get("displayName", ""), "picture": author.get("avatarThumbnailUrl"),
        "text": _words(said.get("content")), "when": said.get("publishedTime", ""),
        "likes": payload.get("toolbar", {}).get("likeCountNotliked", "").strip(),
    }
