"""Find the rest of a TikTok mini-drama series from a single clip link.

TikTok publishes no API for "give me the other episodes of this series", so
this module stacks several best-effort strategies and degrades gracefully:

  1. oEmbed (public, no key needed) for the caption, creator and thumbnail.
  2. A scrape of the video page for TikTok's embedded rehydration JSON, which
     carries the clip's playlist id and usually a batch of sibling clips.
  3. The playlist ("mix") item list endpoint, when the clip belongs to one — on
     TikTok a mini-drama is nearly always posted as a playlist.
  4. A scrape of the creator's profile page for more clips by the same account.
  5. Caption parsing, to group the clips into one series and number them.

Steps 2-4 depend on TikTok serving a normal page rather than a bot check, which
is never guaranteed. Whatever comes back, the caller always gets a numbered
episode list with the gaps spelled out and ready-made search links for the
episodes we could not resolve, so the result is useful even when every network
strategy is blocked.
"""

import json
import re
import time
import unicodedata
from urllib.parse import quote_plus, urlparse

import requests

TIMEOUT = 12
# Every fetch here is best-effort, so cap the whole lookup well under the
# gunicorn worker timeout rather than letting slow pages stack up.
TOTAL_BUDGET_SECONDS = 45
MAX_ITEMS = 600
MAX_PLAYLIST_PAGES = 8
MAX_EPISODE_NUMBER = 2000

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

BROWSER_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
}

SHORT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com", "m.tiktok.com"}

VIDEO_URL_RE = re.compile(
    r"tiktok\.com/@([A-Za-z0-9_.\-]{1,40})/(?:video|photo)/(\d{6,25})"
)
URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"']+")


# --------------------------------------------------------------------------
# URL handling
# --------------------------------------------------------------------------

def extract_url(text):
    """Pull the first URL out of a pasted share blob (TikTok shares carry text)."""
    text = (text or "").strip()
    match = URL_IN_TEXT_RE.search(text)
    return match.group(0) if match else text


def _session(cookie=None):
    s = requests.Session()
    s.headers.update(BROWSER_HEADERS)
    if cookie:
        s.headers["Cookie"] = cookie
    return s


def resolve_link(url, sess):
    """Follow vm./vt. short links through to the real /@user/video/<id> URL."""
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    needs_resolve = host in SHORT_HOSTS or "/t/" in url
    if not needs_resolve:
        return url
    try:
        resp = sess.get(url, timeout=TIMEOUT, allow_redirects=True)
        return resp.url or url
    except requests.RequestException:
        return url


def parse_video_url(url):
    """Return {author, video_id, url} for a TikTok video link, or None."""
    match = VIDEO_URL_RE.search(url or "")
    if not match:
        return None
    author, video_id = match.group(1), match.group(2)
    return {
        "author": author,
        "video_id": video_id,
        "url": "https://www.tiktok.com/@%s/video/%s" % (author, video_id),
    }


# --------------------------------------------------------------------------
# Caption parsing
# --------------------------------------------------------------------------

# Ordered most trustworthy first; the number in each pair is the confidence
# score, so a clear "EP 12" always beats a stray "#12".
EPISODE_PATTERNS = [
    (re.compile(r"(?i)\b(?:episode|epis|eps|ep)\s*\.?\s*[:#-]?\s*(\d{1,4})\b"), 5),
    (re.compile(r"(?i)\b(?:part|pt)\s*\.?\s*[:#-]?\s*(\d{1,4})\b"), 5),
    (re.compile(r"(?i)\bchapter\s*\.?\s*[:#-]?\s*(\d{1,4})\b"), 5),
    (re.compile(r"第\s*(\d{1,4})\s*[集话話]"), 5),
    (re.compile(r"(?i)\b(\d{1,4})\s*(?:of|/)\s*(\d{1,4})\b"), 4),
    (re.compile(r"(?i)\[\s*(?:ep|part)?\s*(\d{1,4})\s*\]"), 3),
    (re.compile(r"(?i)\bE(\d{1,3})\b"), 2),
    (re.compile(r"(?:^|\s)#(\d{1,3})(?:\s|$)"), 1),
]

