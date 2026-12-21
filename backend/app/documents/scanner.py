"""Malware scanning. Every file is scanned before it is processed or downloadable.

- ``ClamAVScanner`` (required in production) talks to clamd or runs clamscan.
- ``BuiltinScanner`` is a development fallback with structural checks only. It is
  NOT a substitute for an antivirus engine; config refuses it in production.
"""
import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass

from app.config import get_settings

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@dataclass
class ScanResult:
    status: str  # clean | infected | rejected | error
    engine: str
    detail: str = ""


class BuiltinScanner:
    engine = "builtin-structural-dev"

    def scan(self, data: bytes, ext: str) -> ScanResult:
        if EICAR in data:
            return ScanResult("infected", self.engine, "EICAR test signature")
        head = data[:4]
        if head[:2] == b"MZ" or head == b"\x7fELF" or head in (b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe"):
            return ScanResult("rejected", self.engine, "Executable content is not allowed")
        if ext == "pdf":
            if re.search(rb"/(JavaScript|JS|Launch|EmbeddedFile|RichMedia|XFA)\b", data):
                return ScanResult("rejected", self.engine, "PDF contains active content (scripts, launch actions or embedded files)")
        if ext in {"docx", "xlsx", "pptx", "odt", "ods"}:
            try:
                names = zipfile.ZipFile(io.BytesIO(data)).namelist()
            except zipfile.BadZipFile:
                return ScanResult("rejected", self.engine, "Corrupt document container")
            if any(n.lower().endswith("vbaproject.bin") or n.lower().startswith("basic/") for n in names):
                return ScanResult("rejected", self.engine, "Documents containing macros are not accepted")
        if ext in {"doc", "xls", "ppt"} and (b"V\x00B\x00A\x00" in data or b"_VBA_PROJECT" in data):
            return ScanResult("rejected", self.engine, "Documents containing macros are not accepted")
        return ScanResult("clean", self.engine, "Structural checks passed (development scanner)")


class ClamAVScanner:
    engine = "clamav"

    def scan(self, data: bytes, ext: str) -> ScanResult:
        sock = get_settings().clamd_socket
        try:
            if sock:
                import socket
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
                    c.settimeout(60)
                    c.connect(sock)
                    c.sendall(b"zINSTREAM\0")
                    for i in range(0, len(data), 65536):
                        chunk = data[i:i + 65536]
                        c.sendall(len(chunk).to_bytes(4, "big") + chunk)
                    c.sendall(b"\0\0\0\0")
                    reply = c.recv(4096).decode(errors="replace").strip("\0\n ")
                if reply.endswith("OK"):
                    return ScanResult("clean", self.engine, reply)
                if "FOUND" in reply:
                    return ScanResult("infected", self.engine, reply)
                return ScanResult("error", self.engine, reply)
            if not shutil.which("clamscan"):
                return ScanResult("error", self.engine, "clamscan not installed")
            with tempfile.NamedTemporaryFile() as f:
                f.write(data)
                f.flush()
                r = subprocess.run(["clamscan", "--no-summary", f.name], capture_output=True, text=True, timeout=120)
            if r.returncode == 0:
                return ScanResult("clean", self.engine, "OK")
            if r.returncode == 1:
                return ScanResult("infected", self.engine, r.stdout.strip().split(": ", 1)[-1])
            return ScanResult("error", self.engine, (r.stderr or r.stdout).strip()[:500])
        except Exception as e:  # noqa: BLE001
            return ScanResult("error", self.engine, str(e)[:500])


def scanner():
    return ClamAVScanner() if get_settings().scanner == "clamav" else BuiltinScanner()
