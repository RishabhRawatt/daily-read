#!/usr/bin/env python3
"""Day Read - builds a daily, e-ink friendly reading edition.

Outputs (in ./site):
  index.html     the edition (no JavaScript, big serif text, grayscale images)
  game.html      a Wordle-style daily word game
  dayread.epub   the same edition as an offline EPUB
  img/*.jpg      grayscale images

Every source is wrapped so one failing site never breaks the whole edition.
Edit the CONFIG block below to change feeds, counts, location, subreddits.
"""
import datetime as dt
import html
import io
import json
import os
import random
import re
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import feedparser
import requests
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageOps

# ----------------------------------------------------------------------------
# CONFIG - edit freely
# ----------------------------------------------------------------------------
TZ = ZoneInfo("Asia/Kolkata")
LOCATION = {"name": "Dehradun", "lat": 30.3165, "lon": 78.0322}
READ_WPM = 200  # words per minute used for the reading-time estimate
IMG_WIDTH = 700  # px, fits the 758px-wide Boox C69HD screen
FULLTEXT_WORDS = 650  # max words kept when pulling a full article
NASA_KEY = os.environ.get("NASA_API_KEY", "DEMO_KEY")

UA = "Mozilla/5.0 (compatible; DayRead/1.0; personal e-reader digest)"

GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}+when:1d&hl=en-IN&gl=IN&ceid=IN:en"

FEEDS = {
    "uttarakhand": (GOOGLE_NEWS.format(q="Uttarakhand+OR+Dehradun"), "Google News", 5),
    "india_hindu": ("https://www.thehindu.com/news/national/feeder/default.rss", "The Hindu", 4),
    "india_ie": ("https://indianexpress.com/section/india/feed/", "Indian Express", 3),
    "world_bbc": ("http://feeds.bbci.co.uk/news/world/rss.xml", "BBC World", 4),
    "tech_ars": ("https://feeds.arstechnica.com/arstechnica/index", "Ars Technica", 3),
    "tech_verge": ("https://www.theverge.com/rss/index.xml", "The Verge", 3),
    "tech_mit": ("https://www.technologyreview.com/feed/", "MIT Technology Review", 2),
    "quanta": ("https://www.quantamagazine.org/feed/", "Quanta Magazine", 2),
}

# (subreddit, label, how many posts)
SUBREDDITS = [
    ("etymology", "Word origins", 3),
    ("slatestarcodex", "Long thinking", 3),
    ("SideProject", "What people built", 3),
    ("InternetIsBeautiful", "Cool websites (open on phone or PC)", 3),
    ("HighStrangeness", "Strange corner (unverified)", 2),
]

HN_COUNT = 6
FULLTEXT_FROM = ["tech_mit", "tech_ars", "quanta"]  # feeds whose top item is pulled in full

PROMPTS = [
    "Write about a door you never opened.",
    "Describe your town as if you were a stranger arriving by night train.",
    "A letter from you to yourself, ten years from now, in exactly 100 words.",
    "Invent a machine that solves a tiny, everyday annoyance.",
    "Write a scene that takes place entirely inside a lift.",
    "Describe a sound you miss.",
    "What would a mountain say if it could speak for one minute?",
    "Rewrite a childhood memory from the point of view of an object in the room.",
    "Write the first paragraph of a book you wish existed.",
    "Describe a meal without naming any ingredient.",
    "Two strangers share an umbrella. Write what happens next.",
    "Invent a festival and describe its oldest tradition.",
    "Write about a skill you will never be good at, and why you love it anyway.",
    "A shop appears overnight on your street. What does it sell?",
    "Describe the colour blue to someone who has never seen it.",
    "Write a short story using only dialogue.",
    "What does the last page of your diary look like?",
    "Explain the internet to someone from 1850.",
    "Describe a map of a place that does not exist.",
    "Write about the quietest place you have ever been.",
]

# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
ROOT = Path(__file__).parent
SITE = ROOT / "site"
IMG_DIR = SITE / "img"
NOW = dt.datetime.now(TZ)
TODAY = NOW.date()
SEED = TODAY.toordinal()

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA, "Accept-Language": "en"})
FAILED = []  # names of sources that did not load


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get(url, **kw):
    kw.setdefault("timeout", 20)
    r = SESSION.get(url, **kw)
    r.raise_for_status()
    return r


