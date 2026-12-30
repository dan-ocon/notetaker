import email.message
import mailbox
from datetime import date
from types import SimpleNamespace

import pytest

from gradscout import campus, collect, engine, text
from gradscout.net import SourceError

TODAY = date(2026, 12, 28)
SITE = {
    "https://www.uni.edu/": '<h1>Uni</h1><a href="/athletics">Athletics</a><a href="/wfc">Wildlife and Conservation</a>',
    "https://www.uni.edu/wfc": '<h1>Department of Wildlife Conservation</h1><a href="/wfc/people">Faculty</a>',
    "https://www.uni.edu/wfc/people": '<h1>Wildlife Faculty</h1><a href="https://smithlab.weebly.com/">Smith Lab website</a>'
                                      '<a href="https://twitter.com/x">lab twitter</a>',
    "https://smithlab.weebly.com/": '<h1>Smith Lab</h1><a href="/join.html">Join us</a><a href="/blog">Blog</a>',
    "https://smithlab.weebly.com/join.html": "<h1>Join</h1><p>I am recruiting a PhD student to study lynx for Fall 2027.</p>",
}


class Web:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def page(self, url):
        self.asked.append(url)
        if url not in self.pages:
            raise SourceError("error", "HTTP 404")
        return SimpleNamespace(text=self.pages[url], url=url, content=self.pages[url].encode())

    def sitemaps(self, url):
        return []


def test_scan_reaches_lab_site_and_skips_noise():
    web = Web(SITE)
    r = campus.scan(web, ("US", "Uni", "https://www.uni.edu/"), today=TODAY)
    offer, = r["offers"]
    assert offer["url"] == "https://smithlab.weebly.com/join.html" and offer["state"] == "active"
    assert not any("athletics" in u or "twitter" in u for u in web.asked)


def test_scan_reports_dead_site():
    assert campus.scan(Web({}), ("US", "Gone", "https://gone.edu/"), today=TODAY)["status"] == "error"


def test_run_resumes_and_feeds_search(tmp_path, monkeypatch):
    db = str(tmp_path / "c.db")
    monkeypatch.setattr(campus, "universities", lambda c=None: [("US", "Uni", "https://www.uni.edu/")])
    args = dict(client=Web(SITE), workers=1, today=date.today(), progress=lambda *_: None)
    monkeypatch.setattr(text, "next_intake", lambda today=None: 2027)
    assert campus.run(db, **args) == (1, 1)
    assert campus.run(db, **args) == (0, 0)
    assert campus.reread(db) == 1
    monkeypatch.setenv("GRADSCOUT_CAMPUS_DB", db)
    item, = collect.campus(None, {"name": "Labs", "db": ""}, "")
    assert engine.assess(item, {}, ["wildlife"], {"PhD"}, date.today(), 40, 270) or item.score < 40
    assert "PhD" in item.title and item.org == "linked from Uni, US" and "recruiting now" in item.note


@pytest.mark.parametrize("line,state", [
    ("I am looking for motivated graduate students interested in bat ecology.", "standing"),
    ("We are currently seeking an MSc student for a funded project.", "active"),
    ("Two fully funded PhD positions are available, apply by 1 February 2027.", "active"),
    ("Se busca estudiante de doctorado para trabajar en ecología de anfibios.", "standing"),
    ("Convocatoria abierta: beca de maestría en conservación, fecha límite 15 de enero de 2027.", "active"),
    ("Contrato predoctoral financiado en biodiversidad de ríos.", "active"),
    ("I am not accepting graduate students for Fall 2027.", None),
    ("We are recruiting PhD students for Fall 2024.", None),
    ("Convocatoria 2026 de ingreso al doctorado.", None),
    ("PhD position available. This position has been filled.", None),
    ("Applications for the PhD position closed: deadline 1 December 2026.", None),
    ("No hay plazas de doctorado disponibles.", None),
    ("The main professional opportunities for this doctoral programme are teaching.", None),
    ("We are always looking for qualified Post-Doctoral Research Associates.", None),
    ("Awards up to $600 to support travel opportunities for graduate students.", None),
    ("Admisiones de posgrado", None),
    ("I currently do not have funding to recruit graduate students.", None),
    ("I do not currently have funding available to recruit a new PhD student for FA27.", None),
    ("We are not planning to accept new graduate students at this time.", None),
    ("Excited to welcome new Master's student Payton to our lab", None),
    ("If you are looking for a PhD position, see our jobs page.", None),
    ("The lab is currently accepting M.S. students. Undergraduates can earn a bachelor's here too.", "active"),
    ("I am recruiting M.Sc. and Ph.D. students to join my lab.", "standing"),
    ("I typically do not accept new graduate students without funding.", None),
    ("The college offers scholarship opportunities for graduate students.", None),
    ("She received her PhD in 2010 and studies wildlife.", None)])
def test_recruiting(line, state):
    found = text.recruiting([line], TODAY)
    assert (found[2] if found else None) == state


def test_spanish_matches_english_interests():
    assert text.relevance(["conservation"], "Doctorado en conservación de la biodiversidad") == 100
    assert text.relevance(["environmental science"], "Maestría en Ciencias Ambientales") >= 85
    assert text.relevance(["fisheries"], "Tesis sobre recursos pesqueros") >= 85
    assert text.degrees("Beca de Maestría y Doctorado") == {"MS", "PhD"}
    assert text.deadline("Fecha límite: 15 de enero de 2027") == date(2027, 1, 15)


