"""Visit university sites and find departments, lab pages and openings.

For each university this follows the most promising links first (environmental departments, then
labs and "join us" pages) within a page budget. Findings go in a SQLite file, so a scan can stop
and resume, and later scans start from pages that were useful before.
"""
import argparse
import csv
import heapq
import re
import sqlite3
import threading
import time
import zlib
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import date, timedelta
from importlib.resources import files
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

from lxml import html as lxml_html

from . import text
from .net import Client, SourceError

ENGLISH = "US GB IE CA AU NZ ZA JM TT BB BS BZ GY MT SG HK BW GH KE MW NA NG TZ UG ZM ZW FJ PG".split()
SPANISH = "ES MX AR CO CL PE EC VE BO PY UY CR PA GT HN SV NI CU DO PR GQ".split()

# Matched against unaccented lower-case link text and paths.
TOPIC = re.compile(
    r"ecolog|environment|conserv(?!ator|ative)|wildlife|biodivers|natural.?resourc|forest|fisher(?:y|ies)|marine|ocean|"
    r"sustainab|climate|zoolog|botan|biolog|life.?scien|earth.?scien|geograph|wetland|rangeland|entomolog|"
    r"ornitholog|agricultur|ambient|recursos.?natural|biodiversid|fauna|bosque|pesquer|"
    r"sostenib|sustentab|geograf|agronom|agrari|ciencias.?de.?la.?(?:vida|tierra)|oceanograf")
CORE = re.compile(r"ecolog|environment|conserv(?!ator|ative)|wildlife|biodivers|natural.?resourc|forest|fisher(?:y|ies)|marine|"
                  r"ambient|recursos.?natural|fauna|pesquer")
OPENING = re.compile(
    r"opportunit|opening|vacanc|join.?(?:us|the|our|my)|prospective|position|assistantship|studentship|"
    r"phd.?project|project.?list|available.?project|work.?with|recruit|scholarship|oportunidad|convocatoria|vacante|\bbecas?\b|unete|"
    r"trabaja.?con|\btesis\b|ofertas?.?(?:de.?)?(?:empleo|trabajo|contrato|tesis)|predoctoral|plazas")
LAB = re.compile(r"\blabs?\b|laborator|research.?group|\bgroups?\b|people|faculty|staff|directory|profil|professor|"
                 r"grupos?.?de.?investigacion|profesor|academicos|investigador|docentes|personal")
GRAD = re.compile(r"graduate|postgrad|research.?degree|doctora|\bphd|master|\bmsc?\b|posgrado|maestria|magister")
GATEWAY = re.compile(r"departments?\b|colleges|schools\b|academics|faculties|facultades|departamentos|escuelas|a-z|"
                     r"graduate (?:programs|school|studies)|areas of study|centers|centros|institutos|posgrados?\b|postgrados?\b")
STRUCTURE = re.compile(r"academics|departments?|schools|colleges|facult|research|programs?|escuelas?|departamento|"
                       r"institutos?|centros?|investigacion|\bareas\b")
SKIP = re.compile(
    r"undergrad(?!uate-and)|pregrado|\blog.?in\b|signin|calendar|athletic|alumni|donat|giving|librar|bibliotec|parking|"
    r"housing|commencement|/tag/|/author/|replytocom|share=|print=|feed/?$|wp-json|mailto:|javascript:|tel:|"
    r"\.(?:pdf|docx?|pptx?|xlsx?|jpe?g|png|gif|zip|mp4|ics|xml|css|js)(?:$|\?)|privacy|cookie|accessib|"
    r"nursing|enfermeria|medicin|legislation|facultysenate|(?:grad|graduate).?students?/(?!index|prospective|open|join)\w|emerit|adjunct|"
    r"administrative.?staff|bachelor|\bminors?\b|certificate|handbook|audit|occupational|ounav|green.?lab|recycl|/20(?:0\d|1\d|2[0-4])/|postdoc|high.?school")
NEWS = re.compile(r"\bnews|noticia|/articles?/|/articulos?/|/stories|/story|events?\b|eventos?\b|agenda|press|blog|seminar|/20\d\d/")
# Campus sustainability offices crowd out research departments unless something else says otherwise.
OFFICE = re.compile(r"sustainab|sostenib|sustentab")
UNIT = re.compile(r"school|institut|department|facult|escuela|scien|ciencia|studies|estudios")
OWN_SITE = re.compile(r"\blabs?\b|laborator|research.?(?:group|site|page)|\bgroup\b|grupo|web.?(?:site|page)|homepage|pagina|\bsitio")
NOT_LABS = re.compile(
    r"(?:facebook|twitter|instagram|linkedin|youtube|google|researchgate|orcid|flickr|tiktok|vimeo|apple|microsoft|adobe|"
    r"doi|wikipedia|nih|nsf|amazon|eventbrite|zoom|bsky|threads|wordpress|wa|whatsapp|omniupdate|academicworks|x|t|bit)\.(?:com|org|gov|app|net|me|co|ly|us)$")
