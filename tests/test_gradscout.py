from datetime import date
from types import SimpleNamespace

import pytest

from gradscout import collect, engine, report, text
from gradscout.collect import Item
from gradscout.net import Client, SourceError

TODAY = date(2026, 12, 28)


class Fake:
    def __init__(self, body="", data=None):
        self.body, self.data, self.calls = body, data, []

    def page(self, url):
        self.calls.append(url)
        return SimpleNamespace(text=self.body, content=self.body.encode())

    def api(self, method, url, **kw):
        self.calls.append((url, kw))
        return self.data


@pytest.mark.parametrize("title,body,ok", [
    ("Fully funded PhD position in coral ecology", "", True),
    ("My lab is recruiting two graduate students for Fall 2027", "", True),
    ("Join us", "We are recruiting PhD students", True),
    ("How do I find a PhD position in ecology?", "", False),
    ("Profile review: PhD position in ecology", "", False),
    ("I'm looking for a PhD position in ecology", "", False),
    ("Got rejected from my PhD position interview", "", False),
    ("Thoughts on coral ecology", "Reefs are nice", False)])
def test_openings_not_advice(title, body, ok):
    assert text.is_opening(title, body) is ok


def test_degrees():
    assert text.degrees("PhD position", "Master's degree required") == {"PhD"}
    assert text.degrees("M.S. and Ph.D. assistantships") == {"PhD", "MS"}
    assert text.degrees("recruiting PhD or Msc students") == {"PhD", "MS"}
    assert text.degrees("Graduate student opportunities") == {"PhD", "MS"}
    assert text.degrees("Several systems and forms") == set()
    assert text.other_job("Postdoctoral researcher") and not text.other_job("PhD or postdoc in optics")


def test_deadline():
    assert text.deadline("Closing date: 12th January 2027") == date(2027, 1, 12)
    assert text.deadline("Apply by Jan 5, 2027. Posted 2026-11-01") == date(2027, 1, 5)
    assert text.deadline("Posted 2026-11-01") is None


def test_relevance():
    full = text.relevance(["microbial ecology"], "PhD in microbial ecology")
    assert full == 100 and text.relevance(["microbial ecology"], "PhD in microbial ecologies of soil") > 80
    assert text.relevance(["microbial ecology"], "PhD in medieval history") == 0


def test_board_cards_stay_separate():
    html = """<body><ul><li><h3><a href="/jobs/1">PhD in microbial ecology</a></h3><p>Deadline: 1 Feb 2027</p></li>
    <li><h3><a href="/jobs/2">PhD in soil carbon</a></h3><p>Deadline: 3 Mar 2027</p><a href="/jobs/2">More</a></li></ul>
    <a href="/about">About</a></body>"""
    a, b = collect.board(Fake(html), {"name": "x", "url": "https://e.org/s?q={q}", "link": r"/jobs/\d+"}, "soil")
    assert (a.url, b.url) == ("https://e.org/jobs/1", "https://e.org/jobs/2")
    assert "Feb" in a.text and "Mar" not in a.text and b.title == "PhD in soil carbon"


def test_feed_and_telegram():
    rss = "<rss><channel><item><title>PhD</title><link>https://e.org/1</link><description>&lt;b&gt;Soil&lt;/b&gt;</description></item></channel></rss>"
    it, = collect.feed(Fake(rss), {"name": "x", "url": "https://e.org/f"}, "")
    assert (it.title, it.text) == ("PhD", "Soil")
    tg = '<div class="tgme_widget_message"><div class="tgme_widget_message_text">PhD position</div><a class="tgme_widget_message_date" href="https://t.me/x/1"><time datetime="2026-12-01T00:00:00+00:00"></time></a></div>'
    it, = collect.telegram(Fake(tg), {"name": "x", "url": "https://t.me/s/x"}, "")
    assert it.url.endswith("/1") and it.posted.startswith("2026-12")


