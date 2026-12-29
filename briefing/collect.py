"""Download RSS/Atom feeds and keep short items in a small rolling pool. No AI."""
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

IST = timezone(timedelta(hours=5, minutes=30))
SNIPPET_CHARS = 420
KEEP_DAYS = 3
MAX_FEED_BYTES = 4_000_000


def clean(text):
    text = html.unescape(html.unescape(text or ""))
    text = re.sub(r"(?is)<(script|style|figure|figcaption)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)([^\s.!?:;,…>])\s*</(p|h\d|li)>", r"\1. ", text)
    text = re.sub(r"<[^>]*>", " ", text)
    text = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]", " ", text)
    text = re.sub(r"\s+([.,;:!?])(?=\s|$)", r"\1", re.sub(r"\s+", " ", text)).strip()
    text = re.sub(r"\s*(The post .{0,200} appeared first on .*|Continue reading\.*|Read (more|full story).*|"
                  r"\[(…|\.\.\.)\])\s*$", "", text)
    text = BOILERPLATE.sub("", text)
    return re.sub(r"([.!?][\"”’']?)\s*\.(?=\s|$)", r"\1", text).strip()


BOILERPLATE = re.compile(r"(ScienceAlert stories are written|Don't miss a story|Subscribe (here|now|to)|Sign up (here|for)|"
                         r"Follow us on|Click here|This article (was )?originally)[^.!?]*[.!?]?", re.I)


def shorten(text, limit=SNIPPET_CHARS):
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > limit * 0.4 else cut.rsplit(" ", 1)[0] + "…"


def finish(text):
    """Some feeds cut summaries mid-sentence; show that honestly."""
    return text + "…" if len(text) > 200 and text[-1].isalnum() else text


def clean_link(link):
    """Drop tracking codes and fragments."""
    parts = urlsplit(link.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not re.match(r"(utm_|at_|ns_|ref$|src$|cmp$|fbclid|gclid|partner$|emc$)", k, re.I)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def parse_date(text):
    text = (text or "").strip()
    if not text:
        return None
    for parse in (parsedate_to_datetime,
                  lambda t: datetime.fromisoformat(re.sub(r"\.\d+|\s+", "", t).replace("Z", "+00:00"))):
        try:
            when = parse(text)
            return when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError, IndexError):
            continue
    return None


def local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def parse_feed(data, feed):
    if b"<!ENTITY" in data[:5000]:
        raise ValueError("feed declares XML entities")
    root = ET.fromstring(data.lstrip())
    items = []
    for node in root.iter():
        if local(node.tag) not in ("item", "entry"):
            continue
        f = {}
        for child in node:
            name = local(child.tag)
            if name == "link":
                href = child.get("href")
                if href and child.get("rel", "alternate") == "alternate":
                    f.setdefault("link", href)
                elif child.text:
                    f.setdefault("link", child.text)
            elif name in ("title", "description", "summary", "encoded", "content",
                          "pubdate", "published", "updated", "date"):
                f.setdefault(name, "".join(child.itertext()))
        title = clean(f.get("title"))
        link = (f.get("link") or "").strip()
        when = parse_date(f.get("pubdate") or f.get("published") or f.get("date") or f.get("updated"))
        if not title or not when or not re.match(r"https?://", link):
            continue
        body = ""
        for key in ("description", "summary", "encoded", "content"):
            text = clean(f.get(key))
            if len(text) > len(body) and len(body) < 120:
                body = text
        if body.lower().startswith(title.lower()):
            body = body[len(title):].lstrip(" .-–—:|")
        items.append({"title": title[:250], "text": finish(shorten(body)), "link": clean_link(link),
                      "time": when.astimezone(timezone.utc).isoformat(timespec="seconds"),
                      "source": feed["name"], "owner": feed["owner"], "cat": feed["cat"],
                      "weight": feed["weight"], "primary": bool(feed.get("primary"))})
    return items


def fetch(feed, timeout=20):
    request = urllib.request.Request(feed["url"], headers={
        "User-Agent": "Mozilla/5.0 (compatible; NewsBriefing/1.0)",
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return feed, parse_feed(response.read(MAX_FEED_BYTES), feed), None
        except Exception as error:  # one bad feed must never stop the briefing
            problem = f"{type(error).__name__}: {error}"[:120]
    return feed, [], problem


def collect(feeds, pool, now=None):
    """Return (merged pool, list of failed feeds)."""
    now = now or datetime.now(timezone.utc)
    oldest = now - timedelta(days=KEEP_DAYS)
    merged = {item["link"]: item for item in pool}
    failures = []
    with ThreadPoolExecutor(max_workers=16) as workers:
        for feed, items, problem in workers.map(fetch, feeds):
            if problem or not items:
                failures.append(f"{feed['name']} ({feed['cat']}): {problem or 'no items'}")
            for item in items:
                merged.setdefault(item["link"], item)
    kept = [i for i in merged.values()
            if oldest <= datetime.fromisoformat(i["time"]) <= now + timedelta(hours=1)]
    kept.sort(key=lambda i: (i["time"], i["link"]))
    return kept, failures


def published_on(pool, day):
    """Items whose publication time falls on the given calendar day in India."""
    return [i for i in pool if datetime.fromisoformat(i["time"]).astimezone(IST).date() == day]


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default
