"""Rules-based document classification and field extraction.

This always runs, needs no external service, and produces the baseline every
document gets. Each value carries the page and the exact line it came from so a
person can check it against the original. An optional AI provider (ai.py) can
improve on it, but its output goes through the same human verification.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

# type key -> (label, category, [(phrase, weight)])
DOCUMENT_TYPES: dict[str, tuple[str, str, list[tuple[str, int]]]] = {
    "constitution": ("Church constitution", "legal_constitutional", [
        ("constitution", 4), ("objects", 2), ("dissolution", 3), ("charitable purposes", 3), ("the purposes of the", 2),
        ("powers", 1), ("membership", 1), ("amendments", 1), ("general meeting", 1)]),
    "trust_deed": ("Trust deed", "legal_constitutional", [
        ("trust deed", 5), ("this deed", 3), ("declaration of trust", 4), ("upon trust", 3), ("trustees for the time being", 2)]),
    "trustee_appointment": ("Trustee appointment record", "trustee_information", [
        ("appointment of trustee", 5), ("appointed as a trustee", 4), ("consent to act", 3), ("new trustee", 2)]),
    "trustee_minutes": ("Trustee meeting minutes", "governance", [
        ("minutes", 4), ("present:", 3), ("apologies", 3), ("resolved", 2), ("matters arising", 3), ("chair", 1), ("agenda", 1)]),
    "annual_accounts": ("Annual financial statements", "financial_records", [
        ("statement of financial activities", 5), ("receipts and payments", 4), ("balance sheet", 3),
        ("independent examiner", 4), ("total income", 2), ("total expenditure", 2), ("net assets", 2),
        ("restricted funds", 2), ("unrestricted funds", 2), ("accounts", 1)]),
    "income_expenditure": ("Income and expenditure report", "financial_records", [
        ("income and expenditure", 5), ("surplus", 1), ("deficit", 1)]),
    "bank_statement": ("Bank statement", "financial_records", [
        ("statement of account", 4), ("balance brought forward", 4), ("opening balance", 3), ("closing balance", 3),
        ("sort code", 2), ("paid in", 1), ("paid out", 1)]),
    "property_document": ("Property ownership document", "property_assets", [
        ("title number", 5), ("land registry", 4), ("freehold", 3), ("conveyance", 3), ("registered proprietor", 4)]),
    "lease": ("Lease agreement", "property_assets", [
        ("lease", 3), ("landlord", 3), ("tenant", 3), ("term of years", 4), ("rent", 1)]),
    "safeguarding_policy": ("Safeguarding policy", "safeguarding", [
        ("safeguarding", 4), ("designated safeguarding", 4), ("dbs", 2), ("vulnerable adults", 2), ("children", 1)]),
    "conflict_policy": ("Conflict of interest policy", "governance", [
        ("conflict of interest", 4), ("conflicts of interest", 4), ("declare", 1), ("register of interests", 3)]),
    "insurance_certificate": ("Insurance certificate", "property_assets", [
        ("certificate of insurance", 5), ("policy number", 3), ("insured", 2), ("period of insurance", 4), ("insurer", 2)]),
    "affiliation_certificate": ("Denominational affiliation certificate", "legal_constitutional", [
        ("affiliation", 4), ("in membership with", 4), ("member church", 3), ("certificate of membership", 4), ("union", 1)]),
    "hmrc_evidence": ("HMRC charity recognition evidence", "financial_records", [
        ("hm revenue", 4), ("hmrc", 4), ("charities reference", 4), ("recognised as a charity for tax", 4)]),
    "gift_aid": ("Gift Aid documentation", "financial_records", [
        ("gift aid", 5), ("gift aid declaration", 3), ("taxpayer", 2)]),
    "cc_registration_certificate": ("Charity Commission registration evidence", "legal_constitutional", [
        ("charity commission", 3), ("registered charity number", 5), ("entered in the register", 4)]),
    "annual_report": ("Trustees' annual report", "annual_compliance", [
        ("trustees' annual report", 5), ("trustees annual report", 5), ("structure, governance and management", 4),
        ("objectives and activities", 3), ("public benefit", 2), ("achievements and performance", 3)]),
}
TYPE_LABELS = {k: v[0] for k, v in DOCUMENT_TYPES.items()} | {"other": "Other document"}
TYPE_CATEGORY = {k: v[1] for k, v in DOCUMENT_TYPES.items()} | {"other": "other"}

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], start=1)}
MONTHS |= {m[:3]: i for m, i in list(MONTHS.items())}
DATE_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?,?\s+(\d{4})\b", re.I)
NUM_DATE_RE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
AMOUNT_RE = re.compile(r"\(?-?£?\s?\d{1,3}(?:,\d{3})+(?:\.\d{2})?\)?|\(?-?£\s?\d+(?:\.\d{2})?\)?|(?<![\d/.-])\(?\d{4,}(?:\.\d{2})?\)?(?![\d/])")


@dataclass
class Field:
    key: str
    label: str
    value: object
    confidence: float
    page: int | None = None
    excerpt: str | None = None
    sensitive: bool = False
    verified: bool = True  # rules-based excerpts are the literal source line


@dataclass
class Result:
    doc_type: str
    category: str
    confidence: float
    reason: str
    fields: list[Field] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- parsing helpers

def parse_date(s: str) -> date | None:
    m = DATE_RE.search(s)
    try:
        if m:
            return date(int(m.group(3)), MONTHS[m.group(2).lower().rstrip(".")], int(m.group(1)))
        m = NUM_DATE_RE.search(s)
        if m:  # UK order: day/month/year
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


def parse_amount(s: str) -> Decimal | None:
    neg = s.strip().startswith("(") or "-" in s
    clean = re.sub(r"[^\d.]", "", s)
    try:
        v = Decimal(clean)
    except InvalidOperation:
        return None
    return -v if neg else v


def _lines(pages: list[dict]):
    for p in pages:
        for line in (p.get("text") or "").splitlines():
            if line.strip():
                yield p["page"], line.strip()


def _find_line(pages, patterns: list[str]):
    for page, line in _lines(pages):
        low = line.lower()
        for pat in patterns:
            if re.search(pat, low):
                return page, line
    return None


def _first_amount_after_label(line: str, label_pat: str) -> Decimal | None:
    m = re.search(label_pat, line.lower())
    rest = line[m.end():] if m else line
    for am in AMOUNT_RE.finditer(rest):
        txt = am.group(0)
        if re.fullmatch(r"\(?(19|20)\d{2}\)?", txt.strip()):  # a year heading, not money
            continue
        v = parse_amount(txt)
        if v is not None:
            return v
    return None


def _section(pages, heading_pats: list[str], max_lines: int = 12) -> tuple[int, str, str] | None:
    """Text following a heading line, until a blank-ish next heading."""
    for p in pages:
        lines = [ln.strip() for ln in (p.get("text") or "").splitlines()]
        for i, ln in enumerate(lines):
            low = ln.lower()
            if any(re.match(h, low) for h in heading_pats) and len(ln) < 120:
                body = []
                inline = re.sub(r"^[\d.\s]*[^:]*:\s*", "", ln) if ":" in ln else ""
                if inline and len(inline) > 20:
                    body.append(inline)
                for nxt in lines[i + 1:]:
                    if not nxt:
                        if body:
                            break
                        continue
                    if re.match(r"^(\d+[.)]?\s+)?[A-Z][A-Za-z ,'&]{2,60}$", nxt) and body:
                        break  # next heading
                    body.append(nxt)
                    if len(body) >= max_lines:
                        break
                if body:
                    return p["page"], ln, " ".join(body)
    return None


# ---------------------------------------------------------------- classification

def classify(pages: list[dict], filename: str = "") -> tuple[str, float, str]:
    text = ("\n".join(p.get("text") or "" for p in pages)[:60000] + " " + filename.replace("_", " ")).lower()
    scores: dict[str, tuple[int, list[str]]] = {}
    for key, (_, _, phrases) in DOCUMENT_TYPES.items():
        hits = [ph for ph, _ in phrases if ph in text]
        score = sum(w for ph, w in phrases if ph in text)
        head = text[:400]
        score += sum(2 for ph, w in phrases if w >= 4 and ph in head)  # title-like wording near the top
        if score:
            scores[key] = (score, hits)
    if not scores:
        return "other", 0.2, "No recognisable wording for any known document type."
    ranked = sorted(scores.items(), key=lambda kv: kv[1][0], reverse=True)
    best, (score, hits) = ranked[0]
    runner = ranked[1][1][0] if len(ranked) > 1 else 0
    margin = (score - runner) / score
    conf = round(min(0.95, 0.35 + min(score, 14) / 28 + margin * 0.2), 2)
    label = TYPE_LABELS[best].lower()
    reason = f"Found wording typical of {'an' if label[0] in 'aeiou' else 'a'} {label}: " + ", ".join(f'"{h}"' for h in hits[:5])
    if len(ranked) > 1 and margin < 0.25:
        reason += f". Could also be a {TYPE_LABELS[ranked[1][0]].lower()}."
    return best, conf, reason


# ---------------------------------------------------------------- per-type extraction

def _date_field(pages, key, label, patterns, conf=0.7) -> Field | None:
    hit = _find_line(pages, patterns)
    if hit:
        d = parse_date(hit[1])
        if d:
            return Field(key, label, d.isoformat(), conf, hit[0], hit[1])
    return None


def _constitution(pages) -> list[Field]:
    out = []
    hit = _find_line(pages, [r"name of the (church|charity|organisation) (shall be|is)", r"^name\s*[:\-]", r"shall be (called|known as)"])
    if hit:
        m = re.search(r"(?:shall be|is|called|known as|name\s*[:\-])\s*[\"“']?(.+?)[\"”'.]*(?:\s*\(|$)", hit[1], re.I)
        if m and 3 < len(m.group(1)) < 200:
            out.append(Field("legal_name", "Legal name", m.group(1).strip(" .\"'“”"), 0.75, hit[0], hit[1]))
    for key, label, heads in [
        ("charitable_purposes", "Charitable purposes (objects)", [r"^(\d+[.)]?\s*)?(objects|purposes|charitable purposes|the objects)\b"]),
        ("governing_structure", "Governing structure", [r"^(\d+[.)]?\s*)?(trustees|management|church meeting|governance|membership)\b"]),
        ("trustee_appointment", "Trustee appointment arrangements", [r"^(\d+[.)]?\s*)?(appointment of trustees|appointment and retirement|election of trustees)\b"]),
        ("trustee_powers", "Trustee powers", [r"^(\d+[.)]?\s*)?(powers)\b"]),
        ("financial_provisions", "Financial provisions", [r"^(\d+[.)]?\s*)?(finance|accounts|financial|money and property)\b"]),
        ("dissolution", "Dissolution provisions", [r"^(\d+[.)]?\s*)?(dissolution|winding up)\b"]),
    ]:
        sec = _section(pages, heads)
        if sec:
            out.append(Field(key, label, sec[2][:1500], 0.65, sec[0], sec[1] + " " + sec[2][:200]))
    f = _date_field(pages, "date_adopted", "Date adopted", [r"adopted (on|at)", r"date of adoption", r"this constitution was"])
    if f:
        out.append(f)
    return out


ACCOUNT_LINES = [
    ("total_income", "Total income", [r"total (income|receipts|incoming resources)"]),
    ("total_expenditure", "Total expenditure", [r"total (expenditure|payments|resources expended|outgoings)"]),
    ("total_assets", "Total assets", [r"total (assets|fixed assets and current assets)", r"gross assets"]),
    ("liabilities", "Liabilities", [r"total liabilities", r"creditors[^\n]*within one year", r"^liabilities"]),
    ("net_assets", "Net assets / reserves", [r"net assets", r"total funds", r"total reserves"]),
    ("restricted_funds", "Restricted funds", [r"^restricted funds?", r"total restricted"]),
    ("unrestricted_funds", "Unrestricted funds", [r"^unrestricted funds?", r"total unrestricted", r"general funds?"]),
]


def _accounts(pages) -> list[Field]:
    out = []
    hit = _find_line(pages, [r"(year|period) end(ed|ing)", r"for the year to", r"as at \d"])
    if hit:
        d = parse_date(hit[1])
        if d:
            out.append(Field("financial_year_end", "Financial year end", d.isoformat(), 0.8, hit[0], hit[1]))
    for key, label, pats in ACCOUNT_LINES:
        for page, line in _lines(pages):
            low = line.lower()
            pat = next((p for p in pats if re.search(p, low)), None)
            if pat:
                v = _first_amount_after_label(line, pat)
                if v is not None:
                    out.append(Field(key, label, str(v), 0.7, page, line))
                    break
    return out


def _minutes(pages) -> list[Field]:
    out = []
    f = _date_field(pages, "meeting_date", "Meeting date", [r"minutes of", r"meeting (held|on)", r"^date\s*[:\-]"], 0.75)
    if f:
        out.append(f)
    hit = _find_line(pages, [r"^present\s*[:\-]", r"^attendees\s*[:\-]", r"^in attendance"])
    if hit:
        names = [n.strip(" .") for n in re.split(r",|;| and ", hit[1].split(":", 1)[-1]) if n.strip(" .")]
        out.append(Field("attendees", "Attendees", names, 0.7, hit[0], hit[1], sensitive=True))
    appointed, resigned, resolutions = [], [], []
    for page, line in _lines(pages):
        low = line.lower()
        if re.search(r"appointed (as )?(a )?trustee|elected (as )?(a )?trustee", low):
            appointed.append((page, line))
        if re.search(r"resign|stood down|stepped down|stand down|step down|retired as (a )?trustee", low):
            resigned.append((page, line))
        if re.match(r"^(\d+[.)]?\s*)?(it was )?(resolved|agreed|decided|approved)\b", low) or "resolved that" in low:
            resolutions.append((page, line))
    if appointed:
        out.append(Field("trustees_appointed", "Trustees appointed", [l for _, l in appointed], 0.6, appointed[0][0], appointed[0][1], sensitive=True))
    if resigned:
        out.append(Field("trustees_resigning", "Trustees resigning", [l for _, l in resigned], 0.6, resigned[0][0], resigned[0][1], sensitive=True))
    if resolutions:
        out.append(Field("resolutions", "Decisions and resolutions", [l for _, l in resolutions][:30], 0.6, resolutions[0][0], resolutions[0][1]))
    acc = _find_line(pages, [r"accounts[^.]{0,60}(approved|adopted|received)", r"(approved|adopted)[^.]{0,40}accounts"])
    if acc:
        out.append(Field("accounts_approved", "Accounts approved at this meeting", True, 0.65, acc[0], acc[1]))
    gov = _find_line(pages, [r"constitution[^.]{0,40}(amend|change|revis)", r"(amend|change)[^.]{0,40}constitution"])
    if gov:
        out.append(Field("governance_changes", "Governance changes", gov[1], 0.55, gov[0], gov[1]))
    return out


def _safeguarding(pages) -> list[Field]:
    out = []
    hit = _find_line(pages, [r"designated (safeguarding|person)[^:]*(lead|officer|person|coordinator)?\s*(is|:)", r"safeguarding (lead|officer|coordinator)\s*(is|:)"])
    if hit:
        m = re.search(r"(?:is|:)\s*([A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]+){0,3})", hit[1])
        if m:
            out.append(Field("safeguarding_lead", "Named safeguarding lead", m.group(1).rstrip("."), 0.65, hit[0], hit[1], sensitive=True))
    for key, label, pats in [("policy_review_date", "Policy review date", [r"(next )?review(ed)?( date)?\b", r"review by"]),
                             ("policy_adopted_date", "Policy adopted", [r"adopted", r"approved by"])]:
        f = _date_field(pages, key, label, pats, 0.65)
        if f:
            out.append(f)
    return out


def _insurance(pages) -> list[Field]:
    out = []
    hit = _find_line(pages, [r"policy (number|no)"])
    if hit:
        m = re.search(r"(?:number|no\.?)\s*[:\-]?\s*([A-Z0-9/-]{4,})", hit[1], re.I)
        if m:
            out.append(Field("policy_number", "Policy number", m.group(1), 0.75, hit[0], hit[1]))
    hit = _find_line(pages, [r"^insurer\s*[:\-]", r"insured by", r"underwritten by"])
    if hit:
        out.append(Field("insurer", "Insurer", re.split(r"[:\-]|by", hit[1], maxsplit=1)[-1].strip(), 0.6, hit[0], hit[1]))
    f = _date_field(pages, "expiry_date", "Cover ends", [r"(expiry|expires|renewal date|to\s+\d|until|period of insurance)"], 0.7)
    if f:
        # with "from X to Y" take the later date on the line
        dates = [parse_date(m.group(0)) for m in list(DATE_RE.finditer(f.excerpt)) + list(NUM_DATE_RE.finditer(f.excerpt))]
        dates = [d for d in dates if d]
        if dates:
            f.value = max(dates).isoformat()
        out.append(f)
    return out


def _cc_certificate(pages) -> list[Field]:
    hit = _find_line(pages, [r"registered charity (number|no)", r"charity (number|no)\.?\s*[:\-]?\s*\d"])
    if hit:
        m = re.search(r"\b(\d{6,7}|\d{6,7}-\d)\b", hit[1])
        if m:
            return [Field("charity_number", "Registered charity number", m.group(1), 0.85, hit[0], hit[1])]
    return []


def _affiliation(pages) -> list[Field]:
    out = []
    hit = _find_line(pages, [r"in membership with", r"affiliated (to|with)", r"member church of", r"(union|conference|association|church) of"])
    if hit:
        m = re.search(r"(?:membership with|affiliated (?:to|with)|member church of)\s+(?:the\s+)?(.+?)(?:\s+(?:since|from|on)\b|[.,]|$)", hit[1], re.I)
        out.append(Field("denominational_body", "Denominational body", (m.group(1) if m else hit[1]).strip(), 0.6, hit[0], hit[1]))
    f = _date_field(pages, "affiliation_date", "Affiliated since", [r"since", r"from", r"dated", r"date"], 0.55)
    if f:
        out.append(f)
    return out


EXTRACTORS = {
    "constitution": _constitution, "trust_deed": _constitution,
    "annual_accounts": _accounts, "income_expenditure": _accounts,
    "trustee_minutes": _minutes, "trustee_appointment": _minutes,
    "safeguarding_policy": _safeguarding, "insurance_certificate": _insurance,
    "cc_registration_certificate": _cc_certificate, "affiliation_certificate": _affiliation,
}

# Fields a document of this type would normally contain; missing ones are reported for follow-up.
EXPECTED = {
    "constitution": ["legal_name", "charitable_purposes", "trustee_appointment", "dissolution"],
    "trust_deed": ["charitable_purposes", "trustee_appointment"],
    "annual_accounts": ["financial_year_end", "total_income", "total_expenditure"],
    "trustee_minutes": ["meeting_date", "attendees"],
    "safeguarding_policy": ["safeguarding_lead", "policy_review_date"],
    "insurance_certificate": ["policy_number", "expiry_date"],
}


def analyse(pages: list[dict], filename: str = "", doc_type: str | None = None) -> Result:
    if doc_type:
        typ, conf, reason = doc_type, 1.0, "Type set by a person."
    else:
        typ, conf, reason = classify(pages, filename)
    res = Result(typ, TYPE_CATEGORY.get(typ, "other"), conf, reason)
    if fn := EXTRACTORS.get(typ):
        res.fields = fn(pages)
    found = {f.key for f in res.fields}
    labels = {"legal_name": "legal name", "charitable_purposes": "charitable purposes", "trustee_appointment":
              "how trustees are appointed", "dissolution": "what happens if the church closes (dissolution)",
              "financial_year_end": "financial year end", "total_income": "total income", "total_expenditure":
              "total expenditure", "meeting_date": "meeting date", "attendees": "who attended",
              "safeguarding_lead": "named safeguarding lead", "policy_review_date": "review date",
              "policy_number": "policy number", "expiry_date": "cover end date"}
    for k in EXPECTED.get(typ, []):
        if k not in found:
            res.issues.append(f"Could not find the {labels.get(k, k)} in this document.")
    if typ == "annual_accounts":
        vals = {f.key: f.value for f in res.fields}
        if "restricted_funds" in vals and "unrestricted_funds" in vals and "net_assets" in vals:
            total = Decimal(vals["restricted_funds"]) + Decimal(vals["unrestricted_funds"])
            if abs(total - Decimal(vals["net_assets"])) > 1:
                res.issues.append(f"Restricted plus unrestricted funds (£{total:,}) do not equal total funds (£{Decimal(vals['net_assets']):,}).")
    return res