def safe(name, fn, default=None):
    """Run fn(); on any error record it and return default."""
    try:
        res = fn()
        if res in (None, [], {}, ""):
            raise ValueError("empty result")
        return res
    except Exception as e:  # noqa: BLE001
        log(f"[skip] {name}: {type(e).__name__}: {e}")
        FAILED.append(name)
        return default if default is not None else []


def strip_html(s, limit=None):
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    if limit and len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0] + "…"
    return s


def words(s):
    return len((s or "").split())


def item(title, url="", source="", text="", full="", img="", meta="", alt=""):
    return {
        "title": strip_html(title),
        "url": url,
        "source": source,
        "text": text,
        "full": full,
        "img": img,
        "meta": meta,
        "alt": alt or strip_html(title),
    }


def fetch_feed(url):
    r = get(url)
    return feedparser.parse(r.content)


def fulltext(url):
    """Pull readable article text. Returns '' on any problem."""
    try:
        import trafilatura

        raw = get(url, timeout=25).text
        txt = trafilatura.extract(raw, include_comments=False, include_tables=False, favor_precision=True)
        if not txt:
            return ""
        paras, n = [], 0
        for p in txt.split("\n"):
            p = p.strip()
            if not p:
                continue
            w = words(p)
            if n + w > FULLTEXT_WORDS and paras:
                paras.append("…")
                break
            paras.append(p)
            n += w
        return "\n\n".join(paras)
    except Exception as e:  # noqa: BLE001
        log(f"[fulltext] {url}: {type(e).__name__}")
        return ""


def grey_image(src_bytes, name):
    """Save as grayscale, contrast-boosted JPEG sized for the screen."""
    im = Image.open(io.BytesIO(src_bytes))
    im = ImageOps.exif_transpose(im).convert("L")
    im = ImageOps.autocontrast(im, cutoff=1)
    if im.width > IMG_WIDTH:
        h = int(im.height * IMG_WIDTH / im.width)
        im = im.resize((IMG_WIDTH, h), Image.LANCZOS)
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    path = IMG_DIR / f"{name}.jpg"
    im.save(path, "JPEG", quality=72, optimize=True)
    return f"img/{name}.jpg"


def feed_items(key, n=None):
    url, source, count = FEEDS[key]
    feed = fetch_feed(url)
    out = []
    for e in feed.entries[: n or count]:
        link = e.get("link", "")
        title = e.get("title", "")
        text = strip_html(e.get("summary", ""), 320)
        if text.lower().startswith(strip_html(title).lower()[:40]):
            text = ""  # Google News repeats the title as the summary
        src = source
        if key == "uttarakhand" and e.get("source", {}).get("title"):
            src = e["source"]["title"]
            title = re.sub(r"\s+-\s+" + re.escape(src) + r"$", "", title)
        out.append(item(title, link, src, text))
    return out


# ----------------------------------------------------------------------------
# sources
# ----------------------------------------------------------------------------
def weather():
    u = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={LOCATION['lat']}&longitude={LOCATION['lon']}"
        "&current=temperature_2m,weather_code"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
        "&timezone=Asia%2FKolkata&forecast_days=1"
    )
    d = get(u).json()
    codes = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
             51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain",
             65: "Heavy rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Showers",
             81: "Showers", 82: "Heavy showers", 95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}
    c = d["current"]
    dd = d["daily"]
    return (
        f"{LOCATION['name']}: {codes.get(c['weather_code'], 'Weather')}, now {round(c['temperature_2m'])}°C "
        f"(high {round(dd['temperature_2m_max'][0])}° / low {round(dd['temperature_2m_min'][0])}°, "
        f"rain chance {dd['precipitation_probability_max'][0]}%)"
    )


def hacker_news():
    ids = get("https://hacker-news.firebaseio.com/v0/topstories.json").json()[: HN_COUNT + 6]
    out = []
    for i in ids:
        s = get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json").json()
        if not s or s.get("type") != "story" or s.get("dead"):
            continue
        url = s.get("url") or f"https://news.ycombinator.com/item?id={i}"
        host = re.sub(r"^www\.", "", re.sub(r"https?://", "", url).split("/")[0])
        out.append(item(s["title"], url, "Hacker News", f"{s.get('score', 0)} points · {s.get('descendants', 0)} comments · {host}"))
        if len(out) >= HN_COUNT:
            break
    return out


