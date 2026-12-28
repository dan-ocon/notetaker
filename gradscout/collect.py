"""Collectors. Each takes (client, source, query) and yields Items."""
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote_plus, unquote, urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup

from .net import SourceError


@dataclass
class Item:
    title: str
    url: str
    source: str
    text: str = ""
    posted: str = ""
    kind: str = "opening"          # or "lead"
    org: str = ""
    deadline: str = ""
    degrees: list = field(default_factory=list)
    score: int = 0
    funding: str = ""
    warnings: list = field(default_factory=list)
    also_on: list = field(default_factory=list)
    new: bool = True


def clean(html):
    return re.sub(r"\s+", " ", BeautifulSoup(html or "", "lxml").get_text(" ")).strip()


def fill(template, query):
    return template.replace("{q}", quote_plus(query))


def _key(url):
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path, p.query if re.search(r"\bid=", p.query, re.I) else "", ""))


def board(client, src, query):
    """Any listing page: find links that look like jobs and read the card around each."""
    for suffix in ["", *src.get("more", [])]:
        found = list(_cards(client, src, fill(src["url"], query) + suffix))
        yield from found
        if not found:
            break


def _cards(client, src, url):
    soup = BeautifulSoup(client.page(url).text, "lxml")
    pattern = re.compile(src["link"])
    links = {}
    for a in soup.find_all("a", href=True):
        full = urljoin(url, a["href"])
        if pattern.search(full):
            links.setdefault(_key(full), []).append(a)
    matching = {id(a) for group in links.values() for a in group}
    for href, group in links.items():
        a = max(group, key=lambda x: len(x.get_text(strip=True)))
        title = clean(str(a)) or a.get("title", "")
        own, card = {id(x) for x in group}, a
        for parent in a.parents:
            if parent.name in ("body", "html", "[document]"):
                break
            if any(id(x) in matching and id(x) not in own for x in parent.find_all("a")):
                break
            if parent.find(["form", "input", "nav"]) and len(parent.get_text()) > 600:
                break  # page furniture: it echoes the search terms
            card = parent
        heading = card.find(["h1", "h2", "h3", "h4", "h5", "h6"])
        if len(title) < 12 and heading:
            title = clean(str(heading))
        if src.get("title_from_url"):  # EvolDir files: Place.TopicInCamelCase
            title = re.sub(r"[._-]+|(?<=[a-z])(?=[A-Z])", " ", unquote(href.rsplit("/", 1)[-1])).strip()
        title = re.sub(r"^View details\s+", "", title)
        text = clean(str(card))[:3000]
        posted = re.search(src["date"], text) if src.get("date") else None
        if title:
            yield Item(title[:250], href, src["name"], text, posted.group(0) if posted else "")


def page(client, src, query):
    """A single page listing openings as prose, split at headings, rows or list items."""
    url = fill(src["url"], query)
    soup = BeautifulSoup(client.page(url).text, "lxml")
    for block in soup.select(src.get("blocks", "tr, li, article, p")):
        text = clean(str(block))
        if len(text) < 40 or block.find(["tr", "li", "article"]):
            continue
        posted = ""
        if src.get("id_date"):  # ecophys-jobs.org anchors end in the month posted: msu0826
            anchor = block.find("a", id=True) or block.find_previous("a", id=True)
            m = re.search(r"(\d\d)(\d\d)$", anchor["id"]) if anchor else None
            posted = f"20{m[2]}-{m[1]}-01" if m else ""
            url = f"{url.split('#')[0]}#{anchor['id']}" if anchor else url
        a = block.find("a", href=re.compile("^http"))
        link = urljoin(url, a["href"]) if a else url
        yield Item(text[:140], link, src["name"], text[:3000], posted)


def feed(client, src, query):
    url = fill(src["url"], query)
    try:
        root = ET.fromstring(client.page(url).content)
    except ET.ParseError as e:
        raise SourceError("error", "feed is not valid XML") from e
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        vals, link = {}, ""
        for c in node:
            tag = c.tag.rsplit("}", 1)[-1]
            if tag == "link":
                link = link or c.get("href") or (c.text or "").strip()
            else:
                vals[tag] = "".join(c.itertext())
        body = vals.get("encoded") or vals.get("content") or vals.get("description") or vals.get("summary", "")
        if link:
            yield Item(clean(vals.get("title")), urljoin(url, link), src["name"], clean(body)[:3000],
                       vals.get("pubDate") or vals.get("published") or vals.get("updated", ""))