# Words that are never part of a drama's name, so they get stripped out of a
# caption before what is left is treated as the title.
FILLER_WORDS = {
    "fyp", "fy", "foryou", "foryoupage", "foryourpage", "viral", "viralvideo",
    "trending", "trend", "tiktok", "capcut", "edit", "shortdrama", "shortdramas",
    "shortfilm", "shortmovie", "short", "shorts", "drama", "dramas", "dramatiktok",
    "chinesedrama", "cdrama", "kdrama", "miniseries", "minidrama", "series",
    "fullepisode", "fullepisodes", "fullmovie", "fullvideo", "full", "episode",
    "episodes", "ep", "eps", "part", "parts", "pt", "movie", "film", "watch",
    "watchtillend", "story", "storytime", "sub", "engsub", "english", "subtitles",
    "follow", "followme", "like", "share", "comment", "subscribe", "explore",
    "explorepage", "new", "latest", "hd", "free", "linkinbio", "playlist",
    "reelshort", "dramabox", "goodshort", "shortmax", "flextv", "netshort",
}

# Emoji and other pictographs, which show up constantly in mini-drama captions.
def _strip_symbols(text):
    return "".join(
        ch for ch in text
        if unicodedata.category(ch) not in ("So", "Sk", "Cf", "Cs")
    )


def parse_episode(caption):
    """Find the episode number in a caption.

    Returns (number, total, span, confidence). ``total`` is only set when the
    caption spells it out ("EP 3/24"); ``span`` is where the match sat, so the
    title parser can cut it back out.
    """
    caption = caption or ""
    best = (None, None, None, 0)
    for pattern, confidence in EPISODE_PATTERNS:
        if confidence <= best[3]:
            break
        match = pattern.search(caption)
        if not match:
            continue
        try:
            number = int(match.group(1))
        except (TypeError, ValueError):
            continue
        if not 0 < number <= MAX_EPISODE_NUMBER:
            continue
        total = None
        if pattern.groups >= 2 and match.group(2):
            try:
                candidate = int(match.group(2))
                if number <= candidate <= MAX_EPISODE_NUMBER:
                    total = candidate
            except (TypeError, ValueError):
                total = None
        best = (number, total, match.span(), confidence)
    return best


def parse_series_title(caption, span=None):
    """Best guess at the drama's name from a clip caption."""
    text = caption or ""
    if span:
        text = text[:span[0]] + " | " + text[span[1]:]
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"@[A-Za-z0-9_.]+", " ", text)
    text = re.sub(r"#\S+", " ", text)
    text = _strip_symbols(text)
    text = re.sub(r"[\"'“”‘’]", "", text)

    # Captions are usually "Title | ep 4 | watch till the end" style, so score
    # each chunk and keep the most title-looking one.
    chunks = [c.strip() for c in re.split(r"[|/\\•·—–\-~:;,\n\r\t]+", text)]
    best, best_score = "", -1
    for chunk in chunks:
        words = [w for w in re.split(r"\s+", chunk) if w]
        keep = [w for w in words if re.sub(r"[^A-Za-z0-9]", "", w).lower() not in FILLER_WORDS]
        keep = [w for w in keep if not re.fullmatch(r"[\W\d_]+", w)]
        cleaned = " ".join(keep).strip(" .!?-_")
        if len(cleaned) < 3:
            continue
        score = min(len(cleaned), 60) + (10 if len(keep) > 1 else 0)
        if score > best_score:
            best, best_score = cleaned, score
    return best


def series_key(title):
    """Loose comparison key so 'The CEO's Ex-Wife' == 'ceos ex wife'."""
    key = unicodedata.normalize("NFKD", title or "").lower()
    key = re.sub(r"[^a-z0-9一-鿿]+", "", key)
    if key.startswith("the"):
        key = key[3:]
    return key


def keys_match(a, b):
    if not a or not b:
        return False
    if a == b:
        return True
    # One caption often carries a longer version of the same name.
    if len(a) >= 8 and len(b) >= 8 and (a in b or b in a):
        return True
    return False


# --------------------------------------------------------------------------
# TikTok fetching
# --------------------------------------------------------------------------

REHYDRATION_RES = [
    re.compile(
        r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', re.S
    ),
    re.compile(r'<script id="SIGI_STATE"[^>]*>(.*?)</script>', re.S),
]


def fetch_oembed(url, sess):
    """Public, key-less endpoint: caption, creator, thumbnail, embed HTML."""
    try:
        resp = sess.get(
            "https://www.tiktok.com/oembed", params={"url": url}, timeout=TIMEOUT
        )
        if resp.status_code == 200:
            return resp.json()
    except (requests.RequestException, ValueError):
        pass
    return {}


