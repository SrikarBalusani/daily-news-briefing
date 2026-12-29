# Daily news briefing

Emails the 10–20 most interesting stories from yesterday every morning at 7:30 AM India time, using only free services.

1. **GitHub Actions** (`.github/workflows/briefing.yml`) collects about 60 RSS feeds every few hours. The first run
   after 4:30 AM filters, groups and scores yesterday's stories, then makes one small AI call to pick and write them up.
2. **Google Apps Script** (`apps_script/Code.gs`) emails the result from your own Gmail at 7:30.

| If this fails | This happens |
|---|---|
| Gemini free tier | One retry, then Groq's free tier (three calls a day at most) |
| Both AI services | A no-AI edition with the publishers' own headlines and summaries |
| GitHub | Apps Script emails headlines straight from a few feeds at 7:40 |

## Sourcing rules
- Hard news needs two independent outlets.
- Science, space, history, psychology and unusual stories may have one credible source, and are labelled "one outlet".
- Stories are picked only on how interesting they are. There are no categories or per-subject limits.
- If the AI writes a number that isn't in the source text, the publisher's own summary is used instead.

## Setup
1. Add repository secrets `GEMINI_API_KEY` and `GROQ_API_KEY`. Without them you get the no-AI edition.
   Don't link billing to either account: that's what guarantees no charges.
2. At [script.google.com](https://script.google.com), create a project, paste in `apps_script/Code.gs`, and run `setup` once.

To change sources, edit `feeds.json`. To stop the emails, delete the trigger in Apps Script.

## Run locally
Needs Python 3.10+ and nothing else.
```
python -m briefing.run --force
python -m unittest
node tests/test_sender.js
```
