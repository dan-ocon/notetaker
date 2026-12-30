"""Interpret listing text (English and Spanish): relevance, degree, deadline, and whether it is
an opening."""
import re
import unicodedata
from datetime import date

STOP = set("a an and the of in on for to with using from by at or its into "
           "de del la las el los y e en para con por un una al".split())
SUFFIXES = ("aciones", "acion", "ales", "icos", "icas", "ico", "ica", "ias", "ia", "ational", "ations", "ation", "ical", "ists", "ist", "ies", "ing", "ics", "ial",
            "ic", "al", "es", "y", "s", "e")


def stem(word):
    for s in SUFFIXES:
        if word.endswith(s) and len(word) - len(s) >= 4:
            return word[: -len(s)]
    return word


def plain(text):
    """Lower case without accents."""
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def tokens(text):
    return [stem(w) for w in re.findall(r"[a-z0-9+#]+", plain(text)) if w not in STOP]


# Spanish words that count as a match for an English interest. Words that already share a stem
# (ecology/ecologia, conservation/conservacion) need no entry.
SPANISH = {stem(k): {stem(w) for w in v.split()} for k, v in {
    "environment": "ambiente ambiental medioambiente medioambiental", "environmental": "ambiental ambiente medioambiental",
    "science": "ciencia ciencias", "sciences": "ciencias", "wildlife": "fauna silvestre vida",
    "forest": "bosque bosques forestal", "forestry": "forestal bosque", "soil": "suelo suelos",
    "water": "agua hidrico hidrologia", "freshwater": "dulceacuicola agua rios", "marine": "marino marina",
    "ocean": "oceano oceanografia", "coastal": "costero costera litoral", "fisheries": "pesca pesquero pesquerias",
    "fish": "peces pez", "bird": "aves ornitologia", "birds": "aves", "plant": "planta plantas vegetal",
    "wetland": "humedal humedales", "river": "rio rios", "climate": "clima climatico", "change": "cambio",
    "restoration": "restauracion", "biodiversity": "biodiversidad", "sustainability": "sostenibilidad sustentabilidad",
    "resource": "recurso recursos", "resources": "recursos", "natural": "natural naturales", "management": "gestion manejo",
    "landscape": "paisaje", "species": "especie especies", "ecosystem": "ecosistema ecosistemas",
    "biology": "biologia", "geography": "geografia"}.items()}


def _has(token, present):
    return token in present or not present.isdisjoint(SPANISH.get(token, ()))


def relevance(interests, title, body=""):
    """0-100: best-matching interest, with title hits worth more and phrases a bonus."""
    in_title, in_all = set(tokens(title)), set(tokens(f"{title} {body}"))
    flat = " ".join(tokens(f"{title} . {body}"))
    best = 0
    for interest in interests:
        want = list(dict.fromkeys(tokens(interest)))
        if not want:
            continue
        score = 60 * sum(_has(t, in_all) for t in want) / len(want)
        score += 25 * sum(_has(t, in_title) for t in want) / len(want)
        if re.search(rf"\b{re.escape(' '.join(want))}\b", flat):
            score += 15
        best = max(best, score)
    return round(best)


PHD = re.compile(r"\b(ph\.?\s?d\.?s?|d\.?phil|doctora(?:l|te|nd\w*)|doktorand\w*|promotion\w*stelle|"
                 r"stipendiat\w*|promovend\w*|doctorad\w*|predoctoral\w*)\b", re.I)
MS_CASED = re.compile(r"\bM\.?S\.?c?\b|\bMsc\b|\bMRes\b|\bMPhil\b|\b[Mm]aster'?s?\b|\b[Mm]aestr[ií]as?\b|\b[Mm]ag[ií]ster\b|\b[Mm]áster(?:es)?\b")
GRAD = re.compile(r"\bgraduate (?:student|research|assistant|position|opportunit)\w*|\b(?:posgrado|postgrado|tesista)s?\b", re.I)
OTHER = re.compile(r"\b(post?-?\s?doc\w*|professor\w*|lecturer|faculty position|research fellow|"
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
    r"(?:ph\.?d\.?|doctoral|m\.?sc?\.?|master'?s?|graduate)(?: \w+){0,2} (?:position|studentship|opening|"
    r"opportunit|assistantship|vacanc|advert|scholarship|project)\w*|funded (?:ph\.?d|m\.?sc?|master)\w*|(?:join|joining) (?:my|our) (?:lab|group|team)|"
    r"(?:colleague|friend|collaborator|supervisor|advisor|colega|compañer[oa])s? .{0,80}(?:recruit|hiring|seeking|looking for|"
    r"has an?|have an?|busca|ofrece)\w* .{0,60}(?:ph\.?d|m\.?sc?|master|graduate|doctora|maestr|tesis)|"
    r"(?:recruiting|hiring|seeking) (?:\w+[ -]){0,4}(?:ph\.?d|graduate|master|msc?|doctoral)|"
    r"(?:se busca|buscamos|se ofrece|ofrecemos|oferta|convoca|contrato|beca|plaza|vacante)\w*(?: [^\s.]+){0,8} "
    r"(?:doctora\w+|predoctoral\w*|maestr[ií]a|m[aá]ster|mag[ií]ster|tesis|tesista|posgrado|postgrado))", re.I)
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
CUE = re.compile(r"deadline|closing|closes|clos(?:e|ing) date|apply by|applications? (?:are )?due|expires|fecha limite|plazo|hasta el|cierre|vence", re.I)
LEADING = re.compile(rf"{_M}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s*(\d{{4}})?\s+(?:application\s+)?deadline", re.I)
MESES = dict(zip("ene feb mar abr may jun jul ago sep oct nov dic".split(), MONTHS))
FECHA = re.compile(rf"(\d{{1,2}}) de ({'|'.join(MESES)})[a-z]*(?: del? (\d{{4}}))?")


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
    text = FECHA.sub(lambda m: f"{m[1]} {MESES[m[2]]} {m[3] or ''}", plain(text))
    text = LEADING.sub(lambda m: f"deadline {m[2]} {m[1]} {m[3] or ''};", text)  # "Nov 1 deadline"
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


