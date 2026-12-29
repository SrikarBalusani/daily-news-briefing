"""Deterministic filtering, duplicate grouping and scoring. No AI."""
import math
import re
from collections import Counter

STOP = set("""a an the and or but of to in on at by for from with as is are was were be been being it its this that
these those he she they them his her their we our you your i who whom which what when where why how not no than then
so if into over after before about out up down off more most new says said say will would can could may might has have
had do does did just also amid during between against under while via per get gets one two first year years day days
week month today yesterday monday tuesday wednesday thursday friday saturday sunday december january people world
report reports news latest""".split())

# Dropped outright: not a story, or a kind of story the briefing should avoid.
DROP = re.compile(r"""(?ix)
 \b(live\s(updates?|blog|score|streaming)|as\sit\shappened|quiz|crossword|wordle|sudoku|horoscope|podcast|newsletter|
 opinion|editorial|letters?\sto\sthe\seditor|op-ed|explained:\show\sto|how\sto\s(watch|buy|stream|download|apply|check)|
 where\sto\swatch|what\sto\swatch|best\s(deals?|laptops?|phones?|headphones|tvs?|gifts?|movies?|films?|shows?|books?|albums?)|
 deals?\sof|discount|coupon|promo\scode|%\soff|sponsored|partner\scontent|hands-on|buying\sguide|review:|reviewed|
 top\s\d+|\d+\s(best|things|ways|tips|books|films|movies|shows|photos|songs)|year\sin\s(review|pictures|photos)|
 (best|worst|biggest|top)\s.{0,40}\sof\s20\d\d|in\spictures|photos?\sof\sthe|pictures?\sof\sthe|word\sof\sthe\sday|
 morning\sbriefing|evening\sbriefing|apod|counting\sdown|here.s\severything|cartoon|podcasts|news\s(wrap|roundup)|roundup|weekly|highlights|key\stakeaways|top\sheadlines|
 answer\skey|admit\scard|exam\sdate|recruitment|vacanc(y|ies)|board\sexams?|syllabus|result\sdeclared|
 share\sprice|stocks?\sto\s(buy|watch)|sensex|nifty|gold\s(rate|price)s?|petrol|ipo\s(gmp|allotment)|q[1-4]\sresults|
 weather\s(today|forecast)|imd\s(issues|predicts)|lottery\sresult|
 predict(ed|ion)\s(xi|lineup)|playing\sxi|fantasy|odds|transfer\s(news|rumou?rs?)|gossip|
 dating|breakup|broke\sup|divorce|relationship\swith|wedding|baby\sbump|bikini|flaunts|trolled|netizens|
 fans\s(react|go)|red\scarpet|birthday|net\sworth|spotted|you\swon.t\sbelieve|shocking|here.s\s(why|what|how)\syou\sshould)\b
 |^(watch|video|photos?|opinion|analysis|comment|letters?|obituary|review|in\sfocus|correction)\s?[:|]""")

ROUTINE = re.compile(r"""(?ix)\b(bjp|congress|aap|tmc|dmk|aiadmk|mla|mlas|mp|mps|minister|cm|chief\sminister|rahul|gandhi|modi|
 trump|biden|republicans?|democrats?|senat(e|or)|labour|tories|starmer|election|polls?|campaign|slams?|hits\sout|
 row|remarks?|alleges?|accus(es?|ed)|demands?|party|coalition|parliament|lok\ssabha|assembly|opposition|
 white\shouse|cabinet|resigns?)\b""")
GRIM = re.compile(r"""(?ix)\b(murder(ed)?|rape[ds]?|raped|stabb(ed|ing)|arrest(ed|s)?|held\sfor|accused|suicide|assault(ed)?|
 abuse|abducted|kidnapp(ed|ing)|police|court|jailed|sentenced|killed|dead|dies|died|crash|accident|fir)\b""")
PROCEDURAL = re.compile(r"""(?ix)\b(raises?\s(\$|₹|rs|usd|inr)|funding\sround|series\s[a-e]|appoints?|earnings|quarterly|
 shares?\s(rise|fall|jump|slump)|stake|memorandum|mou|tender|meeting|review\smeeting|inaugurat(es?|ed)|
 injur(y|ed)|squad|preview|fixtures|standings|signs?\s(for|with)|contract|coach|sacked|trailer|box\soffice|casting)\b""")
# Hard news always needs two independent outlets. Features on these subjects are usually covered by a
# single specialist outlet, so one credible source is allowed there and is labelled in the email.
SINGLE_SOURCE_OK = {"science", "space", "history", "psychology", "unusual"}
FASCINATING = [(re.compile(p, re.I), points) for p, points in [
    (r"\b(discover(s|ed|y|ies)?|unearth(s|ed)?|uncover(s|ed)?|reveal(s|ed)?)\b", 1.2),
    (r"\b(ancient|prehistoric|fossils?|dinosaurs?|neanderthals?|archaeolog\w+|medieval|roman|bronze age|shipwreck|tomb)\b", 1.2),
    (r"\b(oldest|largest|biggest|smallest|fastest|longest|deepest|rarest|record(-breaking)?|unprecedented)\b", 1.0),
    (r"\b(first(-ever)?|never[- ]before|breakthrough|milestone|historic)\b", 0.8),
    (r"\b(scientists?|researchers?|astronomers?|physicists?|biologists?|stud(y|ies)|experiments?|evidence)\b", 0.9),
    (r"\b(myster(y|ious)|puzzl\w+|secrets?|strange|unusual|bizarre|surpris\w+|unexpected\w*|rare)\b", 0.9),
    (r"\b(brain|memory|sleep|psycholog\w+|consciousness|cancer|gene(s|tic)?|dna|vaccine|species|quantum|black holes?|"
     r"galax(y|ies)|planets?|moon|mars|asteroids?|comet|telescope|robots?|fusion|volcano\w*|ocean|whales?|ai)\b", 0.7),
]]


