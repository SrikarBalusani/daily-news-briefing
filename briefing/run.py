"""Every scheduled run does the same thing: refresh the pool, then write today's briefing if it's due and missing.

    python -m briefing.run            normal scheduled run
    python -m briefing.run --force    write today's briefing now, even if it exists
"""
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import llm, rank, render
from .collect import IST, collect, load_json

ROOT = Path(__file__).resolve().parent.parent
READY_FROM = (4, 30)  # IST; yesterday's stories have settled by then
BASIC_STORIES = 7


def basic_edition(candidates):
    """No-AI fallback: best-scored stories in the publishers' own words, at most two per subject."""
    chosen, used = [], Counter()
    for c in candidates:
        if c["text"] and used[c["cat"]] < 2:
            used[c["cat"]] += 1
            chosen.append({**c, "headline": c["title"], "what": c["text"], "why": ""})
        if len(chosen) == BASIC_STORIES:
            break
    return chosen


def write_json(path, value, **options):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, **options) + "\n", encoding="utf-8")


def make_briefing(pool, now, root):
    today = now.astimezone(IST).date()
    covers = today - timedelta(days=1)
    history = load_json(root / "briefings/history.json", {})
    recent = [t for day, titles in history.items() if day != today.isoformat() for t in titles]
    candidates = rank.candidates(
        pool, lambda i: datetime.fromisoformat(i["time"]).astimezone(IST).date() == covers, recent)
    if not candidates:
        print("no candidate stories; nothing written")
        return None
    stories, provider, log = llm.write_stories(candidates)
    print("\n".join(log))
    edition = "ai" if stories else "basic"
    stories = stories or basic_edition(candidates)
    if not stories:
        print("no usable stories; nothing written")
        return None
    briefing = {"date": today.isoformat(), "covers": covers.isoformat(), "edition": edition, "provider": provider,
                "subject": render.subject(stories, today), "html": render.to_html(stories, covers, edition),
                "text": render.to_text(stories, covers, edition)}
    write_json(root / "briefings/latest.json", briefing, indent=1)
    (root / f"briefings/{today}.txt").write_text(briefing["text"] + "\n", encoding="utf-8")
    history[today.isoformat()] = [s["title"] for s in stories]
    write_json(root / "briefings/history.json", dict(sorted(history.items())[-7:]), indent=1)
    print(f"wrote {edition} edition with {len(stories)} stories from {len(candidates)} candidates")
    return briefing


def main(argv, now=None, root=ROOT):
    now = now or datetime.now(timezone.utc)
    pool_path = root / "state/pool.json"
    pool, failures = collect(load_json(ROOT / "feeds.json", []), load_json(pool_path, []), now)
    write_json(pool_path, pool)
    print(f"pool: {len(pool)} items; feeds with problems: {failures or 'none'}")
    local = now.astimezone(IST)
    done = load_json(root / "briefings/latest.json", {}).get("date") == local.date().isoformat()
    if "--force" in argv or (not done and (local.hour, local.minute) >= READY_FROM):
        make_briefing(pool, now, root)
    else:
        print("briefing already written" if done else "too early to write the briefing")


if __name__ == "__main__":
    main(sys.argv[1:])
