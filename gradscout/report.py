"""Write results as a self-contained HTML page, CSV and JSON."""
import csv
import json
from dataclasses import asdict
from html import escape
from pathlib import Path

from urllib.parse import urlsplit

from .campus import base_domain
from .collect import fill

CLOSE = 60  # every word of an interest appears somewhere in the listing
CSS = """:root{color-scheme:light dark;--fg:#1c2523;--bg:#fafbfa;--mute:#5b6965;--line:#d5dcd9;--acc:#0b6352}
@media(prefers-color-scheme:dark){:root{--fg:#e5ebe9;--bg:#151a19;--mute:#9caaa6;--line:#333d3a;--acc:#6fcdb8}}
body{font:16px/1.5 system-ui,sans-serif;color:var(--fg);background:var(--bg);max-width:60rem;margin:auto;padding:2rem 1rem}
h1{line-height:1.2}a{color:var(--acc)}.m{color:var(--mute);font-size:.9rem}article{border-top:1px solid var(--line);padding:1rem 0}
h3{margin:0;font-size:1.05rem;overflow-wrap:anywhere}article p{margin:.3rem 0;overflow-wrap:anywhere}
.w{color:#a3480c}@media(prefers-color-scheme:dark){.w{color:#f0a66e}}
form{display:flex;flex-wrap:wrap;gap:1rem;margin:1rem 0}input,select{font:inherit;padding:.4rem}
table{border-collapse:collapse;width:100%;font-size:.9rem}td,th{text-align:left;padding:.35rem;border-bottom:1px solid var(--line)}
.t{overflow-x:auto}"""
JS = """const f=document.forms[0];f.oninput=()=>{const q=f.q.value.toLowerCase();let n=0;
document.querySelectorAll('article').forEach(a=>{const ok=a.textContent.toLowerCase().includes(q)
&&(!f.d.value||a.dataset.d.includes(f.d.value)||!a.dataset.d)&&(!f.n.checked||a.dataset.n=='1');a.hidden=!ok;n+=ok});
document.getElementById('n').textContent=n+' shown'};f.onsubmit=e=>e.preventDefault();"""


def _card(i):
    e = escape
    url = i.url if i.url.startswith(("http://", "https://")) else ""  # e.g. a mail message with no link
    link = (f'<a href="{e(url)}" rel="noopener noreferrer">{e(i.title)}</a>' if url else e(i.title))
    facts = [i.org, i.note, " / ".join(i.degrees), f"deadline {i.deadline}" if i.deadline else
             ("deadline not found" if i.kind == "opening" else ""), i.funding,
             f"{'started/published' if i.kind == 'lead' else 'posted'} {i.posted}" if i.posted else "",
             f"match {i.score}", "via " + ", ".join([i.source, *i.also_on]), "NEW" if i.new else ""]
    warn = f'<p class="w">Check: {e("; ".join(i.warnings))}</p>' if i.warnings else ""
    return (f'<article data-d="{e(" ".join(i.degrees))}" data-n="{int(i.new)}"><h3>{link}'
            f'</h3><p class="m">{e(" · ".join(filter(None, facts)))}</p>'
            f'<p>{e(i.text[:320])}</p>{warn}</article>')


def _unread(rows):
    """Universities the scan could not read, each with a web search limited to its site."""
    if not rows:
        return ""
    items = "".join(
        f'<li>{escape(country)}: <a href="https://www.google.com/search?q=site%3A{escape(base_domain(urlsplit(url).netloc))}'
        f'+(ecology+OR+conservation+OR+environmental)+(PhD+OR+MS)+position" rel="noopener noreferrer">{escape(name)}</a></li>'
        for country, name, url, _ in rows)
    return (f"<h2>Universities the scan could not read ({len(rows)})</h2><p>These sites were down, had moved, or refuse automated "
            f"visits. Each link searches that university's site.</p><details><summary>Show the list</summary><ul>{items}</ul></details>")


def _self_search(row):
    if row["status"] in ("ok", "partial", "needs key", "needs setup", "not scanned") or not row.get("link", "").startswith("http"):
        return ""
    return f' <a href="{escape(row["link"])}" rel="noopener noreferrer">open it yourself</a>'


def write(outdir, interests, items, coverage, manual, today, unread=()):
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    standing = [i for i in items if i.note.startswith("standing")]
    openings = [i for i in items if i.kind == "opening" and i not in standing]
    close = [i for i in openings if i.score >= CLOSE]
    leads = [i for i in items if i.kind == "lead"]
    links = [(m["name"], fill(m["url"], q), q if "{q}" in m["url"] else "")
             for m in manual for q in (interests if "{q}" in m["url"] else interests[:1])]
    e = escape
    working = sum(r["status"] in ("ok", "partial") for r in coverage)
    html = f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Graduate openings</title><style>{CSS}</style><h1>{len(openings)} openings for {e(", ".join(interests))}</h1>
<p>{today}. {working} of {len(coverage)} sources returned results. Confirm every listing on the university's own site.</p>
<form><label>Filter <input name="q"></label><label>Degree <select name="d"><option value="">Any<option>PhD<option>MS</select></label>
<label><input type="checkbox" name="n"> New only</label><span id="n" class="m"></span></form>
<h2>Close matches ({len(close)})</h2>{"".join(map(_card, close)) or "<p>None found. Check source coverage below.</p>"}
<h2>Broader matches ({len(openings) - len(close)})</h2><p>These match only part of your interest.</p>
{"".join(_card(i) for i in openings if i.score < CLOSE)}
<h2>Labs that welcome students ({len(standing)})</h2><p>These university pages invite graduate students but give no date or
specific position. Ask whether there is a place and funding.</p>{"".join(map(_card, standing))}
<h2>People to contact ({len(leads)})</h2><p>These researchers have recent grants or papers on your topic. They have not
advertised an opening; check their lab page before writing.</p>{"".join(map(_card, leads))}
<h2>Search these yourself</h2><p>These sites are not searched automatically.</p><ul>
{"".join(f'<li><a href="{e(u)}">{e(n)}</a> {e(q)}</li>' for n, u, q in links)}</ul>
{_unread(unread)}<h2>Source coverage</h2><div class="t"><table><tr><th>Source<th>Status<th>Found<th>Kept<th>Detail</tr>
{"".join(f'<tr><td>{e(r["source"])}<td>{e(r["status"])}<td>{r["found"]}<td>{r["kept"]}<td>{e(r["detail"])}{_self_search(r)}</tr>' for r in coverage)}
</table></div><script>{JS}</script></html>"""
    (out / "report.html").write_text(html, encoding="utf-8")
    rows = [asdict(i) for i in items]
    (out / "results.json").write_text(json.dumps({"interests": interests, "date": str(today), "items": rows,
                                                  "coverage": coverage}, indent=1, ensure_ascii=False), encoding="utf-8")
    cols = ["kind", "score", "title", "org", "degrees", "deadline", "funding", "posted", "note", "source", "url", "new", "warnings"]
    with open(out / "results.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([_cell("; ".join(r[c]) if isinstance(r[c], list) else r[c]) for c in cols])
    return out / "report.html"


def _cell(v):
    """Stop spreadsheet programs running scraped text as a formula."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v