def fetch_page_data(url, sess):
    """Return the JSON blobs TikTok embeds in a page, or [] if it blocked us."""
    blobs = []
    try:
        resp = sess.get(url, timeout=TIMEOUT)
        if resp.status_code != 200:
            return blobs
        html = resp.text
    except requests.RequestException:
        return blobs
    for pattern in REHYDRATION_RES:
        for raw in pattern.findall(html):
            try:
                blobs.append(json.loads(raw))
            except ValueError:
                continue
    return blobs


def collect_items(node, found=None, depth=0):
    """Walk a rehydration blob and pick out everything shaped like a video.

    Walking generically instead of following a fixed path keeps this working
    when TikTok reshuffles its JSON, and picks up the related-video and
    playlist lists that ride along on a video page.
    """
    if found is None:
        found = {}
    if depth > 12 or len(found) >= MAX_ITEMS:
        return found
    if isinstance(node, dict):
        vid = node.get("id")
        desc = node.get("desc")
        if (
            isinstance(vid, str)
            and vid.isdigit()
            and isinstance(desc, str)
            and node.get("author") is not None
        ):
            found.setdefault(vid, node)
        for value in node.values():
            collect_items(value, found, depth + 1)
    elif isinstance(node, list):
        for value in node:
            collect_items(value, found, depth + 1)
    return found


def find_mix_info(node, depth=0):
    """Locate the playlist (mix) name/id/count that a clip belongs to."""
    if depth > 12:
        return None
    if isinstance(node, dict):
        mix_id = node.get("mixId") or node.get("id")
        if node.get("mixName") and mix_id:
            return {
                "id": str(mix_id),
                "name": node.get("mixName"),
                "total": node.get("videoCount") or node.get("itemTotal") or 0,
            }
        for value in node.values():
            hit = find_mix_info(value, depth + 1)
            if hit:
                return hit
    elif isinstance(node, list):
        for value in node:
            hit = find_mix_info(value, depth + 1)
            if hit:
                return hit
    return None


def fetch_playlist_items(mix_id, sess, deadline=None):
    """Page through a TikTok playlist. Often blocked; failure is not fatal."""
    items, cursor = [], "0"
    for _ in range(MAX_PLAYLIST_PAGES):
        if deadline and time.monotonic() > deadline:
            break
        try:
            resp = sess.get(
                "https://www.tiktok.com/api/mix/item_list/",
                params={
                    "aid": "1988",
                    "app_language": "en",
                    "mixId": mix_id,
                    "count": "30",
                    "cursor": cursor,
                },
                headers={"Referer": "https://www.tiktok.com/"},
                timeout=TIMEOUT,
            )
            data = resp.json()
        except (requests.RequestException, ValueError):
            break
        if not isinstance(data, dict):
            break
        batch = data.get("itemList") or []
        if not batch:
            break
        items.extend(batch)
        if not data.get("hasMore") or len(items) >= MAX_ITEMS:
            break
        cursor = str(data.get("cursor") or "")
        if not cursor:
            break
    return items


def item_to_clip(item, order=None):
    """Flatten a TikTok item struct into the shape the UI consumes."""
    author = item.get("author")
    if isinstance(author, dict):
        handle = author.get("uniqueId") or ""
        nickname = author.get("nickname") or handle
    else:
        handle = author or ""
        nickname = item.get("nickname") or handle
    video = item.get("video") if isinstance(item.get("video"), dict) else {}
    thumb = (
        video.get("cover")
        or video.get("originCover")
        or video.get("dynamicCover")
        or ""
    )
    music = item.get("music") if isinstance(item.get("music"), dict) else {}
    vid = str(item.get("id") or "")
    return {
        "video_id": vid,
        "author": handle,
        "author_name": nickname,
        "caption": item.get("desc") or "",
        "thumbnail": thumb,
        "music_title": music.get("title") or "",
        "playlist_id": str(item.get("playlistId") or "") or None,
        "created_at": item.get("createTime"),
        "order": order,
        "url": "https://www.tiktok.com/@%s/video/%s" % (handle, vid) if handle and vid else "",
    }


# --------------------------------------------------------------------------
# Search links (the fallback that always works)
# --------------------------------------------------------------------------

def _google(query):
    return "https://www.google.com/search?q=" + quote_plus(query)


