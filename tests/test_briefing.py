import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from briefing import collect, llm, rank, render, run

NOW = datetime(2026, 12, 28, 23, 15, tzinfo=timezone.utc)  # 4:45 AM IST on 29 December
FEED = {"name": "BBC", "owner": "bbc", "cat": "world", "weight": 2}
TOPICS = ["glacier lake drains overnight Iceland", "parrot learns chess openings Lisbon", "copper scroll decoded Jordan",
          "robot surgeon stitches grape Osaka", "medieval ship found beneath Oslo car park", "bees count to nine Zurich",
          "volcano lightning recorded Guatemala", "violin made from spider silk Kyoto", "lost Mozart waltz played Vienna",
          "submarine cable sings whale tunes", "frozen squirrel seeds bloom Siberia", "clock loses single tick Geneva",
          "octopus steals camera Wellington", "paper bridge holds truck Seoul", "desert snow puzzles farmers Chile"]

TEN = list(range(1, 11))


def item(title, owner="bbc", cat="world", hours_ago=12, text=None, primary=False, link=None):
    return {"title": title, "text": text or f"{title}. Officials confirmed the details of the event on Monday evening.",
            "link": link or f"https://{owner}.example/{abs(hash((title, owner)))}", "source": owner.upper(), "owner": owner,
            "time": (NOW - timedelta(hours=hours_ago)).isoformat(timespec="seconds"), "cat": cat, "weight": 2,
            "primary": primary}


def pool():
    return [item(t, owner=f"outlet{n % 3}", cat="science") for n, t in enumerate(TOPICS)]


def reply(ids, **over):
    return json.dumps({"stories": [{"id": i, "headline": f"Headline {'abcdefghij'[i % 10]}", "what": "It happened.",
                                    "why": "It matters.", **over} for i in ids]})


def http_error(code):
    return urllib.error.HTTPError("https://x", code, "no", {}, io.BytesIO(b""))