GOSSIP = re.compile(r"\b(affair with|had an affair|love life|romance|girlfriend|boyfriend|ex-wife|ex-husband|mistress)\b", re.I)


def without_gossip(text):
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+", text) if not GOSSIP.search(s))


def words(text):
    found = re.findall(r"[a-z0-9][a-z0-9'’.-]*", text.lower())
    out = []
    for w in found:
        w = re.sub(r"['’]s$", "", w).strip(".-'’")
        if len(w) < 2 or w in STOP:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def vectorise(items, df, total):
    for item in items:
        counts = Counter(words(item["title"]) * 2 + words(item["text"]))
        vec = {w: (1 + math.log(c)) * math.log((total + 1) / (df[w] + 0.5)) for w, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1
        item["_vec"] = {w: v / norm for w, v in vec.items()}


def similarity(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b[w] for w, v in a.items() if w in b)


def group(items, threshold=0.30, feature_threshold=0.42):
    """Average-link grouping, so one loosely related item can't chain two stories together.
    Features share vocabulary (two telescope stories, say), so they need a closer match than hard news."""
    df = Counter(w for i in items for w in set(words(i["title"] + " " + i["text"])))
    vectorise(items, df, len(items))
    sims = {}
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            s = similarity(items[a]["_vec"], items[b]["_vec"])
            if items[a]["cat"] in SINGLE_SOURCE_OK and items[b]["cat"] in SINGLE_SOURCE_OK:
                s *= threshold / feature_threshold
            if s >= 0.05:
                sims[a, b] = s
    members = {n: [n] for n in range(len(items))}
    home = list(range(len(items)))
    for (a, b), s in sorted(sims.items(), key=lambda p: -p[1]):
        if s < threshold:
            break
        x, y = home[a], home[b]
        if x == y:
            continue
        link = sum(sims.get((min(p, q), max(p, q)), 0) for p in members[x] for q in members[y])
        if link / (len(members[x]) * len(members[y])) >= threshold * 0.8:
            members[x] += members.pop(y)
            for n in members[x]:
                home[n] = x
    return [[items[n] for n in ns] for ns in members.values()]


def score(cluster):
    lead = cluster[0]
    text = lead["title"] + " " + lead["text"]
    owners = {i["owner"] for i in cluster}
    value = lead["weight"] + 1.5 * math.log2(len(owners))
    value += min(3.0, sum(points for pattern, points in FASCINATING if pattern.search(text)))
    value -= min(3.0, 1.0 * len(set(m.group(0).lower() for m in ROUTINE.finditer(text))))
    value -= min(2.0, 0.7 * len(set(m.group(0).lower() for m in GRIM.finditer(text))))
    value -= 1.2 * bool(PROCEDURAL.search(text))
    value -= 1.5 * (len(lead["text"]) < 60)
    value -= 0.7 * lead["title"].endswith("?")
    return value


def candidates(items, is_target, recent_titles=(), limit=30, per_category=6, per_owner=4):
    """Best trustworthy stories. `items` spans a few days so late or early coverage can corroborate a
    story, but every story must be led by an item for which is_target(item) is true."""
    seen, unique = set(), []
    for item in items:
        key = " ".join(words(item["title"]))
        if not key or (item["owner"], key) in seen or DROP.search(item["title"]):
            continue
        seen.add((item["owner"], key))
        unique.append(dict(item))
    old = [set(words(t)) for t in recent_titles]
    stories = []
    for cluster in group(unique):
        targets = [i for i in cluster if is_target(i)]
        if not targets:
            continue
        lead = max(targets, key=lambda i: ("/video" not in i["link"], i["weight"] + min(len(i["text"]), 300) / 200, i["link"]))
        cluster = [lead] + [i for i in cluster if i is not lead]
        others = {i["owner"]: i for i in reversed(cluster[1:]) if i["owner"] != lead["owner"]}
        if not others and lead["cat"] not in SINGLE_SOURCE_OK:
            continue
        mine = set(words(lead["title"]))
        if any(mine and o and len(mine & o) / len(mine | o) > 0.5 for o in old):
            continue
        latest = max(i["time"] for i in targets)  # keep the next day's updates out of yesterday's story
        stories.append({
            "score": round(score(cluster), 2), "cat": lead["cat"], "owner": lead["owner"],
            "title": lead["title"], "text": without_gossip(lead["text"]), "link": lead["link"],
            "sources": [lead["source"]] + [i["source"] for i in others.values()][:3],
            "also": next((without_gossip(i["text"]) for i in others.values()
                          if len(i["text"]) > 60 and i["time"] <= latest), ""),
            "evidence": " ".join(i["title"] + " " + i["text"] for i in cluster)})
    stories.sort(key=lambda s: (-s["score"], s["link"]))
    # Every subject's best story goes first, so quieter subjects always get a chance.
    tops = {}
    for s in stories:
        tops.setdefault(s["cat"], s)
    first = [s for s in stories if tops[s["cat"]] is s]
    chosen, by_cat, by_owner = [], Counter(), Counter()
    for s in first + [s for s in stories if tops[s["cat"]] is not s]:
        if by_cat[s["cat"]] < per_category and by_owner[s["owner"]] < per_owner:
            by_cat[s["cat"]] += 1
            by_owner[s["owner"]] += 1
            chosen.append(s)
        if len(chosen) == limit:
            break
    chosen.sort(key=lambda s: (-s["score"], s["link"]))
    for number, s in enumerate(chosen, 1):
        s["id"] = number
    return chosen
