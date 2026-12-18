"""Resume file to text, and text (or a scanned PDF) to a CandidateProfile.

Files are untrusted: nothing from pypdf or python-docx escapes as anything but ResumeError, whose
message is a plain sentence that can be shown to the candidate as it is.
"""

import base64
import datetime
import io
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from app.candidates.schemas import CandidateProfile, Job
from app.llm.client import LLMClient

PROMPT_PATH = Path(__file__).resolve().parent.parent / "llm" / "prompts" / "resume.md"
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_UNZIPPED_BYTES = 100 * 1024 * 1024
MAX_SCANNED_PAGES = 20
MAX_TEXT_PAGES = 30
MIN_TEXT_CHARS = 200  # below this, a PDF is treated as scanned



def is_scanned_text(text: str | None) -> bool:
    """True if the extracted text is too short to be a real resume (the parser's own rule)."""
    return len((text or "").strip()) < MIN_TEXT_CHARS


_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_TOO_BIG = "That file is larger than 10 MB. Please upload a smaller PDF or Word .docx file."
_EMPTY = "That file is empty. Please upload your resume as a PDF or Word .docx file."
_UNSUPPORTED = "We can read a PDF or Word .docx file. Please save your resume as one of those."
_OLD_WORD = (
    "That looks like an older Word (.doc) file or a protected one. Please save your resume as a "
    "PDF or a Word .docx file and upload it again."
)
_UNREADABLE = (
    "We could not open that file. Please check that it opens on your computer, or try a PDF."
)
_PASSWORD = "That file is password protected. Please remove the password or upload another copy."
_NO_TEXT_WORD = (
    "That Word file has almost no text in it. Please save your resume as a PDF or a Word .docx "
    "file with the text in it."
)
_NO_TEXT = "That file has almost no text in it. Please upload a PDF or Word .docx with your resume."
_DOCX_TOO_LARGE = "That Word file is too large to read. Please save it as a PDF and try again."
_TOO_MANY_PAGES = (
    "That scanned file has more than 20 pages. Please upload only your resume, as a PDF or Word "
    ".docx file."
)


class ResumeError(Exception):
    """The file cannot be used. str(error) is a plain sentence fit to show a candidate."""


# ---- file to text ----


def extract_resume_text(path: Path | str) -> str:
    """Text of a .pdf or .docx, read by content (not by name). May be short for a scanned PDF."""
    path = Path(path)
    try:
        size = path.stat().st_size  # before reading, so a huge file is never loaded
    except OSError as err:
        raise ResumeError(_UNREADABLE) from err
    if size > MAX_FILE_BYTES:
        raise ResumeError(_TOO_BIG)
    if size == 0:
        raise ResumeError(_EMPTY)
    try:
        data = path.read_bytes()
    except OSError as err:
        raise ResumeError(_UNREADABLE) from err
    kind = _sniff(data, path.suffix.lower())
    text = _pdf_text(data) if kind == "pdf" else _docx_text(data)
    if kind == "docx" and len(text.strip()) < MIN_TEXT_CHARS:
        raise ResumeError(_NO_TEXT_WORD)  # no model fallback exists for Word
    return text


def _sniff(data: bytes, suffix: str) -> str:
    if data.startswith(_PDF_MAGIC) or _PDF_MAGIC in data[:1024]:
        return "pdf"
    if data.startswith(_ZIP_MAGIC):
        return "docx"
    if data.startswith(_OLE_MAGIC):
        raise ResumeError(_OLD_WORD)
    if suffix == ".doc":
        raise ResumeError(_OLD_WORD)
    if suffix in (".pdf", ".docx"):
        raise ResumeError(_UNREADABLE)
    raise ResumeError(_UNSUPPORTED)


def _clean(text: str) -> str:
    text = text.replace("\x00", "")  # Postgres text columns reject NUL
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _open_pdf(data: bytes) -> PdfReader:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ResumeError(_PASSWORD)
        len(reader.pages)  # forces the page tree to parse
    except ResumeError:
        raise
    except Exception as err:  # pypdf raises many types, and RecursionError on hostile files
        if "crypt" in type(err).__name__.lower() or "crypt" in str(err).lower():
            raise ResumeError(_PASSWORD) from err
        raise ResumeError(_UNREADABLE) from err
    return reader


def _pdf_text(data: bytes) -> str:
    reader = _open_pdf(data)
    try:
        pages = [p.extract_text() or "" for p in reader.pages[:MAX_TEXT_PAGES]]
    except Exception as err:
        raise ResumeError(_UNREADABLE) from err
    return _clean("\n".join(pages))


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
                raise ResumeError(_DOCX_TOO_LARGE)
            if "word/document.xml" not in z.namelist():
                raise ResumeError(_UNREADABLE)
        document = docx.Document(io.BytesIO(data))
        lines: list[str] = []
        for section in document.sections:
            for part in (section.header, section.first_page_header, section.even_page_header):
                if not part.is_linked_to_previous:
                    lines.extend(_container_lines(part))
        lines.extend(_container_lines(document))
        for section in document.sections:
            for part in (section.footer, section.first_page_footer, section.even_page_footer):
                if not part.is_linked_to_previous:
                    lines.extend(_container_lines(part))
    except ResumeError:
        raise
    except Exception as err:  # BadZipFile, KeyError, lxml errors, RecursionError ...
        raise ResumeError(_UNREADABLE) from err
    return _clean("\n".join(lines))