def episode_search_links(title, author, number):
    """Where to go hunting for one specific missing episode."""
    label = "%s ep %s" % (title, number) if title else "ep %s" % number
    links = [
        {
            "label": "TikTok search",
            "url": "https://www.tiktok.com/search?q=" + quote_plus(label),
        },
        {
            "label": "Google (this creator)",
            "url": _google('site:tiktok.com/@%s "%s" %s' % (author, title, number))
            if author and title
            else _google("site:tiktok.com " + label),
        },
        {
            "label": "YouTube",
            "url": "https://www.youtube.com/results?search_query="
            + quote_plus("%s episode %s" % (title, number) if title else label),
        },
    ]
    return links


def full_series_links(title):
    """Mini-drama clips are usually cut from a paid short-drama app, so point
    at the places the complete series tends to live."""
    if not title:
        return []
    return [
        {"label": "All episodes (Google)", "url": _google('"%s" short drama all episodes' % title)},
        {"label": "TikTok playlist search", "url": "https://www.tiktok.com/search?q=" + quote_plus(title + " playlist")},
        {"label": "YouTube", "url": "https://www.youtube.com/results?search_query=" + quote_plus(title + " full episodes")},
        {"label": "ReelShort", "url": _google('"%s" ReelShort' % title)},
        {"label": "DramaBox", "url": _google('"%s" DramaBox' % title)},
        {"label": "GoodShort", "url": _google('"%s" GoodShort' % title)},
        {"label": "ShortMax", "url": _google('"%s" ShortMax' % title)},
    ]


def playlist_url(author, mix):
    if not (author and mix and mix.get("id")):
        return ""
    slug = re.sub(r"[^A-Za-z0-9]+", "-", mix.get("name") or "playlist").strip("-").lower()
    return "https://www.tiktok.com/@%s/playlist/%s-%s" % (author, slug or "playlist", mix["id"])


# --------------------------------------------------------------------------
# The main entry point
# --------------------------------------------------------------------------

# Which clip we trust when two of them claim the same episode number.
SOURCE_RANK = {"source": 4, "playlist": 3, "page": 2, "creator": 1}


def _clip_matches_series(clip, source_key, source_author, from_playlist):
    if from_playlist:
        return True
    number, _, span, _ = parse_episode(clip["caption"])
    if not number:
        return False
    if clip["author"] and source_author and clip["author"].lower() != source_author.lower():
        return False
    return keys_match(series_key(parse_series_title(clip["caption"], span)), source_key)