def test_search_filters_and_reports(monkeypatch, tmp_path):
    def fake(client, src, q):
        yield Item("PhD position in soil carbon", "https://e.org/1", src["name"], "Deadline 1 Feb 2027, stipend")
        yield Item("PhD position in soil carbon old", "https://e.org/2", src["name"], "Deadline 1 Feb 2026")
        yield Item("How to get a PhD position in soil carbon", "https://e.org/3", src["name"])
        yield Item("=PhD position in <script> soil carbon", "javascript:x", src["name"])

    def broken(client, src, q):
        raise KeyError("gone")
        yield

    monkeypatch.setitem(collect.COLLECTORS, "fake", fake)
    monkeypatch.setitem(collect.COLLECTORS, "broken", broken)
    data = {"sources": [{"name": "A", "kind": "fake", "region": "world", "social": True},
                        {"name": "B", "kind": "broken", "region": "world"}]}
    items, cov = engine.search(None, data, ["soil carbon"], today=TODAY)
    assert {i.url for i in items} == {"https://e.org/1", "javascript:x"}
    assert [c["status"] for c in cov] == ["ok", "error"]
    html = report.write(tmp_path, ["soil carbon"], items, cov, [], TODAY).read_text()
    assert "<script> soil" not in html and 'href="javascript' not in html
    assert "'=PhD" in (tmp_path / "results.csv").read_text(encoding="utf-8-sig")


def test_dedupe_merges_sources():
    t = "Fully funded PhD position in soil carbon dynamics at Example"
    one, = engine.dedupe([Item(t, "https://a.org/1", "A"), Item(t, "https://b.org/9", "B")])
    assert one.also_on == ["B"] or one.also_on == ["A"]


def test_leads():
    nsf = {"response": {"award": [{"id": "1", "title": "Soil", "pdPIName": "Lee", "awardeeName": "U"}]}}
    it, = collect.nsf(Fake(data=nsf), {"name": "NSF", "url": "u"}, "soil")
    assert it.kind == "lead" and it.title == "Lee: Soil"
    g = {"awardList": [{"awardListItem": {"projectTitle": "Soil", "uiPath": "/p/1", "leadOrgName": "U", "startDate": "2026-10-01T00:00:00Z"}},
                       {"awardListItem": {"projectTitle": "Taken", "uiPath": "/p/2", "grantCategory": "Studentship"}}]}
    it = list(collect.gtr(Fake(data=g), {"name": "G", "url": "u"}, "soil"))[0]
    assert it.url.endswith("/p/1") and it.posted == "2026-10-01"


def test_deadline_without_year():
    assert text.deadline("Closes 12 Jan Save", TODAY) == date(2027, 1, 12)
    assert text.deadline("Closes 20 Dec", TODAY) == date(2026, 12, 20)
    assert text.deadline("Closes 24 Feb 2028", TODAY) == date(2028, 2, 24)


def test_old_undated_and_filled_posts_are_dropped():
    def ok(**kw):
        src = {"needs_date": kw.pop("needs_date", False)}
        return engine.assess(Item("PhD position in soil carbon", "u", "s", **kw), src, ["soil carbon"],
                             {"PhD"}, TODAY, 40, 270)
    assert ok(posted="2026-12-01") and ok()
    assert not ok(posted="2010-03-25") and not ok(needs_date=True)
    assert not ok(text="This position has been filled")
    assert not ok(posted="2026-08-19", text="Apply by 18 Sep")  # year comes from the post


def test_roundup_is_split():
    tg = ('<div class="tgme_widget_message"><div class="tgme_widget_message_text">New 1. PhD Position in Law '
          '2. Postdoc in Soil 3. PhD Position in Soil</div><a class="tgme_widget_message_date" href="https://t.me/x/1"></a></div>')
    items = list(collect.telegram(Fake(tg), {"name": "x", "url": "https://t.me/s/x"}, ""))
    assert [i.title for i in items] == ["PhD Position in Law", "Postdoc in Soil", "PhD Position in Soil"]


def test_missing_keys_are_reported(monkeypatch):
    for k in ("BRAVE_API_KEY", "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)
    for s in engine.load_sources()["sources"]:
        if s["kind"] in ("reddit", "brave"):
            assert engine.run_source(None, s, ["soil"])[1]["status"] == "needs key"


def test_robots_respected(monkeypatch):
    c = Client(delay=0)
    monkeypatch.setattr(c, "_send", lambda m, u, **k: SimpleNamespace(status_code=200, text="User-agent: *\nDisallow: /jobs"))
    with pytest.raises(SourceError) as e:
        c.page("https://e.org/jobs/1")
    assert e.value.status == "disallowed"
