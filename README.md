# gradscout

Searches job boards, university and lab websites, email lists, social channels and grant databases for PhD and
master's openings, then writes a ranked report. With no interest given, it searches conservation and environmental
science. It reads English and Spanish.

```
pip install .
gradscout-scan --minutes 120      # visit university and lab sites; rerun to continue where it stopped
gradscout                         # search everything and write the report
gradscout "stream restoration" "amphibians" --degree ms
```

Results go to `results/`: `report.html` (filterable), `results.csv` and `results.json`. Later runs mark new items.
Use short interests: most boards require every word to match.

## University and lab sites

`gradscout-scan` works through 6,598 universities and environmental research institutes in the main English-speaking
countries, English-speaking Africa and the Caribbean, Spain, Latin America and Equatorial Guinea. On each site it finds
the environmental departments, follows them to faculty and lab pages (including lab sites hosted elsewhere), and keeps
pages that say they are recruiting. Pages about past years, filled positions and closed calls are dropped.

It stores progress in `campus.db`, spreads work across countries, and rescans a site after 21 days. The first full scan
took about an hour on four processor cores, run as four parts:

```
for i in 1 2 3 4; do gradscout-scan --minutes 180 --part $i/4 & done; wait
```

Other options: `--country ES --country MX` (or `ENGLISH`, `SPANISH`), `--pages` for depth, `--retry` to revisit sites that
failed to load, and `--reread` to judge the saved pages again without visiting any site.

Many universities refuse automated visits. The program does not work around that; the report lists each one with a
web search limited to its site.

The list is `gradscout/data/universities.csv`. US universities come from the federal IPEDS 2024 data; the rest comes from
[ROR](https://ror.org), a public registry of research organisations (CC0), and the npm package `universities` (MIT).
Seminaries, community colleges and similar are left out, as are India, Pakistan and the Philippines.
`departments.txt` holds direct links to well-known conservation departments.

## Email lists

See [EMAIL_LISTS.md](EMAIL_LISTS.md) for lists searched automatically, lists worth joining, and how to let the program
read the ones you join.

## What it separates

- **Advertised openings.** Past deadlines, old posts, postdocs and faculty jobs are removed.
  On Reddit, Stack Exchange, blogs and social channels, requests for application advice are removed too.
- **Labs that welcome students.** University pages with an open invitation but no date or specific place.
- **People to contact.** Many places are never advertised, so it lists researchers with recent grants or papers
  on the topic. These people have **not** said they are recruiting.
- **Source coverage.** Every run shows which sources worked, failed or refused automated access.
- **Search these yourself.** Links for sites it does not search automatically, such as LinkedIn and X.

## LinkedIn

LinkedIn requires a login and prohibits scraping, so the program never visits it. With `BRAVE_API_KEY` set, it searches
public posts through a web index, including ones where people share a colleague's opening. The report also links to
LinkedIn searches, newest first, to open in your own account.

## Optional keys (environment variables)

| Variable | Adds |
|---|---|
| `BRAVE_API_KEY` | Lab pages and blogs, plus indexed Reddit, LinkedIn and Google Groups posts |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | Direct Reddit search; Reddit must approve API access |
| `STACKEXCHANGE_KEY` | A higher daily request limit |
| `SEMANTIC_SCHOLAR_API_KEY` | Reliable paper search; the shared free limit is often used up |

## Adding sources

Pass `--sources mine.json`, using the same shape as `gradscout/data/sources.json`. Most listing sites need only a
search URL and a pattern for job links:

```json
{"sources": [{"name": "My board", "kind": "board", "region": "world",
  "url": "https://example.edu/jobs?q={q}", "link": "/jobs/\\d+"}]}
```

`kind` can also be `feed` (RSS or Atom), `page` (one page of prose listings), `pipermail` (public Mailman archive)
or `telegram`.

## Limits

No tool can see every opening. The program obeys `robots.txt` and does not bypass logins or bot checks.
EURAXESS forbids automated job searches, and FindAPhD, FindAMasters, Academic Positions and ScholarshipDb
turned away automated requests when tested, so the report links to a ready-made search on each instead.
Relevance, degree and deadline are read by pattern matching, so confirm each listing on the university's site.

Tests: `python -m pytest`
