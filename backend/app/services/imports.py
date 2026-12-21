"""Bulk import of a denomination's church register (CSV or Excel).

Flow: parse -> suggest a column mapping (rules, optionally AI on headings only) -> a person confirms
the mapping -> validate every row and look for duplicates -> a person decides each possible duplicate
-> commit. Nothing is merged automatically: a possible duplicate is either skipped or created as a
separate church, and only when a person says so.
"""
import csv
import difflib
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import ChurchProfile, Organisation, OrgType

MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024

# key -> (label, description used for matching help and for the AI prompt)
FIELDS: dict[str, tuple[str, str]] = {
    "name": ("Church name", "the name of the church (required)"),
    "legal_name": ("Legal name", "the church's legal or charity name, if different"),
    "address_line1": ("Address line 1", "first line of the church's address"),
    "address_line2": ("Address line 2", "second line of the address"),
    "town": ("Town or city", "town or city"),
    "postcode": ("Postcode", "UK postcode"),
    "country": ("Country", "England, Wales, Scotland or Northern Ireland"),
    "email": ("Church email", "the church's general contact email"),
    "phone": ("Church phone", "the church's contact phone number"),
    "website": ("Website", "church website"),
    "region": ("Region", "name of the region the church belongs to"),
    "district": ("District", "name of the district the church belongs to"),
    "charity_number": ("Charity number", "registered charity number, if already registered"),
    "estimated_annual_income": ("Annual income", "approximate annual income in pounds"),
    "financial_year_end": ("Financial year end", "day and month the financial year ends, e.g. 31 March"),
    "number_of_trustees": ("Number of trustees", "how many trustees the church has"),
    "admin_name": ("Contact name", "name of the person who will manage the church's account"),
    "admin_email": ("Contact email", "email of the person who will manage the church's account (they can be invited)"),
}

SYNONYMS: dict[str, list[str]] = {
    "name": ["church", "churchname", "name", "congregation", "fellowship", "chapel", "assembly", "societyname"],
    "legal_name": ["legalname", "charityname", "registeredname", "officialname"],
    "address_line1": ["address", "address1", "addressline1", "street", "line1", "streetaddress"],
    "address_line2": ["address2", "addressline2", "line2", "locality"],
    "town": ["town", "city", "towncity", "posttown"],
    "postcode": ["postcode", "postalcode", "zip", "zipcode", "pcode"],
    "country": ["country", "nation"],
    "email": ["email", "churchemail", "emailaddress", "officeemail", "generalemail"],
    "phone": ["phone", "telephone", "tel", "phonenumber", "churchphone"],
    "website": ["website", "web", "url", "site"],
    "region": ["region", "area", "association", "province", "diocese"],
    "district": ["district", "circuit", "deanery", "cluster", "zone"],
    "charity_number": ["charitynumber", "charityno", "regcharityno", "registeredcharitynumber", "ccnumber", "charityregno"],
    "estimated_annual_income": ["income", "annualincome", "grossincome", "totalincome", "estimatedincome", "approxincome", "estimatedannualincome", "approximateincome", "turnover"],
    "financial_year_end": ["yearend", "financialyearend", "fye", "accountingyearend", "accountsyearend"],
    "number_of_trustees": ["trustees", "numberoftrustees", "notrustees", "trusteecount"],
    "admin_name": ["contact", "contactname", "secretary", "administrator", "adminname", "leadcontact", "minister"],
    "admin_email": ["contactemail", "secretaryemail", "adminemail", "administratoremail", "ministeremail"],
}

POSTCODE = re.compile(r"^(GIR ?0AA|[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2})$", re.I)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CHARITY_NO = re.compile(r"^\d{6,7}(-\d{1,2})?$")
COUNTRIES = {"england": "england", "wales": "wales", "cymru": "wales", "scotland": "scotland",
             "northern ireland": "northern_ireland", "ni": "northern_ireland", "uk": None, "united kingdom": None}
MONTHS = {m.lower(): i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                               "September", "October", "November", "December"], 1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})


class ImportFileError(ValueError):
    pass


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def church_key(name: str) -> str:
    """Name for duplicate matching: lower case, punctuation and common words removed."""
    s = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    words = [w for w in s.split() if w not in {"the", "church", "chapel", "of", "and", "st", "saint"}]
    return " ".join(words)


