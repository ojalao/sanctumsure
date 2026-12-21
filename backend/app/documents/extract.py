"""Text and table extraction for every accepted format, with OCR for scanned material.

Returns a uniform result: a list of pages ({page, text}), a list of tables
({page, rows}), whether the content came from OCR, and the mean OCR confidence.
Legacy binary Office formats are converted with LibreOffice in a throwaway
directory with a timeout; nothing from the document is ever executed.
"""
import csv
import email
import io
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from email import policy
from pathlib import Path

MIN_TEXT_PER_PAGE = 40  # fewer characters than this on a PDF page means it is probably a scan


@dataclass
class Extracted:
    pages: list[dict] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)
    is_scanned_image: bool = False
    ocr_confidence: float | None = None

    @property
    def text(self) -> str:
        return "\n\n".join(p["text"] for p in self.pages)


class ExtractionError(RuntimeError):
    pass


# ---------------------------------------------------------------- OCR

def _ocr_image(img) -> tuple[str, float | None]:
    import pytesseract
    from PIL import ImageOps

    img = ImageOps.exif_transpose(img).convert("L")
    if max(img.size) < 1600:  # small photos OCR badly; upscale
        scale = 1600 / max(img.size)
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    data = pytesseract.image_to_data(img, lang="eng", output_type=pytesseract.Output.DICT, timeout=120)
    words, confs, lines, last = [], [], [], None
    for i, word in enumerate(data["text"]):
        conf = float(data["conf"][i])
        if conf < 0 or not word.strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if last is not None and key != last:
            lines.append(" ".join(words))
            words = []
        last = key
        words.append(word)
        confs.append(conf)
    if words:
        lines.append(" ".join(words))
    return "\n".join(lines), (sum(confs) / len(confs) / 100 if confs else None)


def _ocr_pages(images) -> Extracted:
    out = Extracted(is_scanned_image=True)
    confs = []
    for n, img in enumerate(images, start=1):
        text, conf = _ocr_image(img)
        out.pages.append({"page": n, "text": text})
        if conf is not None:
            confs.append(conf)
    out.ocr_confidence = round(sum(confs) / len(confs), 3) if confs else None
    return out


# ---------------------------------------------------------------- formats

def _pdf(data: bytes) -> Extracted:
    import pdfplumber

    out = Extracted()
    weak_pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for n, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            out.pages.append({"page": n, "text": text})
            if len(text.strip()) < MIN_TEXT_PER_PAGE:
                weak_pages.append(n)
            for t in page.extract_tables() or []:
                rows = [[(c or "").strip() for c in row] for row in t if row]
                if rows:
                    out.tables.append({"page": n, "rows": rows})
    if weak_pages:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(data)
        confs = []
        for n in weak_pages:
            img = doc[n - 1].render(scale=300 / 72).to_pil()
            text, conf = _ocr_image(img)
            out.pages[n - 1]["text"] = text
            out.pages[n - 1]["ocr"] = True
            if conf is not None:
                confs.append(conf)
        out.is_scanned_image = len(weak_pages) == len(out.pages)
        out.ocr_confidence = round(sum(confs) / len(confs), 3) if confs else None
    return out


def _docx(data: bytes) -> Extracted:
    import docx

    d = docx.Document(io.BytesIO(data))
    out = Extracted(pages=[{"page": 1, "text": "\n".join(p.text for p in d.paragraphs)}])
    for t in d.tables:
        out.tables.append({"page": 1, "rows": [[c.text.strip() for c in r.cells] for r in t.rows]})
    return out


def _xlsx(data: bytes) -> Extracted:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = Extracted()
    for n, ws in enumerate(wb.worksheets, start=1):
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(c.strip() for c in r)][:5000]
        out.tables.append({"page": n, "sheet": ws.title, "rows": rows})
        out.pages.append({"page": n, "text": f"Sheet: {ws.title}\n" + "\n".join("\t".join(r) for r in rows)})
    return out


def _xls(data: bytes) -> Extracted:
    import xlrd

    wb = xlrd.open_workbook(file_contents=data)
    out = Extracted()
    for n, sh in enumerate(wb.sheets(), start=1):
        rows = [[str(c.value) for c in sh.row(i)] for i in range(min(sh.nrows, 5000))]
        out.tables.append({"page": n, "sheet": sh.name, "rows": rows})
        out.pages.append({"page": n, "text": f"Sheet: {sh.name}\n" + "\n".join("\t".join(r) for r in rows)})
    return out


def _csv(data: bytes) -> Extracted:
    text = _decode(data)
    rows = list(csv.reader(io.StringIO(text)))[:5000]
    return Extracted(pages=[{"page": 1, "text": text}], tables=[{"page": 1, "rows": rows}])