class Collecting(unittest.TestCase):
    def test_rss_and_atom(self):
        rss = b"""<rss><channel><item><title>A &amp;amp; B</title><link>https://x.y/a?utm_source=z&amp;id=4#c</link>
        <description><![CDATA[<p>First part</p><p>Second <b>part</b>.</p>]]></description>
        <pubDate>Mon, 28 Dec 2026 20:00:00 GMT</pubDate></item></channel></rss>"""
        got = collect.parse_feed(rss, FEED)[0]
        self.assertEqual((got["title"], got["link"], got["text"]),
                         ("A & B", "https://x.y/a?id=4", "First part. Second part."))
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link rel="self" href="https://no"/>
        <link rel="alternate" href="https://x.y/b"/><published>2026-12-28
        T01:18:00
        Z</published></entry></feed>"""
        self.assertEqual(collect.parse_feed(atom, FEED)[0]["link"], "https://x.y/b")

    def test_boilerplate_is_removed(self):
        self.assertEqual(collect.clean('<p>"A find.".</p> ScienceAlert stories are written, by humans. Don\'t miss a story, subscribe here.'),
                         '"A find."')

    def test_unsafe_or_undated_items_are_skipped(self):
        xml = (b"<rss><item><title>x</title><link>javascript:alert(1)</link><pubDate>Mon, 28 Dec 2026 20:00:00 GMT"
               b"</pubDate></item><item><title>y</title><link>https://x.y</link></item></rss>")
        self.assertEqual(collect.parse_feed(xml, FEED), [])
        with self.assertRaises(ValueError):
            collect.parse_feed(b'<!DOCTYPE a [<!ENTITY b "c">]><rss/>', FEED)

    def test_calendar_day_is_indian(self):
        late, early = item("late"), item("early")
        late["time"], early["time"] = "2026-12-28T18:29:00+00:00", "2026-12-28T18:31:00+00:00"
        self.assertEqual([i["title"] for i in collect.published_on([late, early], date(2026, 12, 28))], ["late"])

    def test_broken_feed_does_not_stop_the_rest(self):
        good = [item("kept")]
        with mock.patch.object(collect, "fetch", side_effect=[(FEED, [], "URLError"), (FEED, good, None)]):
            kept, failures = collect.collect([FEED, FEED], [item("old", hours_ago=100)], NOW)
        self.assertEqual(([i["title"] for i in kept], len(failures)), (["kept"], 1))


class Ranking(unittest.TestCase):
    def pick(self, items, recent=()):
        return rank.candidates(items, lambda i: True, recent)

    def test_hard_news_needs_two_independent_outlets(self):
        title = "Putin admits Russian missile crossed into Finland"
        self.assertEqual(self.pick(pool() + [item(title)])[0]["cat"], "science")
        self.assertNotIn(title, [s["title"] for s in self.pick(pool() + [item(title), item(title + " today")])])
        found = [s for s in self.pick(pool() + [item(title), item(title, owner="dw")]) if s["title"] == title]
        self.assertEqual(sorted(found[0]["sources"]), ["BBC", "DW"])

    def test_single_source_feature_is_allowed(self):
        self.assertEqual(len(self.pick(pool())), len(TOPICS))  # same subject, and none are left out

    def test_noise_and_repeats_are_dropped(self):
        noise = [item(t, cat="science") for t in ("Wordle answer: quiz hints", "10 best telescopes", "Podcast: the week",
                                                      "Stars to steer by | Letter", "Starwatch: Mars", "Science stories of early 2026")]
        self.assertFalse({n["title"] for n in noise} & {s["title"] for s in self.pick(noise + pool())})
        self.assertNotIn(TOPICS[0], [s["title"] for s in self.pick(pool(), recent=[TOPICS[0]])])


    def test_gossip_and_next_day_updates_stay_out(self):
        title = "Putin admits Russian missile crossed into Finland"
        main = item(title, text="Leader had an affair with a spy. Russia said one missile crossed the border by mistake.")
        later = item(title, owner="dw", hours_ago=1, text="On Tuesday the Russian missile row over Finland grew as Putin spoke again.")
        story = [s for s in rank.candidates(pool() + [main, later], lambda i: i is not later and i["time"] != later["time"])
                 if s["title"] == title][0]
        self.assertEqual((story["text"], story["also"], len(story["sources"])),
                         ("Russia said one missile crossed the border by mistake.", "", 2))


class Writing(unittest.TestCase):
    def setUp(self):
        self.candidates = rank.candidates(pool(), lambda i: True)

    def write(self, gemini=(), groq=(), keys=("GEMINI_API_KEY", "GROQ_API_KEY")):
        env = {k: "test" for k in keys}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(llm, "ask_gemini", side_effect=list(gemini)) as g, \
                mock.patch.object(llm, "ask_groq", side_effect=list(groq)) as q:
            stories, name, _ = llm.write_stories(self.candidates, sleep=lambda s: None)
        return stories, name, g.call_count, q.call_count

    def test_one_call_when_all_is_well(self):
        stories, name, g, q = self.write([(reply([3, 1, 2, 4, 5, 6, 7, 8, 9, 10]), 5000)])
        self.assertEqual(([s["id"] for s in stories], name, g, q), ([3, 1, 2, 4, 5, 6, 7, 8, 9, 10], "Gemini", 1, 0))

    def test_quota_exhausted_falls_back_and_stops_at_three_calls(self):
        self.assertEqual(self.write([http_error(429)] * 2, [(reply(TEN), 1)])[1:], ("Groq", 2, 1))
        self.assertEqual(self.write([http_error(429)] * 2, [http_error(429)]), (None, "", 2, 1))

    def test_bad_key_is_not_retried(self):
        self.assertEqual(self.write([http_error(400)], [(reply(TEN), 1)])[1:], ("Groq", 1, 1))

    def test_garbage_reply_falls_back(self):
        self.assertEqual(self.write([("not json", 1), (reply([1, 1, 99]), 1)], [TimeoutError()]), (None, "", 2, 1))

    def test_invented_numbers_are_rejected(self):
        source = {**self.candidates[0], "evidence": "About 1,200 people and three dogs in 2026"}
        ok = {"headline": "3 dogs", "what": "1200 people", "why": "x"}
        self.assertEqual(llm.unsupported_numbers(ok, source["evidence"]), set())
        self.assertEqual(llm.unsupported_numbers({**ok, "why": "It cost 45.5 million"}, source["evidence"]), {"45.5"})
        with self.assertRaises(ValueError):
            llm.check(reply(TEN, what="It affected 77 towns."), self.candidates)
        raw = json.loads(reply(TEN))
        raw["stories"][0]["what"] = "It affected 77 towns."
        stories, notes = llm.check(json.dumps(raw), self.candidates)
        self.assertEqual((stories[0]["what"], stories[0]["why"], len(stories), len(notes)),
                         (self.candidates[0]["text"], "", 10, 1))

    def test_prompt_stays_small(self):
        big = [{**self.candidates[0], "id": n, "title": "t " * 200, "text": "x " * 400, "also": "y " * 200}
               for n in range(1, 51)]
        self.assertLess(len(llm.build_prompt(big)) / 4, 8500)
        groq = len(llm.build_prompt(big[:llm.GROQ_CANDIDATES], 200, 0)) / 4 + llm.GROQ_OUTPUT_TOKENS
        self.assertLess(groq, 8000)


class WholeRun(unittest.TestCase):
    def go(self, now=NOW, args=(), items=None):
        with mock.patch.object(run, "collect", return_value=(pool() if items is None else items, [])), \
                mock.patch.dict(os.environ, {}, clear=True):
            run.main(list(args), now, self.root)
        return collect.load_json(self.root / "briefings/latest.json", None)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_works_without_any_ai(self):
        got = self.go(items=pool() + [item(t, owner=o, cat="india") for t in TOPICS[6:8] for o in ("ndtv", "hindu")])
        self.assertEqual((got["date"], got["covers"], got["edition"]), ("2026-12-29", "2026-12-28", "basic"))

    def test_basic_edition_size_follows_quality(self):
        def size(scores):
            return len(run.basic_edition([{"text": "t", "title": "t", "score": s} for s in scores]))
        self.assertEqual([size([1] * 40), size([5] * 14 + [1] * 9), size([5] * 40), size([5] * 3)], [10, 14, 20, 3])

    def test_waits_until_due_and_writes_once(self):
        self.assertIsNone(self.go(NOW - timedelta(minutes=30)))
        self.go()
        with mock.patch.object(run, "make_briefing") as again:
            self.go(NOW + timedelta(hours=1))
            again.assert_not_called()

    def test_no_news_writes_nothing(self):
        self.assertIsNone(self.go(items=[]))

    def test_email_escapes_feed_text(self):
        s = {"headline": "<script>", "what": "a & b", "why": "", "cat": "world", "sources": ["X"], "link": 'https://x/"'}
        page = render.to_html([s], date(2026, 12, 28), "basic")
        self.assertNotIn("<script>", page)
        self.assertIn("https://x/&quot;", page)


if __name__ == "__main__":
    unittest.main()
