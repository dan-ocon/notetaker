# gradscout

Give it a research interest. It searches job boards, field-specific lists, social channels and grant
databases for PhD and master's openings, then writes a ranked report.

```
pip install .
gradscout "microbial ecology" "soil carbon"
gradscout "robot learning" --degree phd --region europe
```

Results go to `results/`: `report.html` (filterable), `results.csv` and `results.json`. Later runs mark new items.
Use two- or three-word interests: most boards require every word to match.

## What it separates

- **Advertised openings.** Past deadlines, old posts, postdocs and faculty jobs are removed.
  On Reddit, Stack Exchange, blogs and social channels, requests for application advice are removed too.
- **People to contact.** Many places are never advertised, so it lists researchers with recent grants or papers
  on the topic. These people have **not** said they are recruiting.
- **Source coverage.** Every run shows which sources worked, failed or refused automated access.
- **Search these yourself.** Links for sites it does not search automatically, such as LinkedIn and X.

## Optional keys (environment variables)

| Variable | Adds |
|---|---|
| `BRAVE_API_KEY` | Lab pages and blogs, plus indexed Reddit, LinkedIn and Google Groups posts |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET` | Direct Reddit search; Reddit must approve API access |
| `STACKEXCHANGE_KEY` | A higher daily request limit |
| `SEMANTIC_SCHOLAR_API_KEY` | Reliable paper search; the shared free limit is often used up |

## Adding sources

Pass `--sources mine.json`, using the same shape as `gradscout/sources.json`. Most listing sites need only a
search URL and a pattern for job links:

```json
{"sources": [{"name": "My board", "kind": "board", "region": "world",
  "url": "https://example.edu/jobs?q={q}", "link": "/jobs/\\d+"}]}
```

`kind` can also be `feed` (RSS or Atom), `page` (one page of prose listings) or `telegram`.

## Limits

No tool can see every opening. The program obeys `robots.txt` and does not bypass logins or bot checks.
EURAXESS forbids automated job searches, and FindAPhD, FindAMasters, Academic Positions and ScholarshipDb
turned away automated requests when tested, so the report links to a ready-made search on each instead.
Relevance, degree and deadline are read by pattern matching, so confirm each listing on the university's site.

Tests: `python -m pytest`
