"""Write the two Word documents the review tool exports.

``marked``  the report exactly as written, with every mark shaded in its
            label's colour and a key at the end. It still holds the real
            patient data: it is the record of what was identified, not
            something to hand on.
``anon``    the same report with every mark replaced by the mask token.

The file is assembled as Office Open XML in a zip, the same way ``docx_io``
reads one, so the project gains no new dependency.
"""
from __future__ import annotations

from dataclasses import dataclass
import io
import zipfile

# Shading per label, a step darker than the page's own palette so the marks
# stay visible on screen and in print.
LABEL_FILLS = {
    "patient_name": "C7D2FE",
    "clinician":    "FECDD3",
    "organisation": "A7F3D0",
    "location":     "BFDBFE",
    "patient_id":   "DDD6FE",
    "phone":        "FED7AA",
    "date":         "FDE68A",
    "time":         "FEF08A",
    "age":          "99F6E4",
    "other":        "F5D0FE",
    "unknown":      "E5E7EB",
}

LABEL_NAMES = {
    "patient_name": "Patient name",
    "clinician":    "Clinician",
    "organisation": "Organisation",
    "location":     "Location",
    "patient_id":   "Patient ID",
    "phone":        "Phone",
    "date":         "Date",
    "time":         "Time",
    "age":          "Age",
    "other":        "Other",
    "unknown":      "Unclassified",
}

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

CONTENT_TYPES = (
    "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
    "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>"
    "<Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>"
    "<Default Extension='xml' ContentType='application/xml'/>"
    "<Override PartName='/word/document.xml' ContentType='application/vnd.openxmlformats-"
    "officedocument.wordprocessingml.document.main+xml'/>"
    "</Types>"
)

RELS = (
    "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
    "<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>"
    "<Relationship Id='rId1' Target='word/document.xml' "
    "Type='http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument'/>"
    "</Relationships>"
)


@dataclass(slots=True)
class Mark:
    start: int
    end: int
    label: str
    text: str
    note: str | None = None


def escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _run(text: str, fill: str | None = None, bold: bool = False) -> str:
    if not text:
        return ""
    properties = ""
    if fill or bold:
        parts = []
        if bold:
            parts.append("<w:b/>")
        if fill:
            parts.append(f"<w:shd w:val='clear' w:color='auto' w:fill='{fill}'/>")
        properties = f"<w:rPr>{''.join(parts)}</w:rPr>"
    # A tab inside a run has to be its own element, or Word drops it.
    pieces = []
    for index, chunk in enumerate(text.split("\t")):
        if index:
            pieces.append("<w:tab/>")
        if chunk:
            pieces.append(f"<w:t xml:space='preserve'>{escape(chunk)}</w:t>")
    return f"<w:r>{properties}{''.join(pieces)}</w:r>"


def _paragraph(runs: str, style: str | None = None) -> str:
    properties = f"<w:pPr><w:pStyle w:val='{style}'/></w:pPr>" if style else ""
    return f"<w:p>{properties}{runs}</w:p>"


def _marked_body(text: str, marks: list[Mark]) -> str:
    """The report with each mark shaded, paragraph by paragraph."""
    ordered = sorted(marks, key=lambda m: m.start)
    paragraphs: list[str] = []
    line_start = 0

    for line in text.split("\n"):
        line_end = line_start + len(line)
        runs: list[str] = []
        cursor = line_start

        for mark in ordered:
            # Only the part of the mark that falls inside this line.
            start = max(mark.start, line_start)
            end = min(mark.end, line_end)
            if end <= start or mark.end <= line_start or mark.start >= line_end:
                continue
            if start > cursor:
                runs.append(_run(text[cursor:start]))
            fill = LABEL_FILLS.get(mark.label, LABEL_FILLS["unknown"])
            runs.append(_run(text[start:end], fill=fill, bold=True))
            cursor = end

        if cursor < line_end:
            runs.append(_run(text[cursor:line_end]))
        paragraphs.append(_paragraph("".join(runs)))
        line_start = line_end + 1  # step over the newline

    return "".join(paragraphs)


def _key_body(marks: list[Mark]) -> str:
    """A key at the end: which colour meant what, and any notes."""
    if not marks:
        return ""

    out = [
        _paragraph(_run("", )),
        _paragraph(_run("Marked information", bold=True)),
    ]

    used: list[str] = []
    for mark in marks:
        if mark.label not in used:
            used.append(mark.label)

    for label in used:
        fill = LABEL_FILLS.get(label, LABEL_FILLS["unknown"])
        name = LABEL_NAMES.get(label, label)
        items = [m for m in marks if m.label == label]
        runs = _run("    ", fill=fill) + _run(f"  {name} — {len(items)}")
        out.append(_paragraph(runs))

    noted = [m for m in marks if m.note]
    if noted:
        out.append(_paragraph(_run("")))
        out.append(_paragraph(_run("Notes", bold=True)))
        for mark in noted:
            out.append(_paragraph(_run(f"{mark.text} — {mark.note}")))

    return "".join(out)


def _anon_text(text: str, marks: list[Mark], mask_token: str) -> str:
    parts: list[str] = []
    cursor = 0
    for mark in sorted(marks, key=lambda m: m.start):
        if mark.start < cursor:
            continue
        parts.append(text[cursor:mark.start])
        parts.append(mask_token)
        cursor = mark.end
    parts.append(text[cursor:])
    return "".join(parts)


def _package(body: str) -> bytes:
    document = (
        "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
        f"<w:document xmlns:w='{W_NS}'><w:body>{body}"
        "<w:sectPr><w:pgSz w:w='11906' w:h='16838'/>"
        "<w:pgMar w:top='1134' w:right='1134' w:bottom='1134' w:left='1134'/>"
        "</w:sectPr></w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", RELS)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def build_marked_docx(text: str, marks: list[Mark]) -> bytes:
    return _package(_marked_body(text, marks) + _key_body(marks))


def build_anonymized_docx(text: str, marks: list[Mark], mask_token: str = "[REDACTED]") -> bytes:
    masked = _anon_text(text, marks, mask_token)
    body = "".join(_paragraph(_run(line)) for line in masked.split("\n"))
    return _package(body)