def wikipedia_feed():
    y, m, d = TODAY.year, TODAY.month, TODAY.day
    return get(f"https://en.wikipedia.org/api/rest_v1/feed/featured/{y}/{m:02d}/{d:02d}").json()


INVENT_RE = re.compile(r"invent|patent|first (?:successful|flight|human|public|commercial|telephone|working)|"
                       r"discover|unveil|launch|demonstrat|introduc|opens|founded|computer|telescope|satellite|vaccine|engine", re.I)


def wiki_sections(feed):
    """Return (featured article item, invention item, on-this-day items, world-news items)."""
    tfa = feed.get("tfa") or {}
    featured = None
    if tfa:
        img = ""
        thumb = (tfa.get("originalimage") or tfa.get("thumbnail") or {}).get("source")
        if thumb:
            try:
                img = grey_image(get(thumb).content, "wiki-featured")
            except Exception as e:  # noqa: BLE001
                log("[img] featured:", e)
        featured = item(
            tfa.get("normalizedtitle") or tfa.get("title", ""),
            tfa.get("content_urls", {}).get("desktop", {}).get("page", ""),
            "Wikipedia · Today's featured article",
            tfa.get("extract", ""),
            img=img,
        )
    otd = feed.get("onthisday") or []
    otd = sorted(otd, key=lambda e: e.get("year", 0))

    def mk(e):
        page = (e.get("pages") or [{}])[0]
        url = page.get("content_urls", {}).get("desktop", {}).get("page", "")
        return item(f"{e.get('year')}: {strip_html(e.get('text', ''))}", url, "Wikipedia · On this day",
                    strip_html(page.get("extract", ""), 280))

    inv = [e for e in otd if INVENT_RE.search(e.get("text", ""))]
    invention = mk(random.Random(SEED).choice(inv)) if inv else None
    if invention:
        invention["source"] = "Invention / discovery of the day"
    rest = [e for e in otd if not invention or e.get("text") not in invention["title"]]
    pick = random.Random(SEED + 1).sample(rest, min(3, len(rest)))
    pick.sort(key=lambda e: e.get("year", 0))
    news = []
    for n in (feed.get("news") or [])[:3]:
        story = strip_html(n.get("story", ""), 300)
        links = n.get("links") or []
        url = (links[0].get("content_urls", {}).get("desktop", {}).get("page", "")) if links else ""
        news.append(item(story, url, "Wikipedia · In the news"))
    return featured, invention, [mk(e) for e in pick], news


def fun_fact():
    d = get("https://uselessfacts.jsph.pl/api/v2/facts/today?language=en").json()
    return item(d["text"], d.get("source_url", ""), "Fun fact of the day")


def paper_pick():
    papers = get("https://huggingface.co/api/daily_papers").json()
    papers = sorted(papers, key=lambda p: p.get("paper", {}).get("upvotes", 0), reverse=True)
    p = papers[0]["paper"]
    return item(p["title"], f"https://arxiv.org/abs/{p['id']}", "Research paper of the day (via Hugging Face Daily Papers)",
                strip_html(p.get("summary", ""), 900), meta=f"{p.get('upvotes', 0)} upvotes")


def paper_pick_arxiv():
    feed = fetch_feed("http://export.arxiv.org/api/query?search_query=cat:cs.AI+OR+cat:cs.LG+OR+cat:cs.RO"
                      "&sortBy=submittedDate&sortOrder=descending&max_results=20")
    e = random.Random(SEED).choice(feed.entries)
    return item(e.title, e.link, "Research paper of the day (arXiv)", strip_html(e.summary, 900))


def reddit(sub, label, n):
    r = get(f"https://www.reddit.com/r/{sub}/top/.rss?t=day&limit=15", headers={"User-Agent": "DayRead/1.0 (personal digest)"})
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries:
        body = strip_html(e.get("content", [{}])[0].get("value", "") if e.get("content") else e.get("summary", ""))
        body = re.sub(r"submitted by /u/\S+.*$", "", body).replace("[link]", "").replace("[comments]", "").strip()
        out.append(item(e.title, e.link, f"r/{sub} · {label}", body[:300] + ("…" if len(body) > 300 else "")))
        if len(out) >= n:
            break
    time.sleep(2)  # be polite
    return out


