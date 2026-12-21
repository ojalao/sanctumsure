"""Remove personal identifiers before any text leaves the platform for an AI service.

Data minimisation: the AI only needs governance and financial wording, never bank
details, NI numbers, contact details or dates of birth. Counts (not values) are
logged in AIProcessingLog.redactions.
"""
import re

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("iban", re.compile(r"\bGB\d{2}\s?[A-Z]{4}(?:\s?\d{4}){3}\s?\d{2}\b", re.I)),
    ("sort_code", re.compile(r"\b\d{2}[-\s]\d{2}[-\s]\d{2}\b")),
    ("account_number", re.compile(r"(?i)(account\s*(?:no\.?|number)?\s*[:#]?\s*)\d{8}\b")),
    ("ni_number", re.compile(r"\b[A-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b", re.I)),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+44\s?|0)(?:\d\s?){9,10}(?!\d)")),
    ("date_of_birth", re.compile(r"(?i)((?:d\.?o\.?b\.?|date of birth|born(?: on)?)\s*[:\-]?\s*)"
                                r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?\s+\d{4})")),
    ("postcode", re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b")),
]


def redact(text: str, *, keep_postcodes: bool = False) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for name, pat in PATTERNS:
        if keep_postcodes and name == "postcode":
            continue

        def sub(m: re.Match, name=name) -> str:
            counts[name] = counts.get(name, 0) + 1
            if name in ("account_number", "date_of_birth"):
                return m.group(1) + f"[{name.upper()}]"
            return f"[{name.upper()}]"

        text = pat.sub(sub, text)
    return text, counts