def telegram(client, src, query):
    url = fill(src["url"], query)
    soup = BeautifulSoup(client.page(url).text, "lxml")
    for msg in soup.select(".tgme_widget_message"):
        body, when = msg.select_one(".tgme_widget_message_text"), msg.select_one("a.tgme_widget_message_date")
        if body and when:
            text, stamp = clean(str(body)), when.find("time")
            # Round-ups number many positions in one message; judge each separately.
            entries = re.split(r"(?:^|\s)\d{1,2}\.\s+", text)[1:]
            for entry in entries if len(entries) > 2 else [text]:
                yield Item(entry[:140], when["href"], src["name"], entry[:3000],
                           stamp.get("datetime", "") if stamp else "")


def bluesky(client, src, query):
    for degree in ("PhD position", "graduate student recruiting"):
        data = client.api("GET", src["url"], params={"q": f"{query} {degree}", "limit": 50, "sort": "latest"})
        for p in data.get("posts", []):
            text, handle = p["record"].get("text", ""), p["author"]["handle"]
            yield Item(text[:140], f"https://bsky.app/profile/{handle}/post/{p['uri'].rsplit('/', 1)[-1]}",
                       src["name"], text, p["record"].get("createdAt", ""), org=handle)


def reddit(client, src, query):
    cid, secret = os.getenv("REDDIT_CLIENT_ID"), os.getenv("REDDIT_CLIENT_SECRET")
    if not (cid and secret):
        raise SourceError("needs key", "set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET (Reddit must approve access)")
    token = client.api("POST", "https://www.reddit.com/api/v1/access_token", auth=(cid, secret),
                       data={"grant_type": "client_credentials"}).get("access_token")
    if not token:
        raise SourceError("blocked", "Reddit refused the credentials")
    for sub in [None, *src["subreddits"]]:
        path = f"/r/{sub}/search" if sub else "/search"
        q = f'({query}) AND (PhD OR "graduate student" OR masters) AND (position OR recruiting OR hiring OR funded)'
        data = client.api("GET", "https://oauth.reddit.com" + path, headers={"Authorization": f"Bearer {token}"},
                          params={"q": q, "sort": "new", "t": "year", "limit": 100, "restrict_sr": int(bool(sub))})
        for child in data.get("data", {}).get("children", []):
            d = child["data"]
            yield Item(d["title"], "https://www.reddit.com" + d["permalink"], src["name"],
                       d.get("selftext", "")[:3000], str(_utc(d["created_utc"])), org=f"r/{d['subreddit']}")


def _utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).date()


def stackexchange(client, src, query):
    since = int(datetime.now(timezone.utc).timestamp()) - 365 * 86400
    for site in src["sites"]:
        params = {"q": f"{query} position", "site": site, "fromdate": since, "sort": "creation",
                  "order": "desc", "pagesize": 50, "filter": "withbody"}
        if os.getenv("STACKEXCHANGE_KEY"):
            params["key"] = os.environ["STACKEXCHANGE_KEY"]
        for q in client.api("GET", src["url"], params=params).get("items", []):
            yield Item(clean(q["title"]), q["link"], src["name"], clean(q.get("body"))[:3000],
                       str(_utc(q["creation_date"])), org=site)


def brave(client, src, query):
    """Indexed web search: the route to lab pages, blogs and forum posts."""
    key = os.getenv("BRAVE_API_KEY")
    if not key:
        raise SourceError("needs key", "set BRAVE_API_KEY to search lab pages, blogs, Reddit and LinkedIn")
    for template in src["queries"]:
        q = template.replace("{q}", query).replace("{year}", str(next_intake()))
        data = client.api("GET", src["url"], params={"q": q, "count": 20, "freshness": "py"},
                          headers={"X-Subscription-Token": key, "Accept": "application/json"})
        for r in data.get("web", {}).get("results", []):
            yield Item(clean(r["title"]), r["url"], src["name"], clean(r.get("description")),
                       r.get("page_age", ""), org=urlsplit(r["url"]).netloc)