def met_art():
    q = "https://collectionapi.metmuseum.org/public/collection/v1/search?isHighlight=true&hasImages=true&q=painting"
    ids = get(q).json().get("objectIDs") or []
    rnd = random.Random(SEED)
    rnd.shuffle(ids)
    for oid in ids[:12]:
        o = get(f"https://collectionapi.metmuseum.org/public/collection/v1/objects/{oid}").json()
        if o.get("isPublicDomain") and o.get("primaryImageSmall"):
            img = grey_image(get(o["primaryImageSmall"]).content, "art")
            bits = [o.get("artistDisplayName"), o.get("objectDate"), o.get("medium")]
            return item(o["title"], o.get("objectURL", ""), "Art of the day · The Met (public domain)",
                        " · ".join(b for b in bits if b), img=img, alt=o["title"])
    raise ValueError("no public-domain image found")


def nasa_apod():
    d = get(f"https://api.nasa.gov/planetary/apod?api_key={NASA_KEY}").json()
    if d.get("media_type") != "image":
        raise ValueError("APOD is not an image today")
    img = grey_image(get(d["url"]).content, "apod")
    return item(d["title"], "https://apod.nasa.gov/apod/astropix.html", "NASA Astronomy Picture of the Day",
                strip_html(d.get("explanation", ""), 700), img=img)


# ----------------------------------------------------------------------------
# assemble
# ----------------------------------------------------------------------------
def dedupe(items):
    seen, out = set(), []
    for it in items:
        k = re.sub(r"\W+", "", it["title"].lower())[:60]
        if k and k not in seen:
            seen.add(k)
            out.append(it)
    return out


def attach_fulltext(items):
    """Pull the full article for the first item that works."""
    for it in items[:2]:
        txt = fulltext(it["url"])
        if words(txt) > 120:
            it["full"] = txt
            return


def build_sections():
    S = []

    # India & Uttarakhand
    india = []
    for k in ("uttarakhand", "india_hindu", "india_ie"):
        india += safe(k, lambda k=k: feed_items(k))
    S.append({"id": "india", "title": "India & Uttarakhand", "items": dedupe(india)})

    # World
    world = safe("world_bbc", lambda: feed_items("world_bbc"))
    feed = safe("wikipedia", wikipedia_feed, default={})
    featured = invention = None
    otd, wnews = [], []
    if feed:
        featured, invention, otd, wnews = wiki_sections(feed)
    S.append({"id": "world", "title": "World", "items": dedupe(world + wnews)})

    # Tech
    tech = safe("hacker_news", hacker_news)
    for k in ("tech_mit", "tech_ars", "tech_verge"):
        its = safe(k, lambda k=k: feed_items(k))
        if k in FULLTEXT_FROM and its:
            attach_fulltext(its)
        tech += its
    S.append({"id": "tech", "title": "Tech: what happened, what's next", "items": dedupe(tech)})

    # Curious corner
    cur = []
    ff = safe("fun_fact", fun_fact)
    cur += ff if isinstance(ff, list) else [ff]
    if invention:
        cur.append(invention)
    if featured:
        cur.append(featured)
    paper = safe("paper_hf", paper_pick)
    if not paper:
        FAILED[:] = [f for f in FAILED if f != "paper_hf"]
        paper = safe("paper_arxiv", paper_pick_arxiv)
    cur += paper if isinstance(paper, list) else [paper]
    q = safe("quanta", lambda: feed_items("quanta"))
    if q:
        attach_fulltext(q)
    cur += q + otd
    S.append({"id": "curious", "title": "Curious corner", "items": dedupe(cur)})

    # Rabbit holes
    rabbit = []
    for sub, label, n in SUBREDDITS:
        rabbit += safe(f"reddit r/{sub}", lambda s=sub, l=label, c=n: reddit(s, l, c))
    S.append({"id": "rabbit", "title": "Rabbit holes", "items": rabbit,
              "note": "Reddit posts are user-submitted and unverified. Some days Reddit blocks the build server; then this section is empty."})

    # Creative
    cre = []
    for name, fn in (("met_art", met_art), ("nasa_apod", nasa_apod)):
        r = safe(name, fn)
        cre += r if isinstance(r, list) else [r]
    cre.append(item("Writing prompt", "", "Creative", random.Random(SEED).choice(PROMPTS)))
    S.append({"id": "creative", "title": "Creative", "items": [c for c in cre if c]})

    # Play
    S.append({"id": "play", "title": "Play", "items": [], "play": True})

    for s in S:
        s["items"] = [i for i in s["items"] if i and i.get("title")]
        w = sum(words(i["text"]) + words(i["full"]) + words(i["title"]) for i in s["items"])
        s["minutes"] = max(1, round(w / READ_WPM)) if s["items"] else 1
    return S


