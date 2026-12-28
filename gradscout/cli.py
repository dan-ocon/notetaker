import argparse
import json
import os
from datetime import date
from pathlib import Path

from . import campus, report
from .engine import load_sources, search
from .net import Client

# Used when no interest is given.
CONSERVATION = ["conservation", "wildlife", "biodiversity", "ecology", "restoration ecology", "environmental science",
                "natural resources", "fisheries", "forestry", "marine biology"]


def main(argv=None):
    p = argparse.ArgumentParser(prog="gradscout", description="Find PhD and master's openings for a research interest.")
    p.add_argument("interest", nargs="*", help='one or more interests, e.g. "microbial ecology" "soil carbon"; default: conservation and environmental science')
    p.add_argument("--scan", type=float, metavar="MINUTES", help="first scan university and lab sites for this long")
    p.add_argument("--degree", choices=["phd", "ms", "both"], default="both")
    p.add_argument("--region", action="append", choices=["us", "uk", "europe"],
                   help="repeatable; worldwide sources always run, and their results are not filtered by region")
    p.add_argument("--no-leads", action="store_true", help="skip researchers with recent grants or papers")
    p.add_argument("--min-score", type=int, default=40, help="relevance cut-off, 0-100 (default 40)")
    p.add_argument("--max-age", type=int, default=270, help="drop posts older than this many days (default 270)")
    p.add_argument("--sources", help="JSON file with extra sources, same shape as sources.json")
    p.add_argument("--out", default="results")
    a = p.parse_args(argv)
    raw = a.interest or CONSERVATION
    interests = list(dict.fromkeys(s.strip() for r in raw for s in r.split(",") if s.strip()))
    if not interests:
        p.error("give at least one research interest")
    want = {"phd": ["PhD"], "ms": ["MS"], "both": ["PhD", "MS"]}[a.degree]
    data = load_sources(a.sources)
    if a.scan:
        campus.run(minutes=a.scan)
    items, coverage = search(
        Client(), data, interests, want, a.region, not a.no_leads, a.min_score, a.max_age,
        progress=lambda r: print(f"  {r['status']:<10} {r['source']}: {r['kept']} kept of {r['found']} {r['detail']}", flush=True))
    seen_file = Path(a.out) / "seen.json"
    seen = set(json.loads(seen_file.read_text())) if seen_file.exists() else set()
    for i in items:
        i.new = i.url not in seen
    database = os.getenv("GRADSCOUT_CAMPUS_DB", "campus.db")
    missed = campus.unread(database) if os.path.exists(database) else ()
    path = report.write(a.out, interests, items, coverage, data["manual"], date.today(), missed)
    seen_file.write_text(json.dumps(sorted(seen | {i.url for i in items})))
    standing = sum(i.note.startswith("standing") for i in items)
    n = sum(i.kind == "opening" for i in items) - standing
    failed = sum(r["status"] not in ("ok", "partial", "empty") for r in coverage)
    close = sum(i.kind == "opening" and i.score >= report.CLOSE and not i.note.startswith("standing") for i in items)
    print(f"\n{n} openings ({close} close matches), {standing} labs with open invitations, {len(items) - n - standing} people to contact, {sum(i.new for i in items)} new. "
          f"{failed} of {len(coverage)} sources could not be searched.\nReport: {path.resolve()}")
    return 1 if failed == len(coverage) else 0
