"""Run every source, then filter, rank and de-duplicate."""
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from importlib.resources import files
from pathlib import Path

from . import text
from .collect import COLLECTORS, fill
from .net import SourceError


LEAD_AGE = 550  # days since a grant started or a paper appeared


def load_sources(extra=None):
    data = json.loads(files(__package__).joinpath("data/sources.json").read_text())
    if extra:
        more = json.loads(Path(extra).read_text())
        data["sources"] += more.get("sources", [])
        data["manual"] += more.get("manual", [])
    for s in data["sources"]:
        if s.get("kind") not in COLLECTORS:
            raise ValueError(f"source {s.get('name')!r} has unknown kind {s.get('kind')!r}")
    return data


def run_source(client, src, interests):
    """Return (items, status row). A failing source never stops the others."""
    items, problems = [], []
    fixed = src["kind"] in ("board", "page", "feed", "telegram", "campus", "pipermail", "mailbox") and "{q}" not in src.get("url", "")
    queries = interests[:1] if fixed else interests
    for q in queries:
        try:
            items += _query(client, src, q)
        except SourceError as e:
            problems.append((e.status, str(e)))
            if e.status in ("needs key", "needs setup", "not scanned", "disallowed", "blocked", "rate limited"):
                break
        except Exception as e:  # a site changed shape; report it and carry on
            problems.append(("error", f"{type(e).__name__}: {e}"))
    if problems:
        status, detail = problems[0]
        if items:
            status = "partial"
    else:
        status, detail = ("ok", "") if items else ("empty", "no results, or the page layout changed")
    return items, {"source": src["name"], "status": status, "found": len(items), "detail": detail,
                   "link": fill(src.get("page_url") or src.get("url", ""), interests[0])}


def _query(client, src, q):
    collector = COLLECTORS[src["kind"]]
    got = list(collector(client, src, q))
    words = q.split()
    if len(got) < 10 and len(words) > 1 and src["kind"] == "board" and "{q}" in src["url"]:
        for word in words:  # boards require every word, so widen; ranking removes the noise
            if len(word) > 4:
                got += collector(client, src, word)
    return got


def parse_when(value):
    value = str(value or "").strip()
    for parse in (lambda v: datetime.fromisoformat(v.replace("Z", "+00:00")).date(),
                  lambda v: datetime.strptime(v, "%m/%d/%Y").date(),
                  lambda v: parsedate_to_datetime(v).date()):
        try:
            return parse(value)
        except (ValueError, TypeError, IndexError):
            pass
    return None


def assess(item, src, interests, want, today, min_score, max_age):
    """Fill in the item's details. Returns False if it should be dropped."""
    body = f"{item.title}\n{item.text}"
    item.score = text.relevance(interests, item.title, item.text)
    when = parse_when(item.posted)
    item.posted = str(when) if when else ""
    if item.score < min_score:
        return False
    if item.kind == "lead":
        return not when or (today - when).days <= LEAD_AGE
    if src.get("needs_date") and not when:
        return False
    if when and (today - when).days > max_age:
        return False
    if text.other_job(item.title) or text.filled(body):
        return False
    if src.get("social") and not text.is_opening(item.title, item.text):
        return False
    found = text.degrees(item.title, item.text)
    if not found:
        default = src.get("degree")
        found = {"PhD", "MS"} if default == "any" else {default} if default else set()
    if not found & want:
        return False
    item.degrees = sorted(found)
    due = parse_when(item.deadline) or text.deadline(body, when or today)
    item.deadline = str(due) if due else ""
    if due and due < today:
        return False
    item.funding, item.warnings = text.funding(body), text.warnings(body)
    return True


def dedupe(items):
    seen, out = {}, []
    for it in sorted(items, key=lambda i: (-i.score, -len(i.text))):
        url = re.sub(r"^https?://(www\.)?|/$", "", it.url)
        title = " ".join(re.findall(r"\w+", it.title.lower()))
        keys = [(it.kind, url, title)] + ([(it.kind, title)] if len(title) > 45 else [])
        twin = next((seen[k] for k in keys if k in seen), None)
        if twin:
            if it.source != twin.source and it.source not in twin.also_on:
                twin.also_on.append(it.source)
        else:
            out.append(it)
            seen.update(dict.fromkeys(keys, it))
    return out


def search(client, data, interests, want=("PhD", "MS"), regions=None, leads=True, min_score=40,
           max_age=270, today=None, progress=lambda row: None):
    today, want = today or date.today(), set(want)
    chosen = [s for s in data["sources"]
              if (leads or not s.get("lead"))
              and (not regions or s["region"] in regions or s["region"] == "world")]
    kept, coverage = [], []
    with ThreadPoolExecutor(24) as pool:
        jobs = {pool.submit(run_source, client, s, interests): s for s in chosen}
        for job in as_completed(jobs):
            src, (items, row) = jobs[job], job.result()
            good = [i for i in items if assess(i, src, interests, want, today, min_score, max_age)]
            row["kept"] = len(good)
            kept += good
            coverage.append(row)
            progress(row)
    names = [s["name"] for s in chosen]
    coverage.sort(key=lambda r: names.index(r["source"]))
    ranked = sorted(dedupe(kept), key=lambda i: (-i.score, i.deadline or "9999"))
    return ranked, coverage