# Openings on university and lab pages, which are prose rather than listings.
_DEG = (r"(?:ph\.?\s?d\.?s?|doctoral|doctorate|m\.?\s?sc?\.?|master'?s?|graduate (?:research )?(?:student|assistant|position)\w*|"
        r"postgraduate|hdr|doctorad\w+|predoctoral\w*|doctorand\w+|maestr[ií]a|m[aá]ster|mag[ií]ster|tesistas?|"
        r"tesis (?:de|doctoral)|posgrado|postgrado)")
_PLACE = r"(?!\s+(?:degrees?|programme|studies|level|education|committee|dissertation|thes[ei]s|research associate))"
_WHO = (r"(?:students?|candidates?|applicants?|researchers?|assistants?|positions?|studentships?|assistantships?|projects?|"
        r"openings?|opportunit\w+|estudiantes?|candidat[oa]s?|tesistas?|becari[oa]s?)")
_VERB = (r"(?:recruit(?:ing|s)?|seek(?:ing|s)?|look(?:ing|s)? for|hiring|accepting|taking on|search(?:ing|es) for|"
         r"accepts? (?:applications|new|graduate|phd|ms)|positions? (?:is |are )?(?:currently |now )?(?:available|open) for|"
         r"openings? for|invit(?:e|es|ing) applications (?:for|from)|"
         r"welcom(?:e|es|ing) (?:applications|inquiries|enquiries|prospective|motivated|new|expressions)|"
         r"busca(?:mos|n|ndo)?|se ofrecen?|ofrecemos|seleccionar\w*|interesad[oa]s en (?:hacer|realizar))")
# Students who are themselves looking are not a lab that is.
_NOT_SEEKERS = "".join(rf"(?<!{w} )" for w in (
    "students", "student", "you", "you are", "you're", "those", "candidates", "applicants", "anyone", "individuals", "graduates",
    "who are", "professionals", "people", "are you", "degree", "if you are", "be", "of"))
RECRUIT = re.compile(
    # "I am recruiting a PhD student", "invites applications for two MSc positions", "buscamos tesista"
    rf"(?<![\w-]){_NOT_SEEKERS}{_VERB}\b[^.!?]{{0,90}}?(?<![\w-]){_DEG}(?!\w){_PLACE}(?:[^.!?]{{0,45}}?\b{_WHO}\b)?|"
    # "PhD positions are available", "MS assistantship open"
    rf"(?<![\w-]){_DEG}(?!\w){_PLACE}[^.!?]{{0,40}}?\b(?:positions?|openings?|studentships?|assistantships?|projects?|vacanc\w+|"
    rf"opportunit\w+)\b[^.!?]{{0,30}}?\b(?:available|open|advertised|vacant|for (?:fall|autumn|spring|summer|20\d\d))\b|"
    # "fully funded PhD position", "funded MSc project"
    rf"\b(?:funded|open|available) (?:[\w&/-]+ ){{0,4}}?(?<![\w-]){_DEG}(?!\w){_PLACE}[^.!?]{{0,30}}?\b(?:positions?|openings?|"
    rf"studentships?|assistantships?|projects?|opportunit\w+)\b|"
    rf"\b(?:contratos?|becas?|plazas?|vacantes?|ofertas?|convocatorias?)\b[^.!?]{{0,50}}?\b(?:predoctoral\w*|doctora(?:do|l|nd\w+)|"
    rf"tesis (?:de|doctoral)|tesistas?|maestr[ií]a|mag[ií]ster|m[aá]ster|posgrado|postgrado)\b",
    re.I)
