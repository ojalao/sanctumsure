"""Upload validation: allowed types, size limits, content sniffing and safe ZIP expansion."""
import io
import zipfile
from dataclasses import dataclass

import magic

from app.config import get_settings

# extension -> acceptable sniffed MIME prefixes
ALLOWED: dict[str, tuple[str, ...]] = {
    "pdf": ("application/pdf",),
    "doc": ("application/msword", "application/x-ole-storage", "application/CDFV2"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml", "application/zip"),
    "rtf": ("text/rtf", "application/rtf", "text/plain"),
    "txt": ("text/",),
    "odt": ("application/vnd.oasis.opendocument.text", "application/zip"),
    "xls": ("application/vnd.ms-excel", "application/x-ole-storage", "application/CDFV2"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml", "application/zip"),
    "csv": ("text/", "application/csv"),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", "application/zip"),
    "ppt": ("application/vnd.ms-powerpoint", "application/x-ole-storage", "application/CDFV2"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml", "application/zip"),
    "jpg": ("image/jpeg",), "jpeg": ("image/jpeg",), "png": ("image/png",),
    "tif": ("image/tiff",), "tiff": ("image/tiff",),
    "heic": ("image/heic", "image/heif", "application/octet-stream"),
    "eml": ("message/rfc822", "text/"),
    "msg": ("application/vnd.ms-outlook", "application/x-ole-storage", "application/CDFV2"),
}
ARCHIVES = {"zip"}


class IntakeError(ValueError):
    pass


@dataclass
class IncomingFile:
    filename: str
    extension: str
    mime_type: str
    data: bytes
    source_archive: str | None = None


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _safe_name(name: str) -> str:
    name = name.replace("\\", "/").split("/")[-1]
    return "".join(c for c in name if c.isprintable() and c not in '<>:"|?*')[:200] or "file"


def check_file(filename: str, data: bytes, source_archive: str | None = None) -> IncomingFile:
    s = get_settings()
    name = _safe_name(filename)
    ext = _ext(name)
    if ext not in ALLOWED:
        raise IntakeError(f"{name}: files of type .{ext or '?'} are not accepted")
    if len(data) == 0:
        raise IntakeError(f"{name}: the file is empty")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise IntakeError(f"{name}: larger than the {s.max_upload_mb} MB limit")
    sniffed = magic.from_buffer(data[:8192], mime=True)
    if not any(sniffed.startswith(p) for p in ALLOWED[ext]):
        raise IntakeError(f"{name}: the contents do not match a .{ext} file (detected {sniffed})")
    return IncomingFile(name, ext, sniffed, data, source_archive)


def expand(filename: str, data: bytes) -> tuple[list[IncomingFile], list[str]]:
    """Return accepted files and per-file rejection messages. ZIPs are expanded one level, with bomb limits."""
    if _ext(filename) not in ARCHIVES:
        return [check_file(filename, data)], []
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024 * 4:
        raise IntakeError(f"{filename}: archive is too large")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise IntakeError(f"{filename}: not a valid ZIP archive") from None
    infos = [i for i in zf.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")]
    if len(infos) > s.max_zip_entries:
        raise IntakeError(f"{filename}: contains more than {s.max_zip_entries} files")
    total = sum(i.file_size for i in infos)
    if total > s.max_zip_uncompressed_mb * 1024 * 1024:
        raise IntakeError(f"{filename}: expands to more than {s.max_zip_uncompressed_mb} MB")
    ok, rejected = [], []
    for i in infos:
        if i.flag_bits & 0x1:
            rejected.append(f"{i.filename}: password-protected files cannot be scanned")
            continue
        if i.compress_size and i.file_size / max(i.compress_size, 1) > 200:
            rejected.append(f"{i.filename}: suspicious compression ratio")
            continue
        if _ext(i.filename) in ARCHIVES:
            rejected.append(f"{i.filename}: archives inside archives are not accepted")
            continue
        try:
            ok.append(check_file(i.filename, zf.read(i), source_archive=_safe_name(filename)))
        except IntakeError as e:
            rejected.append(str(e))
    return ok, rejected