def pick_glance(S):
    heads = []
    for sid, n in (("india", 3), ("world", 1), ("tech", 1)):
        sec = next((s for s in S if s["id"] == sid), None)
        if sec:
            for it in sec["items"][:n]:
                heads.append({"title": it["title"], "anchor": sid})
    return heads


# ----------------------------------------------------------------------------
# output
# ----------------------------------------------------------------------------
def paragraphs(s):
    return [p for p in (s or "").split("\n\n") if p.strip()]


def render_html(ctx):
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "j2"]))
    env.filters["paras"] = paragraphs
    (SITE / "index.html").write_text(env.get_template("index.html.j2").render(**ctx), encoding="utf-8")

    wl = json.loads((ROOT / "words.json").read_text())
    game = env.get_template("game.html.j2").render(
        answers=wl,
        epoch=dt.date(2026, 1, 1).toordinal(),
        game_day=TODAY.toordinal(),
        **ctx,
    )
    (SITE / "game.html").write_text(game, encoding="utf-8")


def render_epub(ctx):
    from ebooklib import epub

    book = epub.EpubBook()
    book.set_identifier(f"dayread-{TODAY.isoformat()}")
    book.set_title(f"Day Read - {ctx['date_long']}")
    book.set_language("en")
    book.add_author("Day Read")
    css = epub.EpubItem(uid="css", file_name="style.css", media_type="text/css",
                        content="body{font-family:serif;line-height:1.5}h1,h2{font-weight:bold}.meta{font-size:.8em;color:#333}"
                                "details{margin:.5em 0}")
    book.add_item(css)
    chapters = []
    esc = html.escape
    for s in ctx["sections"]:
        if s.get("play") or not s["items"]:
            continue
        parts = [f"<h1>{esc(s['title'])}</h1>"]
        for it in s["items"]:
            parts.append(f"<h2>{esc(it['title'])}</h2>")
            if it["source"]:
                parts.append(f"<p class='meta'>{esc(it['source'])}</p>")
            if it["text"]:
                parts.append(f"<p>{esc(it['text'])}</p>")
            for p in paragraphs(it["full"]):
                parts.append(f"<p>{esc(p)}</p>")
            if it["url"]:
                parts.append(f"<p class='meta'>{esc(it['url'])}</p>")
        c = epub.EpubHtml(title=s["title"], file_name=f"{s['id']}.xhtml", lang="en")
        c.content = "".join(parts)
        c.add_item(css)
        book.add_item(c)
        chapters.append(c)
    book.toc = tuple(chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + chapters
    epub.write_epub(str(SITE / "dayread.epub"), book)


def main():
    SITE.mkdir(exist_ok=True)
    random.seed(SEED)
    sections = build_sections()
    wx = safe("weather", weather, default="")
    ctx = {
        "date_long": NOW.strftime("%A, %-d %B %Y"),
        "date_short": NOW.strftime("%a %-d %b"),
        "built_at": NOW.strftime("%-I:%M %p IST"),
        "weather": wx if isinstance(wx, str) else "",
        "glance": pick_glance(sections),
        "sections": sections,
        "total_minutes": sum(s["minutes"] for s in sections),
        "failed": sorted(set(FAILED)),
    }
    render_html(ctx)
    try:
        render_epub(ctx)
    except Exception as e:  # noqa: BLE001
        log("[epub] failed:", e)
    # tiny file so scheduled workflows are never auto-disabled for inactivity
    (ROOT / ".last-run").write_text(NOW.isoformat() + "\n")
    log(f"Done. ~{ctx['total_minutes']} min read. Unavailable: {ctx['failed'] or 'none'}")


if __name__ == "__main__":
    main()