HOSTED_LABS = re.compile(r"(?:sites\.google|weebly|wixsite|wordpress|github|squarespace|netlify|blogspot|strikingly)\.")
SECOND_LEVEL = {"ac", "edu", "co", "org", "gob", "gov", "com", "net", "nat"}


def base_domain(host):
    parts = host.lower().split(":")[0].split(".")
    keep = 3 if len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL else 2
    return ".".join(parts[-keep:])


def canonical(url):
    """A key for spotting repeats; http and https count as one page."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        return ""
    query = "" if re.search(r"utm_|session|sort|filter", p.query) else p.query
    return urlunsplit(("https", p.netloc.lower(), re.sub(r"/{2,}", "/", p.path) or "/", query, ""))


def link_score(anchor, url, topical, offsite):
    """How promising a link is. 0 or less means do not follow it."""
    p = urlsplit(url)
    path = text.plain(unquote(f"{p.netloc} {p.path} {p.query}")).replace("_", "-").strip()
    words = text.plain(anchor)[:150]
    both = f"{words} {path}"
    if SKIP.search(both) or SKIP.search(path):
        return 0
    if NEWS.search(both) and not (OPENING.search(words) and GRAD.search(words)):
        return 0
    topic, opening = bool(TOPIC.search(both)), bool(OPENING.search(both))
    lab, grad = bool(LAB.search(both)), bool(GRAD.search(both))
    if offsite:
        if not (topical and (OWN_SITE.search(f"{words} {p.netloc}") or HOSTED_LABS.search(p.netloc))):
            return 0
        return 9 + 3 * opening
    if topic and OFFICE.search(both) and not (grad or lab or UNIT.search(both) or TOPIC.search(OFFICE.sub("", both))):
        topic = False
        topical = False
    score = 4 * topic + 2 * bool(CORE.search(both)) + (3 * opening + 2 * lab + 2 * grad) * (topic or topical)
    if topical and opening:
        score += 3
    if not score and GATEWAY.search(words):
        score = 5.5
    elif not score and (STRUCTURE.search(words) or grad):
        score = 1.5
    return score - 0.3 * p.path.count("/")


BLOCKS = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "div", "td", "tr", "br", "section", "article", "dd", "dt",
          "blockquote", "ul", "ol", "table"}
DROP = ("script", "style", "noscript", "nav", "footer", "form", "svg", "template")


def read(markup, url):
    """Return (title, lines of main text, [(anchor text, absolute url)])."""
    try:
        doc = lxml_html.fromstring(markup)
    except (ValueError, lxml_html.etree.ParserError, lxml_html.etree.XMLSyntaxError):
        return "", [], []
    base = doc.xpath("string(//base/@href)")
    root = urljoin(url, base) if base else url
    links = []
    for a in doc.iter("a"):
        href = a.get("href")
        if href and not href.startswith(("#", "mailto:", "javascript:", "tel:")):
            try:
                links.append((" ".join((a.text_content() or a.get("title") or "").split())[:200], urljoin(root, href.strip())))
            except ValueError:
                pass
    title = " ".join(doc.xpath("string(//title)").split())
    heading = " ".join(doc.xpath("string(//h1)").split())
    if heading and heading.lower() not in title.lower():
        title = f"{heading} | {title}" if title else heading
    for bad in [e for e in doc.iter(*DROP)]:
        if bad.getparent() is not None:
            bad.drop_tree()
    pieces = []
    for e in doc.iter():
        if not isinstance(e.tag, str):
            if e.tail:
                pieces.append(e.tail)
            continue
        if e.tag in BLOCKS:
            pieces.append("\n")
        if e.text and e.tag != "title":
            pieces.append(e.text)
        if e.tag in BLOCKS and not len(e):
            pieces.append("\n")
        if e.tail:
            pieces.append(("\n" if e.tag in BLOCKS else "") + e.tail)
    lines = [" ".join(x.split()) for x in "".join(pieces).split("\n")]
    return title[:200], [x for x in lines if len(x) > 2], links


SCHEMA = """
create table if not exists uni(url text primary key, name text, country text, status text, pages int, offers int,
                               checked text, detail text);