def test_mailbox_digest(tmp_path, monkeypatch):
    m = email.message.EmailMessage()
    m["Subject"], m["Date"] = "ECOLOG-L Digest", "Mon, 21 Dec 2026 10:00:00 +0000"
    line = "\n" + "-" * 30 + "\n"
    m.set_content("Topics" + line + "Subject: PhD position in owl ecology\n\nWe have a funded PhD position. https://owl.edu/a"
                  + line + "Subject: How do I find a PhD position?\n\nHelp" + line)
    box = mailbox.mbox(tmp_path / "m.mbox")
    box.add(m)
    box.flush()
    monkeypatch.setenv("GRADSCOUT_MBOX", str(tmp_path / "m.mbox"))
    items = list(collect.mailbox(None, {"name": "Mail"}, ""))
    kept = [i for i in items if engine.assess(i, {"social": True}, ["ecology"], {"PhD"}, TODAY, 40, 270)]
    assert [(i.title, i.url) for i in kept] == [("PhD position in owl ecology", "https://owl.edu/a")]


def test_mailbox_needs_setup(monkeypatch):
    for k in ("MBOX", "IMAP_HOST", "IMAP_USER", "IMAP_PASSWORD", "IMAP_FOLDER"):
        monkeypatch.delenv(f"GRADSCOUT_{k}", raising=False)
    with pytest.raises(SourceError):
        list(collect.mailbox(None, {"name": "Mail"}, ""))


def test_pipermail():
    root = "https://l.org/pipermail/x/"
    web = Web({root: '<a href="2026-December/thread.html">T</a>',
               root + "2026-December/thread.html": '<a href="001.html">[X] PhD position in ferns</a><a href="002.html">Seminar</a>',
               root + "2026-December/001.html": "<i>Mon Dec 21 10:00:00 CET 2026</i><pre>Funded PhD position</pre>"})
    it, = collect.pipermail(web, {"name": "L", "url": root}, "")
    assert (it.title, it.posted) == ("PhD position in ferns", "2026-12-21")


def test_university_list():
    rows = campus.universities()
    countries = {r[0] for r in rows}
    assert len(rows) > 4000 and countries == set(campus.ENGLISH + campus.SPANISH)
    names = " ".join(r[1] for r in rows)
    for n in ("Montana State University", "Universidad Nacional Autónoma de México", "University of Exeter", "Doñana"):
        assert n in names


def test_flat_archive_page_gets_dates():
    page = ('<div><h3><a href="/msg1.html">[M] Funded PhD on seals</a></h3><div>2026-12-01</div><p>Text one</p>'
            '<h3><a href="/msg2.html">[M] M.S. opportunity with bats</a></h3><div>2026-11-01</div></div>')
    a, b = collect.board(Web({"https://m.org/s": page}), {"name": "M", "url": "https://m.org/s", "link": r"/msg\d",
                                                         "date": r"\d{4}-\d\d-\d\d"}, "")
    assert (a.posted, b.posted) == ("2026-12-01", "2026-11-01") and "2026-11" not in a.text
    assert text.is_opening(a.title) and text.is_opening(b.title)
    assert text.deadline("PhD assistantship, Nov 1 deadline", TODAY) == date(2026, 11, 1)


def test_link_scores_favour_departments_and_labs():
    s = lambda a, u, topical=False, off=False: campus.link_score(a, u, topical, off)
    assert s("Ecology", "https://u.edu/ecology/") > s("Departments", "https://u.edu/departments") > s("Research", "https://u.edu/research")
    assert s("Join the lab", "https://u.edu/ecology/smith/join", True) > s("Ecology", "https://u.edu/ecology/")
    assert s("Dr Fisher", "https://u.edu/english/fisher.xml") <= 0 and s("Ecology", "https://u.edu/ecology.pdf") <= 0
    assert s("Ecology seminar", "https://u.edu/news/ecology") <= 0
    assert s("Lab website", "https://jones.weebly.com/", True, True) > 0 >= s("Sponsor", "https://acme.com/", True, True)


def test_redirect_stays_on_https():
    from gradscout.net import _Session
    resp = SimpleNamespace(is_redirect=True, url="https://u.edu/a/index.html", headers={"location": "http://u.edu/a/"})
    assert _Session().get_redirect_target(resp) == "https://u.edu/a/"
    resp.url = "https://u.edu/a/"
    assert _Session().get_redirect_target(resp) == "http://u.edu/a/"  # would loop; let it go


def test_colleague_posts_count_as_openings():
    assert text.is_opening("My colleague Ana Ruiz is recruiting a PhD student in fire ecology")
    assert text.is_opening("Sharing for a friend", "My collaborator at UBC has a funded MSc spot on salmon")
    assert text.is_opening("Mi colega busca estudiante de doctorado en humedales")
    assert not text.is_opening("My colleague asked: how do I find a PhD position?")


def test_unread_universities_are_listed(tmp_path, monkeypatch):
    store = campus.Store(tmp_path / "c.db")
    store.save(("CA", "Alberta", "https://www.ualberta.ca/"), campus.scan(Web({}), ("CA", "Alberta", "https://none.ca/"), today=TODAY), TODAY)
    monkeypatch.setattr(campus, "universities", lambda c=None: [("CA", "Alberta", "https://www.ualberta.ca/")])
    rows = campus.unread(tmp_path / "c.db")
    from gradscout import report
    assert "site%3Aualberta.ca" in report._unread(rows)