def parse_file(filename: str, data: bytes) -> tuple[list[str], list[list[str]]]:
    if len(data) > MAX_BYTES:
        raise ImportFileError("The file is larger than 5 MB. Split it into smaller files.")
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "csv":
        for enc in ("utf-8-sig", "cp1252"):
            try:
                textdata = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ImportFileError("The CSV file's text encoding could not be read. Save it as UTF-8.")
        try:
            dialect = csv.Sniffer().sniff(textdata[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        table = [[c.strip() for c in r] for r in csv.reader(io.StringIO(textdata), dialect)]
    elif ext == "xlsx":
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001 - any unreadable workbook
            raise ImportFileError("The Excel file could not be read.") from e
        ws = wb.worksheets[0]
        table = []
        for r in ws.iter_rows(values_only=True):
            table.append([_cell(c) for c in r])
            if len(table) > MAX_ROWS + 50:
                break
        wb.close()
    elif ext in ("xls", "ods"):
        raise ImportFileError("Save the spreadsheet as .xlsx or .csv and upload it again.")
    else:
        raise ImportFileError("Upload a .csv or .xlsx file.")
    # first non-empty row is the header row
    table = [r for r in table if any(c for c in r)]
    if not table:
        raise ImportFileError("The file is empty.")
    headers = [h or f"Column {i + 1}" for i, h in enumerate(table[0])]
    rows = [(r + [""] * len(headers))[:len(headers)] for r in table[1:]]
    if len(rows) > MAX_ROWS:
        raise ImportFileError(f"The file has more than {MAX_ROWS} churches. Split it into smaller files.")
    if not rows:
        raise ImportFileError("The file has a header row but no churches.")
    return headers, rows


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, date):
        return v.isoformat()[:10]
    return str(v).strip()


def suggest_mapping(headers: list[str], use_ai: bool = False) -> tuple[dict, str | None]:
    """Rules first: exact synonym, then close match. AI (headings only) fills gaps if configured."""
    out: dict[str, dict] = {}
    used: set[str] = set()
    for h in headers:
        n = _norm(h)
        for f, syns in SYNONYMS.items():
            if f not in used and n in syns:
                out[h] = {"field": f, "confidence": "high", "method": "rules"}
                used.add(f)
                break
    for h in headers:
        if h in out:
            continue
        n = _norm(h)
        best, score = None, 0.0
        for f, syns in SYNONYMS.items():
            if f in used:
                continue
            for s in syns:
                r = difflib.SequenceMatcher(None, n, s).ratio()
                if r > score:
                    best, score = f, r
        if best and score >= 0.8:
            out[h] = {"field": best, "confidence": "medium", "method": "rules"}
            used.add(best)
    model = None
    if use_ai and any(h not in out for h in headers):
        from app.documents import ai as ai_mod
        prov = ai_mod.provider()
        if prov is not None and hasattr(prov, "map_columns"):
            remaining = [h for h in headers if h not in out]
            free = {k: v[1] for k, v in FIELDS.items() if k not in used}
            try:
                ai_map, model = prov.map_columns(remaining, free)
            except ai_mod.AIUnavailable:
                ai_map = {}
            for h, m in ai_map.items():
                if m["field"] not in used:
                    out[h] = {"field": m["field"], "confidence": m["confidence"], "method": "ai"}
                    used.add(m["field"])
    return out, model


@dataclass
class RowResult:
    index: int
    name: str
    status: str = "ok"  # ok | warning | error | duplicate
    messages: list[str] = field(default_factory=list)
    duplicate_of: dict | None = None  # {"type": "existing"|"row"|"platform", "id"/"row", "name", "reason"}
    values: dict = field(default_factory=dict)
    unit_id: str | None = None
    create_units: list[str] = field(default_factory=list)

    def warn(self, m: str) -> None:
        self.messages.append(m)
        if self.status == "ok":
            self.status = "warning"

    def fail(self, m: str) -> None:
        self.messages.append(m)
        self.status = "error"


def _money(v: str) -> Decimal | None:
    try:
        return Decimal(re.sub(r"[£,\s]", "", v)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _year_end(v: str) -> tuple[int, int] | None:
    v = v.strip().lower()
    m = re.match(r"^(\d{1,2})[\s/.-]+([a-z]+|\d{1,2})$", v) or re.match(r"^\d{4}-(\d{2})-(\d{2})$", v)
    if not m:
        return None
    if re.match(r"^\d{4}-", v):
        month, day = int(m.group(1)), int(m.group(2))
    else:
        day, mo = int(m.group(1)), m.group(2)
        month = int(mo) if mo.isdigit() else MONTHS.get(mo[:3]) if mo[:3] in MONTHS else None
    if not month or not 1 <= month <= 12:
        return None
    try:
        date(2001, month, day)  # non-leap year: 29 Feb is not a valid year end
    except ValueError:
        return None
    return day, month


def validate(db: Session, org: Organisation, headers: list[str], rows: list[list[str]], mapping: dict[str, str],
             options: dict) -> list[RowResult]:
    col = {f: headers.index(h) for h, f in mapping.items() if f and h in headers}
    units = {o.id: o for o in db.scalars(select(Organisation).where(
        Organisation.path.like(org.path + "%"), Organisation.type.in_([OrgType.region, OrgType.district]))).all()}
    by_name = {(o.type, o.name.strip().lower()): o for o in units.values()}
    existing = db.execute(select(Organisation, ChurchProfile).join(ChurchProfile, ChurchProfile.organisation_id == Organisation.id)
                          .where(Organisation.path.like(org.path + "%"), Organisation.type == OrgType.church)).all()
    ex_by_number = {p.charity_number: o for o, p in existing if p.charity_number}
    ex_by_name_pc = {(church_key(o.name), (p.postcode or "").replace(" ", "").upper()): o for o, p in existing}
    ex_by_name_town = {(church_key(o.name), (p.town or "").strip().lower()): o for o, p in existing if p.town}
    seen_number: dict[str, int] = {}
    seen_name_pc: dict[tuple, int] = {}
    out = []
    for i, raw in enumerate(rows):
        get = lambda f: (raw[col[f]].strip() if f in col and col[f] < len(raw) else "")  # noqa: E731
        r = RowResult(index=i, name=get("name"))
        v = r.values
        if not r.name:
            r.fail("The church name is missing.")
            out.append(r)
            continue
        if len(r.name) > 300:
            r.fail("The church name is longer than 300 characters.")
        for f in ("legal_name", "address_line1", "address_line2", "town", "phone", "website", "admin_name"):
            if get(f):
                v[f] = get(f)[:200]
        pc = get("postcode")
        if pc:
            if POSTCODE.match(pc.replace(" ", "")) or POSTCODE.match(pc):
                c = pc.replace(" ", "").upper()
                v["postcode"] = c[:-3] + " " + c[-3:]
            else:
                r.warn(f"'{pc}' does not look like a UK postcode. It will not be imported.")
        cn = get("country").lower()
        if cn:
            if cn in COUNTRIES:
                if COUNTRIES[cn]:
                    v["country"] = COUNTRIES[cn]
                else:
                    r.warn("Country says UK: the church will need to say which UK nation it is in.")
            else:
                v["country"] = "other"
                r.warn(f"Country '{get('country')}' is outside the UK. The Charity Commission for England and Wales may not be the regulator.")
        if v.get("country") in ("scotland", "northern_ireland"):
            r.warn("This church is not in England or Wales, so a different charity regulator applies.")
        for f in ("email", "admin_email"):
            e = get(f)
            if e:
                if EMAIL.match(e):
                    v[f] = e.lower()
                else:
                    r.warn(f"'{e}' is not a valid email address. It will not be imported.")
        num = get("charity_number").replace(" ", "")
        if num:
            if CHARITY_NO.match(num):
                v["charity_number"] = num
            else:
                r.warn(f"'{get('charity_number')}' is not a valid charity number (6 or 7 digits). It will not be imported.")
        inc = get("estimated_annual_income")
        if inc:
            m = _money(inc)
            if m is None or m < 0:
                r.warn(f"Income '{inc}' is not a number. It will not be imported.")
            else:
                v["estimated_annual_income"] = str(m)
        fye = get("financial_year_end")
        if fye:
            ye = _year_end(fye)
            if ye:
                v["financial_year_end_day"], v["financial_year_end_month"] = ye
            else:
                r.warn(f"Year end '{fye}' was not understood. Use a day and month, for example 31 March.")
        nt = get("number_of_trustees")
        if nt:
            if nt.isdigit() and 0 < int(nt) < 200:
                v["number_of_trustees"] = int(nt)
            else:
                r.warn(f"Number of trustees '{nt}' was not understood.")
        # placement in the structure
        reg_name, dist_name = get("region"), get("district")
        parent = org
        if reg_name:
            reg = by_name.get((OrgType.region, reg_name.lower()))
            if reg is None and org.type == OrgType.region and org.name.strip().lower() == reg_name.lower():
                reg = org
            if reg is None:
                if options.get("create_missing_units") and org.type == OrgType.denomination:
                    r.create_units.append(f"region:{reg_name}")
                else:
                    r.fail(f"There is no region called '{reg_name}'. Create it first, or tick 'create missing regions and districts'.")
            else:
                parent = reg
        if dist_name and r.status != "error":
            dist = None
            if not r.create_units:
                dist = next((o for o in units.values() if o.type == OrgType.district and o.name.strip().lower() == dist_name.lower()
                             and o.path.startswith(parent.path)), None)
            if dist is None:
                if options.get("create_missing_units"):
                    r.create_units.append(f"district:{dist_name}")
                else:
                    r.fail(f"There is no district called '{dist_name}'{' in ' + parent.name if parent is not org else ''}. Create it first, or tick 'create missing regions and districts'.")
            else:
                parent = dist
        r.unit_id = str(parent.id)  # deepest existing unit; any units in create_units go beneath it
        # duplicates: this file, this denomination, the platform (charity number only)
        key_pc = (church_key(r.name), v.get("postcode", "").replace(" ", ""))
        hit = None
        if v.get("charity_number") and v["charity_number"] in seen_number:
            hit = {"type": "row", "row": seen_number[v["charity_number"]] + 2, "reason": "same charity number earlier in this file"}
        elif v.get("postcode") and key_pc in seen_name_pc:
            hit = {"type": "row", "row": seen_name_pc[key_pc] + 2, "reason": "same name and postcode earlier in this file"}
        elif v.get("charity_number") and v["charity_number"] in ex_by_number:
            o = ex_by_number[v["charity_number"]]
            hit = {"type": "existing", "id": str(o.id), "name": o.name, "reason": "an affiliated church already has this charity number"}
        elif v.get("postcode") and key_pc in ex_by_name_pc:
            o = ex_by_name_pc[key_pc]
            hit = {"type": "existing", "id": str(o.id), "name": o.name, "reason": "an affiliated church has the same name and postcode"}
        elif v.get("town") and (church_key(r.name), v["town"].lower()) in ex_by_name_town:
            o = ex_by_name_town[(church_key(r.name), v["town"].lower())]
            hit = {"type": "existing", "id": str(o.id), "name": o.name, "reason": "an affiliated church has a similar name in the same town"}
        elif v.get("charity_number") and db.execute(text("SELECT app_charity_number_in_use(:n)"), {"n": v["charity_number"]}).scalar():
            hit = {"type": "platform", "reason": "a church already using SanctumSure has this charity number (it may have joined independently)"}
        if hit and r.status != "error":
            r.duplicate_of = hit
            r.status = "duplicate"
            r.messages.append("Possible duplicate: " + hit["reason"] + ".")
        if v.get("charity_number"):
            seen_number.setdefault(v["charity_number"], i)
        if v.get("postcode"):
            seen_name_pc.setdefault(key_pc, i)
        out.append(r)
    return out


def summary(results: list[dict]) -> dict:
    s = {"total": len(results), "ok": 0, "warning": 0, "error": 0, "duplicate": 0}
    for r in results:
        s[r["status"]] += 1
    return s


def find_or_create_unit(db: Session, org: Organisation, spec: str, parent: Organisation, is_demo: bool) -> tuple[Organisation, bool]:
    kind, name = spec.split(":", 1)
    t = OrgType.region if kind == "region" else OrgType.district
    found = db.scalars(select(Organisation).where(Organisation.parent_id == parent.id, Organisation.type == t,
                                                  func.lower(Organisation.name) == name.strip().lower())).first()
    if found:
        return found, False
    u = Organisation(id=uuid.uuid4(), type=t, name=name.strip(), parent_id=parent.id, is_demo=is_demo)
    db.add(u)
    db.flush()
    db.refresh(u)
    return u, True