create table if not exists page(url text primary key, uni text, topical int, parent_topical int, offsite int, title text,
                                lines blob);
create table if not exists offer(url text primary key, uni text, name text, country text, title text, quote text,
                                 body text, state text, first_seen text, checked text);
create index if not exists page_uni on page(uni);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=60)
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def useful(self, uni_url):
        with self.lock:
            return self.db.execute("select url, topical from page where uni=?", (uni_url,)).fetchall()

    def checked(self, retry=False):
        """When each site was last scanned; with retry, sites that failed to load do not count."""
        failed = " where not (pages = 0 and status = 'error')" if retry else ""
        with self.lock:
            return dict(self.db.execute("select url, checked from uni" + failed))

    def save(self, uni, result, today):
        country, name, url = uni
        with self.lock, self.db:
            first = dict(self.db.execute("select url, first_seen from offer where uni=?", (url,)))
            if result["pages"]:  # keep earlier findings if the site was down today
                self.db.execute("delete from offer where uni=?", (url,))
                self.db.execute("delete from page where uni=?", (url,))
            self.db.executemany("insert or replace into page values(?,?,?,?,?,?,?)", [
                (p["url"], url, int(p["topical"]), int(p["parent_topical"]), int(p["offsite"]), p["title"],
                 zlib.compress("\n".join(p["lines"]).encode())) for p in result["useful"].values()])
            self.db.executemany("insert or replace into offer values(?,?,?,?,?,?,?,?,?,?)", [
                (o["url"], url, name, country, o["title"], o["quote"], o["body"], o["state"],
                 first.get(o["url"], str(today)), str(today)) for o in result["offers"]])
            self.db.execute("insert or replace into uni values(?,?,?,?,?,?,?,?)", (
                url, name, country, result["status"], result["pages"], len(result["offers"]), str(today), result["detail"]))


def sitemap_links(client, root, budget=4):
    """Promising URLs from the site's own sitemap."""
    queue, found = list(client.sitemaps(root))[:3], []
    while queue and budget:
        budget -= 1
        try:
            body = client.page(queue.pop(0)).text
        except SourceError:
            continue
        locs = re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]\s]+)", body)
        if "<sitemapindex" in body[:2000]:
            queue += sorted((u for u in locs if not re.search(r"image|video|post_tag|author|event|news", u)),
                            key=lambda u: -link_score("", u, True, False))[:6]
        else:
            found += locs
    scored = ((link_score("", u, False, False), u) for u in found[:60000])
    return heapq.nlargest(12, (s for s in scored if s[0] >= 5))


def opening_on(title, lines, topical, today):
    """The recruiting statement on a page, if it concerns the environment."""
    hit = text.recruiting(lines, today)
    if hit and (topical or CORE.search(text.plain(f"{title} {hit[0]} {hit[1]}"))):
        return hit
    return None


def reread(path, today=None):
    """Judge the saved pages again, for example after the wording rules change. Visits nothing."""
    today = today or date.today()
    store, found = Store(path), 0
    with store.lock, store.db:
        unis = {r[0]: r[1:] for r in store.db.execute("select url, name, country, checked from uni")}
        first = dict(store.db.execute("select url, first_seen from offer"))
        store.db.execute("delete from offer")
        quotes = set()
        for url, uni, topical, title, blob in store.db.execute("select url, uni, topical, title, lines from page").fetchall():
            if uni not in unis:
                continue
            lines = zlib.decompress(blob).decode().split("\n")
            hit = opening_on(title, lines, topical, today)
            if hit and (uni, hit[0]) not in quotes:
                quotes.add((uni, hit[0]))
                name, country, checked = unis[uni]
                store.db.execute("insert or replace into offer values(?,?,?,?,?,?,?,?,?,?)", (
                    url, uni, name, country, title, hit[0], f"{hit[1]} | {' '.join(lines)[:1200]}", hit[2],
                    first.get(url, checked), checked))
                found += 1
    return found