def _pptx(data: bytes) -> Extracted:
    from pptx import Presentation

    out = Extracted()
    for n, slide in enumerate(Presentation(io.BytesIO(data)).slides, start=1):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                out.tables.append({"page": n, "rows": [[c.text for c in r.cells] for r in shape.table.rows]})
        out.pages.append({"page": n, "text": "\n".join(parts)})
    return out


def _odt(data: bytes) -> Extracted:
    from odf import teletype
    from odf.opendocument import load
    from odf.text import P

    doc = load(io.BytesIO(data))
    return Extracted(pages=[{"page": 1, "text": "\n".join(teletype.extractText(p) for p in doc.getElementsByType(P))}])


def _rtf(data: bytes) -> Extracted:
    from striprtf.striprtf import rtf_to_text

    return Extracted(pages=[{"page": 1, "text": rtf_to_text(_decode(data))}])


def _image(data: bytes, ext: str) -> Extracted:
    from PIL import Image, ImageSequence

    if ext == "heic":
        from pillow_heif import register_heif_opener
        register_heif_opener()
    img = Image.open(io.BytesIO(data))
    frames = [f.copy() for f in ImageSequence.Iterator(img)][:50]  # multi-page TIFF
    return _ocr_pages(frames)


def _eml(data: bytes) -> Extracted:
    msg = email.message_from_bytes(data, policy=policy.default)
    header = f"From: {msg['from']}\nTo: {msg['to']}\nDate: {msg['date']}\nSubject: {msg['subject']}\n"
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    if body is not None and body.get_content_type() == "text/html":
        import re
        text = re.sub(r"<[^>]+>", " ", text)
    attachments = [p.get_filename() for p in msg.iter_attachments() if p.get_filename()]
    if attachments:
        text += "\n\nAttachments (not processed, upload separately): " + ", ".join(attachments)
    return Extracted(pages=[{"page": 1, "text": header + "\n" + text}])


def _msg(data: bytes) -> Extracted:
    import extract_msg

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "m.msg"
        p.write_bytes(data)
        m = extract_msg.openMsg(str(p))
        try:
            text = f"From: {m.sender}\nTo: {m.to}\nDate: {m.date}\nSubject: {m.subject}\n\n{m.body or ''}"
        finally:
            m.close()
    return Extracted(pages=[{"page": 1, "text": text}])


def _via_libreoffice(data: bytes, ext: str, target: str) -> bytes:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise ExtractionError(f".{ext} files need LibreOffice on the server to be read")
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / f"in.{ext}"
        src.write_bytes(data)
        try:
            subprocess.run([soffice, f"-env:UserInstallation=file://{d}/profile", "--headless", "--norestore",
                            "--convert-to", target, "--outdir", d, str(src)],
                           check=True, capture_output=True, timeout=120)
        except (subprocess.SubprocessError, OSError) as e:
            raise ExtractionError(f"Could not convert .{ext} file") from e
        out = Path(d) / f"in.{target.split(':')[0]}"
        if not out.exists():
            raise ExtractionError(f"Could not convert .{ext} file")
        return out.read_bytes()


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def extract(data: bytes, ext: str) -> Extracted:
    ext = ext.lower()
    try:
        if ext == "pdf":
            return _pdf(data)
        if ext == "docx":
            return _docx(data)
        if ext == "doc":
            return _docx(_via_libreoffice(data, "doc", "docx"))
        if ext == "xlsx":
            return _xlsx(data)
        if ext == "xls":
            return _xls(data)
        if ext == "ods":
            return _xlsx(_via_libreoffice(data, "ods", "xlsx"))
        if ext == "csv":
            return _csv(data)
        if ext == "pptx":
            return _pptx(data)
        if ext == "ppt":
            return _pptx(_via_libreoffice(data, "ppt", "pptx"))
        if ext == "odt":
            return _odt(data)
        if ext == "rtf":
            return _rtf(data)
        if ext == "txt":
            return Extracted(pages=[{"page": 1, "text": _decode(data)}])
        if ext in ("jpg", "jpeg", "png", "tif", "tiff", "heic"):
            return _image(data, ext)
        if ext == "eml":
            return _eml(data)
        if ext == "msg":
            return _msg(data)
    except ExtractionError:
        raise
    except Exception as e:  # noqa: BLE001 - corrupt or unusual files must fail cleanly
        raise ExtractionError(f"The file could not be read ({type(e).__name__})") from e
    raise ExtractionError(f"No reader for .{ext}")