def next_intake(today=None):
    today = today or date.today()
    return today.year + (today.month >= 7)


def inspire(client, src, query):
    data = client.api("GET", src["url"], params={"q": query, "size": 100, "sort": "mostrecent"})
    for h in data.get("hits", {}).get("hits", []):
        m = h["metadata"]
        ranks = " ".join(m.get("ranks", []))
        if not re.search("PHD|MASTER", ranks) or m.get("status", "open") != "open":
            continue
        kind = " / ".join(n for k, n in (("PHD", "PhD"), ("MASTER", "Master")) if k in ranks)
        yield Item(f"{m['position']} ({kind})", f"https://inspirehep.net/jobs/{h['id']}", src["name"],
                   clean(m.get("description"))[:3000], h.get("created", ""),
                   org=", ".join(i.get("value", "") for i in m.get("institutions", [])),
                   deadline=m.get("deadline_date", ""))


# Leads: people with new money or recent papers. They have NOT advertised an opening.

def _lead(src, person, org, title, url, text, posted):
    return Item(f"{person}: {title}", url, src["name"], text[:3000], posted, "lead", org)


def nsf(client, src, query):
    start = (date.today() - timedelta(days=540)).strftime("%m/%d/%Y")
    for offset in (1, 26, 51):
        data = client.api("GET", src["url"], params={
            "keyword": f'"{query}"' if " " in query else query, "dateStart": start, "rpp": 25, "offset": offset,
            "printFields": "id,title,pdPIName,awardeeName,startDate,expDate,abstractText"})
        awards = data.get("response", {}).get("award", [])
        for a in awards:
            yield _lead(src, a.get("pdPIName", "Unknown PI"), a.get("awardeeName", ""), a.get("title", ""),
                        f"https://www.nsf.gov/awardsearch/showAward?AWD_ID={a['id']}",
                        a.get("abstractText", ""), a.get("startDate", ""))
        if len(awards) < 25:
            break


def nih(client, src, query):
    year = date.today().year
    data = client.api("POST", src["url"], json={
        "criteria": {"advanced_text_search": {"operator": "and", "search_field": "projecttitle,terms,abstracttext",
                                              "search_text": query},
                     "fiscal_years": [year, year + 1], "award_types": ["1"]},
        "limit": 100, "offset": 0})
    for r in data.get("results", []):
        yield _lead(src, r.get("contact_pi_name") or "Unknown PI", (r.get("organization") or {}).get("org_name") or "",
                    r.get("project_title", ""), f"https://reporter.nih.gov/project-details/{r['appl_id']}",
                    r.get("abstract_text") or "", (r.get("project_start_date") or "")[:10])


def scholar(client, src, query):
    year = date.today().year
    key = os.getenv("SEMANTIC_SCHOLAR_API_KEY")
    data = client.api("GET", src["url"], headers={"x-api-key": key} if key else {}, params={
        "query": query, "year": f"{year - 1}-", "limit": 50,
        "fields": "title,abstract,url,publicationDate,authors.name,authors.affiliations"})
    for p in data.get("data", []):
        if p.get("authors"):
            a = p["authors"][-1]
            yield _lead(src, a.get("name") or "Unknown", ", ".join(a.get("affiliations") or []), p["title"],
                        p["url"], p.get("abstract") or "", p.get("publicationDate") or "")


def gtr(client, src, query):
    """UKRI awards. The search response has no investigator names; the linked page does."""
    for n in (1, 2, 3):
        awards = client.api("GET", src["url"], params={
            "query": query, "page": n, "size": 100, "sortfield": "startDate", "sortorder": "D"}).get("awardList", [])
        for a in (w.get("awardListItem", {}) for w in awards):
            if a.get("grantCategory") != "Studentship" and a.get("projectStatus", "Active") == "Active":
                org = a.get("leadOrgName", "")
                yield _lead(src, org or "UKRI award", org, a.get("projectTitle", ""),
                            "https://gtr.ukri.org" + (a.get("uiPath") or f"/find-research-and-innovation/project/{a.get('id', '')}"), "", (a.get("startDate") or "")[:10])
        if not awards:
            break


COLLECTORS = {f.__name__: f for f in (board, page, feed, telegram, bluesky, reddit, stackexchange, brave,
                                      inspire, nsf, nih, scholar, gtr)}