def scan(client, uni, known=(), pages=30, seconds=300, today=None):
    """Crawl one university. Returns its useful pages, openings and a status."""
    today, start = today or date.today(), time.monotonic()
    result = {"useful": {}, "offers": [], "pages": 0, "status": "ok", "detail": ""}
    heap, seen, order, failures, quotes, budget = [], set(), 0, 0, set(), pages

    def push(score, url, topical, depth):
        nonlocal order
        key = canonical(url)
        if key and key not in seen:
            seen.add(key)
            url = url.split("#")[0]
            if secure and url.startswith("http://"):
                url = "https://" + url[7:]
            order += 1
            heapq.heappush(heap, (-score, order, url, topical, depth))

    home, address = None, uni[2]
    for attempt in dict.fromkeys((address.replace("http://", "https://"), address)):
        try:
            home = client.page(attempt)
            break
        except SourceError as e:
            if not result["detail"]:
                result.update(status=e.status, detail=str(e))
    if home is None and (starts := departments(uni[2])):  # the front page may refuse us, a department may not
        for start_page in starts:
            try:
                home = client.page(start_page)
                break
            except SourceError:
                pass
    if home is None:
        return result
    result.update(status="ok", detail="")
    root, secure = home.url, home.url.startswith("https://")
    domains = {base_domain(urlsplit(root).netloc), base_domain(urlsplit(uni[2]).netloc)}
    seen.add(canonical(root))
    for url, topical in known:
        push(20, url, bool(topical), 1)
    for url in departments(uni[2]):
        push(15, url, True, 1)
    if len(read(home.text, home.url)[2]) < 5:  # menus drawn by script; try the usual addresses
        for guess in ("academics", "departments", "colleges", "research", "graduate", "facultades", "investigacion", "posgrado"):
            push(5, urljoin(root, "/" + guess), False, 1)
    for score, url in sitemap_links(client, root):
        push(score, url, False, 1)
    todo = (root, False, 0, home)
    offsite_used, variants = 0, {}
    while todo:
        url, parent_topical, depth, response = todo
        if response is None:
            try:
                response = client.page(url)
            except SourceError as e:
                failures += 1
                result["detail"] = str(e)
        if response is not None:
            result["pages"] += 1
            seen.add(canonical(response.url))
            title, lines, links = read(response.text, response.url)
            here = text.plain(f"{title} {unquote(urlsplit(response.url).path)}")
            off = base_domain(urlsplit(response.url).netloc) not in domains
            topical = bool(TOPIC.search(here)) or (off and parent_topical)
            if topical or parent_topical:
                hit = opening_on(title, lines, topical, today)
                if hit and hit[0] not in quotes:
                    quotes.add(hit[0])  # the same banner can repeat on every page
                    result["offers"].append({"url": response.url, "title": title, "quote": hit[0],
                                             "body": f"{hit[1]} | {' '.join(lines)[:1200]}", "state": hit[2]})
                if hit or (topical and (LAB.search(here) or OPENING.search(here) or GRAD.search(here))):
                    result["useful"][canonical(response.url)] = {
                        "url": response.url, "topical": topical, "parent_topical": parent_topical, "offsite": off,
                        "title": title, "lines": lines[:1500]}
                    if hit or LAB.search(here) or OPENING.search(here):
                        budget = min(budget + 4, pages * 4)  # keep going where labs are turning up
            if depth < 6:
                for anchor, link in links:
                    target = urlsplit(link)
                    if target.scheme not in ("http", "https") or NOT_LABS.search(target.netloc.removeprefix("www.")):
                        continue
                    outside = base_domain(target.netloc) not in domains
                    if off and target.netloc == urlsplit(response.url).netloc:
                        if OPENING.search(text.plain(f"{anchor} {target.path}")) and not SKIP.search(text.plain(link)):
                            push(9, link, True, depth + 1)
                        continue
                    if outside and off:
                        continue
                    score = link_score(anchor, link, topical, outside)
                    if score > 0:
                        push(score, link, topical, depth + 1)
        todo = None
        while heap and result["pages"] + failures < budget and time.monotonic() - start < seconds:
            _, _, url, topical, depth = heapq.heappop(heap)
            where = urlsplit(url)
            if where.query:  # filters and page numbers of one listing
                variants[where.path] = variants.get(where.path, 0) + 1
                if variants[where.path] > 3:
                    continue
            if base_domain(where.netloc) not in domains:
                if offsite_used >= max(10, budget // 2):
                    continue
                offsite_used += 1
            todo = (url, topical, depth, None)
            break
    if not result["useful"] and not result["offers"]:
        result["status"] = "nothing relevant"
    return result


_departments = {}


def departments(uni_url):
    """Known environmental departments of a university, from departments.txt."""
    if not _departments:
        for line in files(__package__).joinpath("data/departments.txt").read_text().split():
            _departments.setdefault(base_domain(urlsplit(line).netloc), []).append(line)
    return _departments.get(base_domain(urlsplit(uni_url).netloc), [])


def unread(path):
    """Universities the last scan could not read: (country, name, url, reason)."""
    with sqlite3.connect(path) as db:
        rows = db.execute("select country, name, url, detail from uni where pages = 0 order by country, name").fetchall()
    listed = {u[2] for u in universities()}
    return [r for r in rows if r[2] in listed]


def universities(countries=None):
    rows = csv.reader(files(__package__).joinpath("data/universities.csv").read_text(encoding="utf-8").splitlines())
    return [tuple(r) for r in rows if not countries or r[0] in countries]


LIKELY = re.compile(r"universi|state|polytechnic|politecnic|institut|A&M|environment|agri|ecolog", re.I)


def run(path="campus.db", minutes=60, countries=None, pages=30, workers=40, client=None, every=21, today=None,
        limit=None, part=(1, 1), retry=False, progress=print):
    """Scan universities not checked in the last `every` days, never-checked ones first."""
    today = today or date.today()
    store = Store(path)
    client = client or Client(delay=1.0, timeout=30 if retry else 12, max_bytes=2_500_000)
    done = store.checked(retry)
    fresh = str(today - timedelta(days=every))
    due = [u for u in universities(countries) if done.get(u[2], "") < fresh]
    # Spread countries evenly, so a scan that is cut short still covers every one of them.
    due.sort(key=lambda u: (done.get(u[2], ""), not LIKELY.search(u[1])))
    rank, position = {}, {}
    for u in due:
        rank[u[0]] = rank.get(u[0], 0) + 1
        position[u] = rank[u[0]]
    sizes = dict(rank)
    due.sort(key=lambda u: (done.get(u[2], ""), position[u] / sizes[u[0]]))
    due = due[:limit][part[0] - 1:: part[1]]
    end, total, offers, finished = time.monotonic() + minutes * 60, len(due), 0, 0

    def work(uni):
        try:
            result = scan(client, uni, store.useful(uni[2]), pages, today=today)
        except Exception as e:  # one odd site must not stop the rest
            result = {"useful": {}, "offers": [], "pages": 0, "status": "error", "detail": f"{type(e).__name__}: {e}"}
        store.save(uni, result, today)
        return result

    progress(f"{total} universities to scan; stopping after {minutes} minutes")
    queue = iter(due)
    with ThreadPoolExecutor(workers) as pool:
        active = set()
        while True:
            while len(active) < workers and time.monotonic() < end and (u := next(queue, None)):
                active.add(pool.submit(work, u))
            if not active:
                break
            ready, active = wait(active, return_when=FIRST_COMPLETED)
            for f in ready:
                finished += 1
                offers += len(f.result()["offers"])
                if finished % 50 == 0:
                    progress(f"  {finished} of {total} universities, {offers} recruiting pages")
    progress(f"Scanned {finished} universities and found {offers} recruiting pages. {total - finished} left to scan.")
    return finished, offers


def main(argv=None):
    p = argparse.ArgumentParser(prog="gradscout-scan", description="Scan university and lab sites for openings.")
    p.add_argument("--minutes", type=float, default=60, help="stop starting new sites after this long; rerun to continue")
    p.add_argument("--country", action="append", help="two-letter code, repeatable; or ENGLISH or SPANISH")
    p.add_argument("--pages", type=int, default=30, help="most pages to read per university (default 30)")
    p.add_argument("--workers", type=int, default=40)
    p.add_argument("--part", default="1/1", metavar="N/M", help="take share N of M, to run M scans side by side")
    p.add_argument("--every", type=int, default=21, help="rescan a site after this many days (default 21)")
    p.add_argument("--db", default="campus.db")
    p.add_argument("--retry", action="store_true", help="also revisit sites that failed to load, more patiently")
    p.add_argument("--reread", action="store_true", help="judge saved pages again without visiting any site")
    a = p.parse_args(argv)
    if a.reread:
        print(f"{reread(a.db)} recruiting pages among those saved")
        return 0
    groups = {"ENGLISH": ENGLISH, "SPANISH": SPANISH}
    countries = {c for x in a.country or [] for c in groups.get(x.upper(), [x.upper()])}
    unknown = countries - set(ENGLISH + SPANISH)
    if unknown:
        p.error(f"no universities listed for {', '.join(sorted(unknown))}")
    share = tuple(int(x) for x in a.part.split("/"))
    if len(share) != 2 or not 1 <= share[0] <= share[1]:
        p.error("--part must look like 1/4")
    run(a.db, a.minutes, countries, a.pages, a.workers, every=a.every, part=share, retry=a.retry)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
