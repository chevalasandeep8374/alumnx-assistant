"""Turns a resume file into plain text. It works in memory only, and no error quotes the file."""

import posixpath
import re
import threading
import unicodedata
import zipfile
from io import BytesIO
from xml.etree import ElementTree

from settings import MAX_PDF_PAGE_PARTS, MAX_RESUME_BYTES, MAX_RESUME_LENGTH, MAX_RESUME_PAGES, MAX_UNPACKED_BYTES

# The status and the words for the visitor.
TOO_LARGE = (413, f"This file is too large. Please upload a resume of at most {MAX_RESUME_BYTES // 1024 ** 2} MB.")
WRONG_TYPE = (415, "I can only read a PDF or a Word file that ends with .docx. Please save your resume as one of these.")
PASSWORD = (422, "This file is protected with a password. Please remove the password and upload it again.")
NO_TEXT = (422, "I can find almost no text in this file. I cannot read a scan or a photo. "
                "Please upload a resume whose text you can select with the mouse.")
TOO_LONG = (422, f"This file is too long for a resume. Please use at most {MAX_RESUME_PAGES} pages and "
                 f"{MAX_RESUME_LENGTH:,} characters.")
BROKEN = (422, "I cannot open this file, it may be damaged. Please save your resume again as a PDF or a Word file.")

# The first bytes show what a file really is. Its name is never used.
PDF = b"%PDF-"
ZIP = b"PK\x03\x04"  # a .docx is a zip with XML files in it, and so are .xlsx, .pptx and many others
OLD_OFFICE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # .doc, and also a new Office file with a password
LOCKED = "EncryptedPackage".encode("utf-16-le")  # the part that holds a new Office file with a password

ENOUGH_LETTERS = 100  # a scan can hold a few words of text, such as "Scanned by" on every page

# Word keeps deleted text, moved text at its old place, and a second copy of each text box for old programs.
SKIPPED = {"del", "moveFrom", "Fallback"}
SIGNS = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}
NEW_LINES = re.compile(r"[\r\x0b\x0c\x85\u2028\u2029]")
SPACED_LETTERS = re.compile(r"(?m)^ *[^\W\d_](?: +[^\W\d_]){3,} *$")  # "S K I L L S", as in many designs
INVISIBLE = {"Cc", "Cf", "Co", "Cs", "Cn"}  # control signs, zero-width signs and icons of special fonts

one_at_a_time = threading.Lock()  # reading takes moments, and so two huge files can never fill the memory together


class ResumeError(Exception):
    """We cannot use this file. It holds the status and the words for the visitor."""

    def __init__(self, status, for_visitor):
        super().__init__(for_visitor)
        self.status = status
        self.for_visitor = for_visitor


def text_of(file):
    """Return the text of a PDF or Word file, given as bytes."""
    if len(file) > MAX_RESUME_BYTES:
        raise ResumeError(*TOO_LARGE)
    try:
        with one_at_a_time:
            text = _reader_for(file)(file)
        _check_length(text)
        text = _clean(text)
    except ResumeError:
        raise
    except Exception:
        text = None
    # Raised out here, so that it does not carry the original error, which can quote the resume.
    if text is None:
        raise ResumeError(*BROKEN)
    _check_length(text)  # again, because one strange sign can become many normal ones
    if sum(map(str.isalpha, text)) < ENOUGH_LETTERS:
        raise ResumeError(*NO_TEXT)
    return text


def _check_length(text):
    if len(text) > MAX_RESUME_LENGTH:
        raise ResumeError(*TOO_LONG)


def _reader_for(file):
    if PDF in file[:1024]:  # some programs write a few bytes before it, and every PDF reader accepts that
        return _pdf
    if file.startswith(ZIP):
        return _word
    raise ResumeError(*PASSWORD if file.startswith(OLD_OFFICE) and LOCKED in file else WRONG_TYPE)


def _pdf(file):
    from pypdf import PdfReader, apply_configuration  # loaded only now, so that the backend wakes up faster

    with apply_configuration(
        zlib_maximum_output_length=MAX_UNPACKED_BYTES,
        lzw_maximum_output_length=MAX_UNPACKED_BYTES,
        stream_parsing_work_maximum_count=MAX_PDF_PAGE_PARTS,
    ):
        reader = PdfReader(BytesIO(file))
        if reader.is_encrypted and not reader.decrypt(""):  # many PDFs only forbid printing and open without a password
            raise ResumeError(*PASSWORD)
        if len(reader.pages) > MAX_RESUME_PAGES:
            raise ResumeError(*TOO_LONG)
        text = ""
        for page in reader.pages:
            text += page.extract_text() + "\n"
            _check_length(text)
        return text


def _word(file):
    """Read the main text and the page headers, where some people write their name and address."""
    with zipfile.ZipFile(BytesIO(file)) as parts:
        main, = _linked(parts, "", "officeDocument") or [None]
        document = main and _xml(parts, main)
        if document is None or _kind(document) != "document":  # an Excel file has a "workbook" here
            raise ResumeError(*WRONG_TYPE)
        headers = [_text(_xml(parts, name)) for name in _linked(parts, main, "header")]
        return "\n".join(dict.fromkeys([*headers, _text(document)]))  # the first page can have the same header again


def _linked(parts, name, kind):
    """Return the names of the parts of this kind that belong to a part. The empty name is the whole file."""
    folder, last = posixpath.split(name)
    links = f"{folder}/_rels/{last}.rels".lstrip("/")
    if links not in parts.namelist():
        return []
    return [posixpath.normpath(posixpath.join("/", folder, link.get("Target"))).lstrip("/")
            for link in _xml(parts, links) if link.get("Type", "").endswith(f"/{kind}")]


def _xml(parts, name):
    with parts.open(name) as part:
        content = part.read(MAX_UNPACKED_BYTES + 1)
    if len(content) > MAX_UNPACKED_BYTES:
        raise ResumeError(*TOO_LONG)
    return ElementTree.fromstring(content)


def _kind(element):
    return element.tag.rpartition("}")[2]


def _text(element):
    """Return the text of an element and everything in it."""
    kind = _kind(element)
    if kind in SKIPPED:
        return ""
    if kind == "t":
        return element.text or ""
    if kind == "tr":
        return _row([_text(cell).strip() for cell in element])
    text = SIGNS.get(kind, "") + "".join(map(_text, element))
    if kind == "txbxContent":  # a text box stands in the middle of a paragraph, but it is no part of it
        return f"\n{text}\n"
    return f"{text}\n" if kind == "p" else text


def _row(cells):
    """A row of a normal table is one line, so a degree keeps its year. A table can also hold the whole layout."""
    layout = any("\n" in cell for cell in cells)
    return ("\n" if layout else " | ").join(filter(None, cells)) + "\n"


def _clean(text):
    """Use one form for each letter, drop invisible signs, extra spaces and empty lines. A tab still separates."""
    text = unicodedata.normalize("NFKC", NEW_LINES.sub("\n", text)).replace("\u2010", "-")
    text = "".join(sign for sign in text if sign in "\n\t" or unicodedata.category(sign) not in INVISIBLE)
    text = SPACED_LETTERS.sub(_joined, text)
    text = re.sub(r" ?\t[\t ]*", "\t", re.sub(r"[^\S\n\t]+", " ", text))
    return "\n".join(filter(None, map(str.strip, text.split("\n"))))


def _joined(line):
    """Turn "M E E R A   S A M P L E K A R" into two words, or into one when all gaps are equal."""
    return " ".join(word.replace(" ", "") for word in re.split(r" {2,}", line[0].strip()))