CLOSED = re.compile(
    r"\bnot (?:currently |presently |actively |typically )?(?:be )?(?:(?:planning|going) to accept|accept\b|eligible|(?:currently |presently )?have (?:any )?(?:funded|funding|open|available|space)|accepting|recruiting|taking|looking|seeking|hiring|able to)|"
    r"\bno (?:longer|open|available|current|vacan|new|graduate|phd)\w*[^.]{0,30}(?:position|opening|accepting|vacanc|student)|"
    r"\b(?:position|opening|studentship|vacancy)\w* (?:has|have|is|are) (?:now |been |already )*(?:filled|closed)|\bfilled\b|"
    r"\bno hay (?:plazas|vacantes|convocatorias)|\b(?:plazo|convocatoria|inscripci[oó]n\w*|postulaci[oó]n\w*)[^.]{0,25}"
    r"(?:cerrad|finalizad|vencid|concluid)", re.I)
# Money or rules for students already enrolled, and talk about past graduates.
NOT_PLACE = re.compile(
    r"\b(?:travel (?:grant|support|award|opportunit|fund)|to attend|conference|awards? up to|confirmation of registration|"
    r"rarely accept|graduates (?:go|have gone|find|work)|employability|alumni|grade point|coursework|currently enrolled|"
    r"already enrolled|estudiantes regulares|career opportunit|job opportunit|professional opportunit|post opportunit|"
    r"undergraduate research (?:assist|opportun)|movilidad|egresad|scholarship opportunit|underrepresented|under-represented|"
    r"students are (?:funded|supported)|visit the following|making a gift|typically do not|funding opportunit|"
    r"opportunities for (?:current |all |our )?(?:graduate |phd )?students(?: to|:)|(?:excited|happy|pleased|delighted) to welcome|welcome new [^.:]{0,30}students?:|by time of hire|summer fellowship|if you choose this route|while working as|as a graduate student|scholarships? for|taught|"
    r"switzer|internship|honou?r society|study abroad|double degree|dual degree|bachelor'?s?|continuing education|"
    r"teaching (?:opportunit|assistantships? are)|counsel|licenciatura|high school)", re.I)
# An undated invitation counts only in a lab's own voice, or as a plain heading.
VOICE = re.compile(r"\b(?:i|i'm|we|we're|my|our|lab|group|busco|buscamos|nuestro|laboratorio|grupo|se busca)\b|"
                   r"positions? available|open(?:ings)? (?:positions?|ph|ms|grad|for)|position description", re.I)
NOW = re.compile(r"\b(?:currently|now|actively|immediate|fully[- ]funded|funded|stipend|deadline|apply by|"
                 r"fecha l[ií]mite|plazo|abierta|actualmente|financiad[ao])\b", re.I)


def next_intake(today=None):
    today = today or date.today()
    return today.year + (today.month >= 7)


def stale(text, today=None):
    """True if every year mentioned belongs to an intake that has gone."""
    today = today or date.today()
    years = {int(y) for y in re.findall(r"\b(20[012]\d)\b", text)}
    if not years or max(years) > today.year:
        return False
    if max(years) < today.year:
        return True
    return today.month >= 9 and bool(re.search(
        rf"\b(?:fall|autumn|spring|summer|start\w*|begin\w*|admission\w*|entry|convocatoria|ingreso|semestre|curso|otoño)"
        rf"\b[^.]{{0,40}}{today.year}", text, re.I))


def recruiting(lines, today=None):
    """Find recruiting statements in a page's lines of text.

    Returns (first statement, surrounding text, "active" or "standing"), or None. Active means the
    wording is current: a coming intake year, a live deadline, or words such as "currently".
    """
    today = today or date.today()
    hits = []
    for n, line in enumerate(lines):
        m = RECRUIT.search(line)
        if not m:
            continue
        near = line[max(0, m.start() - 300): m.end() + 500]  # some pages are one long line
        around = " ".join([*(x[-200:] for x in lines[max(0, n - 1): n]), near, *(x[:300] for x in lines[n + 1: n + 3])])
        start = max(line.rfind(". ", 0, m.start()) + 1, 0)
        stop = line.find(". ", m.end())
        stop = min(m.end() + 60, stop if stop > 0 else len(line))
        if NOT_PLACE.search(line[start:stop]) or CLOSED.search(around) or stale(around, today) or other_job(line[:200]):
            continue
        due = deadline(around, today)
        if due and due < today:
            continue
        sentence = line[start: start + 220].strip()
        live = bool(due or str(next_intake(today)) in around or NOW.search(line))
        if not live and not VOICE.search(line):
            continue
        hits.append((live, sentence, around))
    if not hits:
        return None
    hits.sort(key=lambda h: not h[0])
    return hits[0][1], " ".join(dict.fromkeys(h[2] for h in hits[:4]))[:2000], "active" if hits[0][0] else "standing"
