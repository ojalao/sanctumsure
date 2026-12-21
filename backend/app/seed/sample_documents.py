"""Fictional sample documents for the demo church (Grace Baptist Church, Demo Town).

Used by the automated tests and the demo. All names, figures and addresses are
invented. Run `python -m app.seed.sample_documents <dir>` to write them to disk.
Needs reportlab (requirements-dev.txt) for the PDFs.
"""
import io
import sys
from pathlib import Path

CHURCH = "Grace Baptist Church, Demo Town"

CONSTITUTION = [
    ("h", "Constitution of Grace Baptist Church, Demo Town"),
    ("p", "Adopted at a church meeting held on 14 March 2016."),
    ("h", "1. Name"),
    ("p", f"The name of the church shall be {CHURCH} (\"the Church\")."),
    ("h", "2. Objects"),
    ("p", "The objects of the Church are the advancement of the Christian faith in accordance with the Declaration of "
          "Principle of the Baptist Union of Great Britain, in Demo Town and the surrounding area, and such other "
          "charitable purposes as the trustees may decide."),
    ("h", "3. Powers"),
    ("p", "In furtherance of the objects the trustees may hold public worship, provide pastoral care, run activities "
          "for children and families, raise funds and hold property."),
    ("h", "4. Membership"),
    ("p", "Members are those received into membership by a church meeting following profession of faith."),
    ("h", "5. Appointment of Trustees"),
    ("p", "The Church shall have between three and seven trustees, elected by the members at the annual church "
          "meeting for a term of three years. A retiring trustee may be re-elected."),
    ("h", "6. Finance"),
    ("p", "The financial year shall end on 31 December. The trustees shall keep proper accounts and present them to "
          "the annual church meeting."),
    ("h", "7. Dissolution"),
    ("p", "If the Church is dissolved, any remaining assets shall be given to another Baptist church or charity with "
          "similar objects, as decided by the church meeting."),
]

ACCOUNTS_2025 = [
    f"{CHURCH}",
    "Receipts and Payments Accounts for the year ended 31 December 2025",
    "",
    "Receipts                                   2025        2024",
    "Donations and offerings               £52,400     £50,100",
    "Gift Aid                               £8,100      £7,900",
    "Hall lettings                          £3,500      £3,250",
    "Total income                          £64,000     £61,250",
    "",
    "Payments",
    "Ministry and staff costs              £38,200     £36,000",
    "Building and utilities                £14,900     £14,100",
    "Mission and giving                     £6,300      £6,000",
    "Total expenditure                     £59,400     £56,100",
    "",
    "Statement of assets and liabilities at 31 December 2025",
    "Unrestricted funds                    £31,800     £28,200",
    "Restricted funds                       £6,400      £5,400",
    "Total funds                           £38,200     £33,600",
    "",
    "Note 1: These accounts are prepared on a receipts and payments basis.",
    "Approved by the trustees on 12 March 2026.",
]

MINUTES = """Grace Baptist Church, Demo Town
Minutes of the trustees' meeting held on 12 March 2026

Present: Adaeze Demo (Chair), Ben Example, Carys Sample, Dev Placeholder
Apologies: Esther Test

1. Matters arising
None.

2. Accounts
The receipts and payments accounts for the year ended 31 December 2025 were presented. It was resolved that the accounts be approved and signed by the Chair.

3. Trustees
Ben Example was re-elected as a trustee for a further three years.
Dev Placeholder confirmed that he will stand down as a trustee at the annual church meeting.

4. Safeguarding
Resolved that the safeguarding policy be reviewed by 30 September 2026.

Signed: A. Demo, Chair
"""

SAFEGUARDING = [
    f"{CHURCH}",
    "Safeguarding Policy",
    "",
    "This policy was adopted by the trustees on 10 September 2025.",
    "The Designated Safeguarding Lead is Carys Sample.",
    "All workers with children and adults at risk complete safer recruitment checks, including DBS checks where eligible.",
    "Concerns must be reported to the Designated Safeguarding Lead without delay.",
    "Next review date: 10 September 2026",
]

AFFILIATION = [
    "Certificate of Membership",
    "This is to certify that",
    CHURCH,
    "is in membership with the Baptist Union of Great Britain",
    "since 1 June 1998.",
    "Dated 5 January 2026",
]


def constitution_docx() -> bytes:
    import docx

    d = docx.Document()
    for kind, text in CONSTITUTION:
        (d.add_heading(text, level=1 if text.startswith("Constitution") else 2) if kind == "h" else d.add_paragraph(text))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _pdf(lines: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for ln in lines:
        c.setFont("Courier", 10)
        c.drawString(50, y, ln)
        y -= 16
    c.save()
    return buf.getvalue()


def accounts_pdf() -> bytes:
    return _pdf(ACCOUNTS_2025)


def safeguarding_pdf() -> bytes:
    return _pdf(SAFEGUARDING)


def _text_image(lines: list[str], size=(1654, 1100), font_size=40):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", font_size)
    except OSError:
        font = ImageFont.load_default()
    y = 80
    for ln in lines:
        draw.text((80, y), ln, fill="black", font=font)
        y += int(font_size * 1.6)
    return img


def affiliation_png() -> bytes:
    buf = io.BytesIO()
    _text_image(AFFILIATION).save(buf, "PNG")
    return buf.getvalue()


def scanned_accounts_pdf() -> bytes:
    """The accounts as a picture-only PDF, as if scanned, to exercise OCR."""
    buf = io.BytesIO()
    _text_image(ACCOUNTS_2025[:14], size=(1654, 1500), font_size=30).save(buf, "PDF", resolution=150)
    return buf.getvalue()


def minutes_txt() -> bytes:
    return MINUTES.encode()


ALL = {
    "constitution.docx": constitution_docx,
    "accounts-2025.pdf": accounts_pdf,
    "accounts-2025-scanned.pdf": scanned_accounts_pdf,
    "trustee-minutes-2026-03-12.txt": minutes_txt,
    "safeguarding-policy.pdf": safeguarding_pdf,
    "baptist-union-membership.png": affiliation_png,
}


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sample-documents")
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in ALL.items():
        (out / name).write_bytes(fn())
        print("wrote", out / name)