def _container_lines(container) -> Iterator[str]:
    """Paragraph and table text in document order; tables may nest, merged cells repeat."""
    for item in container.iter_inner_content():
        if isinstance(item, Paragraph):
            yield item.text
        elif isinstance(item, Table):
            for row in item.rows:
                seen: set[int] = set()
                for cell in row.cells:
                    if id(cell._tc) not in seen:
                        seen.add(id(cell._tc))
                        yield from _container_lines(cell)


# ---- text to profile ----

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_MONTHS = {
    m: i
    for i, names in enumerate(
        ["jan january", "feb february", "mar march", "apr april", "may", "jun june",
         "jul july", "aug august", "sep sept september", "oct october", "nov november",
         "dec december"],  # fmt: skip
        start=1,
    )
    for m in names.split()
}
_CURRENT = {"present", "current", "now", "ongoing", "today", "to date", "till date"}


def _year_ok(y: int) -> bool:
    return 1950 <= y <= datetime.date.today().year + 1


def _normalize_month(raw: str | None, *, end: bool) -> str | None:
    """"YYYY-MM" from the forms resumes use, or None when it cannot be read with confidence."""
    if not raw:
        return None
    s = raw.strip().lower().rstrip(".")
    if m := re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-\d{1,2})?)?", s):
        year, month = int(m.group(1)), m.group(2)
        month = int(month) if month else (12 if end else 1)
    elif m := re.fullmatch(r"(\d{1,2})[/.-](\d{4})", s):
        month, year = int(m.group(1)), int(m.group(2))
    elif m := re.fullmatch(r"([a-z]+)\.?,?\s+(\d{4})", s):
        month, year = _MONTHS.get(m.group(1), 0), int(m.group(2))
    else:
        return None
    if not _year_ok(year) or not 1 <= month <= 12:
        return None
    return f"{year:04d}-{month:02d}"


def _normalize_job(job: Job) -> Job:
    """end: None only for a current-job marker (or a model null); "" when unknown."""
    start = _normalize_month(job.start, end=False) or ""
    if job.end is None or job.end.strip().lower().rstrip(".") in _CURRENT:
        end: str | None = None
    else:
        end = _normalize_month(job.end, end=True) or ""
        if end and start and end < start:
            end = ""  # ends before it starts: keep the start, the end is unknown
    return job.model_copy(update={"start": start, "end": end})


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _clean_email(email: str | None, text: str) -> str | None:
    """Only an email the resume text contains (PDF spacing ignored); never a guess."""
    if not email:
        return None
    email = email.strip()
    if not _EMAIL.match(email):
        return None
    if text.strip() and _squash(email) not in _squash(text):
        return None
    return email


def _finalize(profile: CandidateProfile, text: str) -> CandidateProfile:
    skills = list(dict.fromkeys(s.strip() for s in profile.skills if s.strip()))
    return profile.model_copy(
        update={
            "name": profile.name.strip(),
            "email": _clean_email(profile.email, text),
            "jobs": [_normalize_job(j) for j in profile.jobs],
            "skills": skills,
            "education": [e.strip() for e in profile.education if e.strip()],
        }
    )


def _check_scanned_pdf(pdf: bytes) -> None:
    if len(pdf) > MAX_FILE_BYTES:
        raise ResumeError(_TOO_BIG)
    reader = _open_pdf(pdf)
    try:
        pages = len(reader.pages)
    except Exception as err:
        raise ResumeError(_UNREADABLE) from err
    if pages > MAX_SCANNED_PAGES:
        raise ResumeError(_TOO_MANY_PAGES)


async def parse_resume(
    text: str, llm: LLMClient, pdf: bytes | None = None
) -> CandidateProfile:
    """One model call. Under 200 characters of text with the PDF given, the PDF itself is sent."""
    scanned = len(text.strip()) < MIN_TEXT_CHARS and pdf is not None
    if scanned:
        _check_scanned_pdf(pdf)
        content: str | list[dict] = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.standard_b64encode(pdf).decode("ascii"),
                },
            },
            {"type": "text", "text": "The resume is the attached PDF. Extract the profile."},
        ]
        text = ""
    elif len(text.strip()) < MIN_TEXT_CHARS:
        raise ResumeError(_NO_TEXT)
    else:
        content = f"<resume>\n{text}\n</resume>"
    profile = await llm.parse(
        purpose="resume_parse",
        system=PROMPT_PATH.read_text(),
        messages=[{"role": "user", "content": content}],
        schema=CandidateProfile,
        effort="low",
    )
    return _finalize(profile, text)
