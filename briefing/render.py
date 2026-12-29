"""Turn finished stories into an email (HTML and plain text) and a readable archive page."""
from html import escape


def long_date(day):
    return f"{day:%A}, {day.day} {day:%B %Y}"


def source_line(story):
    names = list(dict.fromkeys(story["sources"]))
    return "Source: " + names[0] + " (one outlet)" if len(names) == 1 else "Sources: " + ", ".join(names)


def footer(edition):
    if edition == "ai":
        return ("Chosen and summarised by AI from the publishers' own feeds. Open the source before relying on "
                "a detail.")
    return "The free AI services were unavailable today, so these are the publishers' own headlines and summaries."


def to_html(stories, covers, edition):
    rows = []
    for n, s in enumerate(stories, 1):
        why = (f'<p style="margin:10px 0 0;font-size:16px;line-height:1.55"><b>Why it matters:</b> '
               f'{escape(s["why"])}</p>') if s["why"] else ""
        rows.append(
            f'<div style="padding:22px 0;border-top:1px solid #8884">'
            f'<div style="font-size:13px;opacity:.7;margin-bottom:4px">{n}. {escape(s["cat"].capitalize())}</div>'
            f'<h2 style="margin:0 0 8px;font-size:20px;line-height:1.3">{escape(s["headline"])}</h2>'
            f'<p style="margin:0;font-size:16px;line-height:1.55">{escape(s["what"])}</p>{why}'
            f'<p style="margin:10px 0 0;font-size:14px;opacity:.8">{escape(source_line(s))} &middot; '
            f'<a href="{escape(s["link"], quote=True)}">Read the full story</a></p></div>')
    return (f'<div style="max-width:600px;margin:0 auto;padding:8px 4px;font-family:Georgia,\'Times New Roman\',serif">'
            f'<h1 style="font-size:26px;margin:12px 0 4px">Your morning briefing</h1>'
            f'<p style="margin:0 0 18px;font-size:15px;opacity:.75">The most interesting news from '
            f'{long_date(covers)}</p>{"".join(rows)}'
            f'<p style="border-top:1px solid #8884;padding-top:14px;font-size:13px;opacity:.7">'
            f'{escape(footer(edition))}</p></div>')


def to_text(stories, covers, edition):
    blocks = [f"Your morning briefing\nThe most interesting news from {long_date(covers)}"]
    for n, s in enumerate(stories, 1):
        why = f"\nWhy it matters: {s['why']}" if s["why"] else ""
        blocks.append(f"{n}. {s['headline']}\n{s['what']}{why}\n{source_line(s)}\n{s['link']}")
    return "\n\n".join(blocks + [footer(edition)])


def subject(stories, today):
    return f"Morning briefing, {today.day} {today:%b}: {stories[0]['headline']}"