def find_series(raw_url, cookie=None, deep=True):
    """Resolve a single TikTok clip into the whole mini-drama around it."""
    warnings = []
    url = extract_url(raw_url)
    if not url:
        return {"error": "Paste a TikTok link first."}
    host = (urlparse(url).hostname or "").lower()
    if "tiktok.com" not in host:
        return {"error": "That doesn't look like a TikTok link."}

    sess = _session(cookie)
    deadline = time.monotonic() + TOTAL_BUDGET_SECONDS
    url = resolve_link(url, sess)
    parsed = parse_video_url(url)
    if not parsed:
        return {
            "error": "Couldn't read a video id out of that link. Use the "
                     "share link for a single video (it looks like "
                     "tiktok.com/@creator/video/123... or vt.tiktok.com/...)."
        }

    author = parsed["author"]
    video_id = parsed["video_id"]

    oembed = fetch_oembed(parsed["url"], sess)
    blobs = fetch_page_data(parsed["url"], sess) if deep else []
    if not blobs:
        warnings.append(
            "TikTok didn't hand over the page data for this clip (bot check or "
            "rate limit). Working from the caption alone — the search links below "
            "still get you to the rest."
        )

    page_items = {}
    mix = None
    for blob in blobs:
        collect_items(blob, page_items)
        mix = mix or find_mix_info(blob)

    source_item = page_items.get(video_id)
    source_clip = item_to_clip(source_item) if source_item else {
        "video_id": video_id,
        "author": author,
        "author_name": (oembed.get("author_name") or author),
        "caption": oembed.get("title") or "",
        "thumbnail": oembed.get("thumbnail_url") or "",
        "music_title": "",
        "playlist_id": None,
        "created_at": None,
        "order": None,
        "url": parsed["url"],
    }
    if not source_clip["caption"]:
        source_clip["caption"] = oembed.get("title") or ""
    if not source_clip["thumbnail"]:
        source_clip["thumbnail"] = oembed.get("thumbnail_url") or ""
    if oembed.get("author_name"):
        source_clip["author_name"] = oembed["author_name"]

    caption = source_clip["caption"]
    number, total_hint, span, confidence = parse_episode(caption)
    title = parse_series_title(caption, span)
    title_guessed = True
    if mix and mix.get("name"):
        mix_title = parse_series_title(mix["name"])
        # A playlist name is the creator's own label for the series, so it
        # beats anything scraped out of a single caption.
        if len(mix_title) >= 3:
            title, title_guessed = mix_title, False
    if not title:
        title = parse_series_title(source_clip.get("music_title") or "")
    if not title:
        title = source_clip.get("author_name") or author

    playlist_id = source_clip.get("playlist_id") or (mix or {}).get("id")

    candidates = {}
    for vid, item in page_items.items():
        candidates[vid] = (item_to_clip(item), "page")

    if playlist_id:
        for index, item in enumerate(fetch_playlist_items(playlist_id, sess, deadline)):
            clip = item_to_clip(item, order=index)
            if clip["video_id"]:
                candidates[clip["video_id"]] = (clip, "playlist")
    elif blobs:
        warnings.append(
            "This clip isn't in a TikTok playlist (or the playlist is hidden), "
            "so episodes have to be matched by caption."
        )

    source_key = series_key(title)
    matched = {
        vid: pair for vid, pair in candidates.items()
        if _clip_matches_series(pair[0], source_key, author, pair[1] == "playlist")
    }

    if deep and len(matched) < 2 and time.monotonic() < deadline:
        # Nothing useful on the video page — sweep the creator's profile, where
        # the other episodes were almost certainly posted.
        profile_blobs = fetch_page_data("https://www.tiktok.com/@%s" % author, sess)
        for blob in profile_blobs:
            for vid, item in collect_items(blob).items():
                if vid in candidates:
                    continue
                clip = item_to_clip(item)
                if _clip_matches_series(clip, source_key, author, False):
                    matched[vid] = (clip, "creator")

    episodes = {}
    for vid, (clip, origin) in matched.items():
        if vid == video_id:
            origin = "source"
        ep_number, ep_total, _, _ = parse_episode(clip["caption"])
        assumed = False
        if not ep_number and origin in ("playlist", "source") and clip.get("order") is not None:
            ep_number, assumed = clip["order"] + 1, True
        if not ep_number:
            continue
        if ep_total and not total_hint:
            total_hint = ep_total
        entry = {
            "number": ep_number,
            "url": clip["url"],
            "caption": clip["caption"],
            "thumbnail": clip["thumbnail"],
            "origin": origin,
            "assumed": assumed,
            "is_current": vid == video_id,
        }
        existing = episodes.get(ep_number)
        if not existing or SOURCE_RANK.get(origin, 0) > SOURCE_RANK.get(existing["origin"], 0):
            episodes[ep_number] = entry

    if number and number not in episodes:
        episodes[number] = {
            "number": number,
            "url": parsed["url"],
            "caption": caption,
            "thumbnail": source_clip["thumbnail"],
            "origin": "source",
            "assumed": False,
            "is_current": True,
        }

    found_numbers = sorted(episodes)
    total = max(
        [total_hint or 0]
        + [(mix or {}).get("total") or 0]
        + ([found_numbers[-1]] if found_numbers else [0])
        + ([number or 0])
    )
    total = min(total, MAX_EPISODE_NUMBER)
    missing = [n for n in range(1, total + 1) if n not in episodes][:200]

    episode_list = [episodes[n] for n in found_numbers]
    for entry in episode_list:
        if not entry["url"]:
            entry["search"] = episode_search_links(title, author, entry["number"])

    return {
        "source": {
            "url": parsed["url"],
            "video_id": video_id,
            "author": author,
            "author_name": source_clip.get("author_name") or author,
            "author_url": "https://www.tiktok.com/@%s" % author,
            "caption": caption,
            "thumbnail": source_clip.get("thumbnail") or "",
            "episode": number,
            "episode_confidence": confidence,
        },
        "series": {
            "title": title,
            "title_guessed": title_guessed,
            "key": source_key,
            "total": total or None,
            "total_known": bool(total_hint or (mix or {}).get("total")),
            "playlist_id": playlist_id,
            "playlist_name": (mix or {}).get("name") or "",
            "playlist_url": playlist_url(author, mix),
        },
        "episodes": episode_list,
        "missing": missing,
        "missing_links": {
            str(n): episode_search_links(title, author, n) for n in missing[:60]
        },
        "series_links": full_series_links(title),
        "warnings": warnings,
    }
