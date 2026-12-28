"""Interpret listing text: relevance, degree, deadline, and whether it is an opening."""
import re
from datetime import date

STOP = set("a an and the of in on for to with using from by at or its into".split())
SUFFIXES = ("ational", "ations", "ation", "ical", "ists", "ist", "ies", "ing", "ics", "ial",
            "ic", "al", "es", "y", "s", "e")


def stem(word):
    for s in SUFFIXES:
        if word.endswith(s) and len(word) - len(s) >= 4:
            return word[: -len(s)]
    return word


def tokens(text):
    return [stem(w) for w in re.findall(r"[a-z0-9+#]+", text.lower()) if w not in STOP]


def relevance(interests, title, body=""):
    """0-100: best-matching interest, with title hits worth more and phrases a bonus."""
    in_title, in_all = set(tokens(title)), set(tokens(f"{title} {body}"))
    flat = " ".join(tokens(f"{title} . {body}"))
    best = 0
    for interest in interests:
        want = list(dict.fromkeys(tokens(interest)))
        if not want:
            continue
        score = 60 * sum(t in in_all for t in want) / len(want)
        score += 25 * sum(t in in_title for t in want) / len(want)
        if re.search(rf"\b{re.escape(' '.join(want))}\b", flat):
            score += 15
        best = max(best, score)
    return round(best)


PHD = re.compile(r"\b(ph\.?\s?d\.?s?|d\.?phil|doctora(?:l|te|nd\w*)|doktorand\w*|promotion\w*stelle|"
                 r"stipendiat\w*|promovend\w*)\b", re.I)
MS_CASED = re.compile(r"\bM\.?S\.?c?\b|\bMsc\b|\bMRes\b|\bMPhil\b|\b[Mm]aster'?s?\b")
GRAD = re.compile(r"\bgraduate (?:student|research|assistant|position|opportunit)\w*", re.I)
OTHER = re.compile(r"\b(post-?\s?doc\w*|professor\w*|lecturer|faculty position|research fellow|"
                   r"technician|undergraduate|head of)\b", re.I)


def degrees(title, body=""):
    """Degrees offered. The title decides when it names one."""
    for text in (title, body):
        found = set()
        if PHD.search(text):
            found.add("PhD")
        if MS_CASED.search(text):
            found.add("MS")
        if found:
            return found
    return {"PhD", "MS"} if GRAD.search(f"{title} {body}") else set()


def other_job(title):
    """True for postdoc, faculty and staff jobs that offer no graduate place."""
    return bool(OTHER.search(title)) and not (PHD.search(title) or MS_CASED.search(title)
                                              or GRAD.search(title))


OFFER = re.compile(
    r"\b(?:(?:is|are|am|'m|'re) (?:currently |actively |now )?(?:recruiting|hiring|seeking|looking for|"
    r"accepting)|we have (?:an? |\w+ )?(?:open|funded|fully)|position\w* (?:is |are )?(?:available|open)|"
    r"(?:open|funded|available|new) (?:\w+[ -]){0,4}(?:position|studentship|assistantship|opening)|"
    r"(?:ph\.?d\.?|doctoral|msc?|master'?s|graduate)(?: \w+){0,2} (?:position|studentship|opening|"
    r"opportunit|assistantship|vacanc)\w*|(?:join|joining) (?:my|our) (?:lab|group|team)|"
    r"(?:recruiting|hiring|seeking) (?:\w+[ -]){0,4}(?:ph\.?d|graduate|master|msc?|doctoral))", re.I)
ADVICE = re.compile(
    r"(\?\s*$|^\s*(?:how|what|why|should|is it|am i|can i|do i|does|has anyone|where|when|which)\b|"
    r"\b(?:profile review|chance me|my chances|got (?:accepted|rejected|in)|advice|tips|rejection|"
    r"statement of purpose|\bsop\b|decision results|interview (?:tips|experience)|vent|rant|"
    r"i(?:'m| am) (?:looking|searching|applying)|seeking (?:a |an )?(?:advisor|supervisor)|"
    r"how to (?:apply|find|get|write))\b)", re.I)


def is_opening(title, body=""):
    """For general forums and blogs: someone offers a place, not asks for help."""
    return not ADVICE.search(title.strip()) and bool(OFFER.search(f"{title}\n{body}"))


MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_M = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATE = re.compile(rf"(\d{{4}})-(\d\d)-(\d\d)|(\d{{1,2}})(?:st|nd|rd|th)?\s+{_M},?\s+(\d{{4}})|"
                  rf"{_M}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", re.I)
CUE = re.compile(r"deadline|closing|closes|clos(?:e|ing) date|apply by|applications? (?:are )?due|expires", re.I)


def _date(m):
    g = m.groups()
    try:
        if g[0]:
            return date(int(g[0]), int(g[1]), int(g[2]))
        if g[3]:
            return date(int(g[5]), MONTHS[g[4].lower()], int(g[3]))
        return date(int(g[8]), MONTHS[g[6].lower()], int(g[7]))
    except ValueError:
        return None


NO_YEAR = re.compile(rf"^\W*(?:on\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\s+{_M}(?!,?\s+\d{{4}})|"
                     rf"^\W*(?:on\s+)?{_M}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?!\d|,?\s+\d{{4}})", re.I)


def deadline(text, today=None):
    """Latest date shortly after a deadline cue. A date with no year gets the nearest one
    that is at most two months past."""
    today = today or date.today()
    found = []
    for cue in CUE.finditer(text):
        m = DATE.search(text[cue.end(): cue.end() + 70])
        if m and (d := _date(m)):
            found.append(d)
        elif m := NO_YEAR.search(text[cue.end(): cue.end() + 40]):
            day, month = (m[1], m[2]) if m[1] else (m[4], m[3])
            for year in (today.year - 1, today.year, today.year + 1):
                try:
                    d = date(year, MONTHS[month.lower()], int(day))
                except ValueError:
                    continue
                if (today - d).days <= 60:
                    found.append(d)
                    break
    return max(found, default=None)


def filled(text):
    return bool(re.search(r"\b(?:position|studentship|assistantship)s? (?:has been |have been |is |are |now )*"
                          r"(?:filled|closed)\b|\(filled\)|no longer accepting", text, re.I))


def funding(text):
    if re.search(r"self[- ]fund\w*( only| project|$)|no funding", text, re.I):
        return "self-funded"
    if re.search(r"fully[- ]funded|stipend|assistantship|studentship|tuition (?:waiver|remission|covered)|"
                 r"salary|scholarship|funded", text, re.I):
        return "funding mentioned"
    return ""


def warnings(text):
    out = []
    if re.search(r"(?:application|processing|registration|visa) fee .{0,40}(?:pay|send|transfer)|"
                 r"western union|gift card|cashier'?s check", text, re.I):
        out.append("asks for money")
    if re.search(r"[\w.+-]+@(?:gmail|outlook|hotmail|yahoo)\.", text, re.I):
        out.append("personal email address; verify on the university site")
    return out
