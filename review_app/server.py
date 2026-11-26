"""Small web service behind the report review tool.

It does two things:

1. serves the annotation page in ``static/``
2. answers one question -- "given this text, where is the personal
   information?" -- by calling the same ``AnonymizationPipeline`` the Streamlit
   app uses, so the suggestions a doctor sees are exactly what the app would
   have masked.

The anonymization logic itself is not touched here. This module only moves
entities in and out of the page.

Run it with:

    uvicorn review_app.server:app --port 8000

or use Launch_Review_Tool_Mac.command.
"""
from __future__ import annotations

from dataclasses import asdict
import os
from pathlib import Path
import tempfile
import threading
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from review_app.docx_export import Mark, build_anonymized_docx, build_marked_docx

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Backend entity labels -> the label the page shows. The model itself is a
# binary PHI tagger, so anything it finds arrives as "PHI" and maps to
# "unknown": the doctor assigns the real label. Only the rules are typed.
LABEL_MAP = {
    "FIRST_NAME": "patient_name",
    "LAST_NAME": "patient_name",
    "PERSON_NAME": "patient_name",
    "STAFF_NAME": "clinician",
    "HOSPITAL_NAME": "organisation",
    "ADDRESS": "location",
    "POSTAL_CITY": "location",
    "LOCATION": "location",
    "PATIENT_ID": "patient_id",
    "PHONE": "phone",
    "PHI": "unknown",
    "MISC": "unknown",
}

PROCESSING_MODES = {"mixed", "free_text_only", "auto"}
SUPPORTED_UPLOADS = {".docx", ".doc", ".txt"}

app = FastAPI(title="Report review tool")

# One pipeline per processing mode, built on first use. Loading the model takes
# a few seconds and about 1 GB of memory, so the detector is loaded once and
# shared between them.
_pipelines: dict[str, object] = {}
_lock = threading.Lock()


class Span(BaseModel):
    start: int
    end: int


class SuggestRequest(BaseModel):
    text: str
    mode: str = "mixed"
    # None means: use the threshold the model was evaluated with, from its
    # own final_config.json.
    threshold: float | None = None
    # What the doctor has already marked. Findings overlapping these are
    # reported separately as agreements rather than as new suggestions, so the
    # page can say what the model confirmed as well as what it added.
    existing: list[Span] = Field(default_factory=list)


def _rules_only() -> bool:
    """Run the regex rules without the model.

    Useful on a machine where the weights have not been downloaded, and for
    testing. The page notices and says the model is unavailable.
    """
    return os.environ.get("GREEK_ANON_RULES_ONLY", "").strip().lower() in {"1", "true", "yes"}


def _build_pipeline(mode: str):
    """The same configuration the Streamlit app uses, so both agree.

    Built here rather than imported from web_app so this service does not
    depend on a private function in it.
    """
    from greek_med_anonymizer.config import AppConfig, ModelConfig, RuleConfig
    from greek_med_anonymizer.pipeline import AnonymizationPipeline

    model = ModelConfig(enabled=False)
    if not _rules_only():
        from greek_med_anonymizer.model_store import ensure_model_dir

        model = ModelConfig(
            enabled=True,
            model_dir=str(ensure_model_dir()),
            labels_to_mask=["PHI", "PERSON_NAME", "HOSPITAL_NAME"],
        )

    config = AppConfig(
        mask_token="[REDACTED]",
        processing_mode=mode,
        rules=RuleConfig(phones=True, patient_ids=True, local_hospital=True),
        model=model,
    )
    pipeline = AnonymizationPipeline(config)

    # Share the detector with any pipeline already built: it holds a gigabyte
    # of weights and is otherwise identical.
    if pipeline.model_detector is not None:
        for existing in _pipelines.values():
            shared = getattr(existing, "model_detector", None)
            if shared is not None:
                pipeline.model_detector = shared
                break
    return pipeline


def _get_pipeline(mode: str):
    if mode not in PROCESSING_MODES:
        raise HTTPException(400, f"Unknown mode: {mode}")
    if mode not in _pipelines:
        _pipelines[mode] = _build_pipeline(mode)
    return _pipelines[mode]


def _uncovered(
    text: str, start: int, end: int, spans: list[Span]
) -> tuple[int, bool, list[list[int]]]:
    """How much of [start, end) the doctor has NOT already marked, and whether
    any of their marks touch it at all.

    Overlap alone is not agreement. If the pipeline finds
    "Καθηγητής: Β. Παπαδόπουλος" and the doctor marked only "Παπαδόπουλος",
    treating that as agreement would report the model as confirming the mark
    while the rest of the span quietly stays unmasked. The uncovered length is
    what tells the two apart.
    """
    pieces = sorted(
        (max(start, span.start), min(end, span.end))
        for span in spans
        if min(end, span.end) > max(start, span.start)
    )
    def weight(chunk: str) -> int:
        # Whitespace left between two marks is not a leak: "Β." and
        # "Παπαδόπουλος" marked separately still mask the whole name.
        return sum(1 for ch in chunk if not ch.isspace())

    def trimmed(low: int, high: int) -> list[int] | None:
        while low < high and text[low].isspace():
            low += 1
        while high > low and text[high - 1].isspace():
            high -= 1
        return [low, high] if high > low else None

    if not pieces:
        whole = trimmed(start, end)
        return weight(text[start:end]), False, [whole] if whole else []

    merged: list[list[int]] = []
    for low, high in pieces:
        if merged and low <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], high)
        else:
            merged.append([low, high])

    uncovered = 0
    gaps: list[list[int]] = []
    cursor = start
    for low, high in merged:
        uncovered += weight(text[cursor:low])
        gap = trimmed(cursor, low)
        if gap:
            gaps.append(gap)
        cursor = max(cursor, high)
    uncovered += weight(text[cursor:end])
    tail = trimmed(cursor, end)
    if tail:
        gaps.append(tail)
    return uncovered, True, gaps


def _surplus(
    text: str, entity, existing: list[Span], findings: list
) -> list[list[int]]:
    """Stretches of the doctor's marks that no finding covers.

    A mark wider than what the pipeline found is not agreement either: had the
    doctor not marked it, the extra would have been left in. Checked against
    every finding, not just this one, so a long mark covered by two findings
    between them still counts as agreed.
    """
    ranges = [(f.start, f.end) for f in findings]
    out: list[list[int]] = []
    for span in existing:
        if not (span.start < entity.end and entity.start < span.end):
            continue
        cursor = span.start
        for low, high in sorted(ranges):
            if high <= cursor or low >= span.end:
                continue
            if low > cursor:
                out.append([cursor, min(low, span.end)])
            cursor = max(cursor, high)
            if cursor >= span.end:
                break
        if cursor < span.end:
            out.append([cursor, span.end])

    trimmed: list[list[int]] = []
    for low, high in out:
        while low < high and text[low].isspace():
            low += 1
        while high > low and text[high - 1].isspace():
            high -= 1
        if high > low:
            trimmed.append([low, high])
    return trimmed


@app.get("/health")
def health() -> dict:
    """What the page shows in the status line, and the model's own threshold."""
    info: dict = {"status": "ok"}
    pipeline = _get_pipeline("mixed")
    detector = getattr(pipeline, "model_detector", None)
    if detector is None:
        info["model"] = "rules only"
        info["model_available"] = False
        return info

    from greek_med_anonymizer.model_store import selected_model_name

    info["model"] = selected_model_name()
    info["model_available"] = True
    info["threshold"] = detector.threshold
    info["word_snap"] = detector.word_snap
    return info


@app.post("/suggest")
def suggest(request: SuggestRequest) -> dict:
    """Run the pipeline and return where it thinks the personal information is."""
    if not request.text.strip():
        return {"suggestions": []}

    pipeline = _get_pipeline(request.mode)

    # The threshold lives on the detector instance, so it is set under a lock
    # rather than per call. One doctor at a time, but uvicorn can still run two
    # requests at once if the page sends them quickly.
    with _lock:
        detector = getattr(pipeline, "model_detector", None)
        previous = None
        if detector is not None and request.threshold is not None:
            previous = detector.threshold
            detector.threshold = request.threshold
        try:
            result = pipeline.anonymize_text(request.text)
        finally:
            if detector is not None and previous is not None:
                detector.threshold = previous

    suggestions: list[dict] = []
    agreed: list[dict] = []
    wider: list[dict] = []
    for entity in result.entities:
        item = asdict(entity)
        item["ui_label"] = LABEL_MAP.get(entity.label, "unknown")
        # Only the model is untyped; everything else came from a named rule.
        item["origin"] = "model" if entity.source.startswith("model:") else "rule"

        uncovered, touches, gaps = _uncovered(
            request.text, entity.start, entity.end, request.existing
        )
        surplus = _surplus(request.text, entity, request.existing, result.entities)
        if not touches:
            suggestions.append(item)
        elif uncovered == 0 and not surplus:
            # Same span on both sides: real agreement.
            agreed.append(item)
        else:
            # Found more than the doctor marked. Not agreement, and it must not
            # be swallowed: the uncovered part would go unmasked unnoticed.
            item["uncovered"] = uncovered
            # The exact stretches the doctor has not marked, so the page can
            # show what would be added rather than just say that something is.
            item["gaps"] = gaps
            # The mirror case: the doctor marked more than this found. Masking
            # is unaffected -- their mark covers it -- but the model came up
            # short, and recording that as agreement would flatter it.
            item["surplus"] = surplus
            wider.append(item)

    return {
        "suggestions": suggestions,
        # Findings wholly inside what the doctor already marked. Not shown as
        # suggestions -- counted, so the page can report agreement.
        "agreed": agreed,
        # Findings that start or end outside the doctor's mark. The page offers
        # these as a widening, because part of them is currently unmasked.
        "wider": wider,
        "threshold": request.threshold,
        "mode": request.mode,
    }


@app.post("/extract")
async def extract(file: UploadFile = File(...)) -> dict:
    """Turn an uploaded .docx / .doc / .txt into plain text for the editor."""
    from greek_med_anonymizer.io_utils import read_input_text

    name = Path(file.filename or "report")
    suffix = name.suffix.lower()
    if suffix not in SUPPORTED_UPLOADS:
        raise HTTPException(
            400,
            f"{name.name}: only {', '.join(sorted(SUPPORTED_UPLOADS))} files can be opened.",
        )

    payload = await file.read()
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir) / name.name
        temp_path.write_bytes(payload)
        try:
            text = read_input_text(temp_path)
        except Exception as exc:  # the converter chain explains itself well
            raise HTTPException(400, f"{name.name}: {exc}") from exc

    return {"filename": name.name, "text": text}


class MarkIn(BaseModel):
    start: int
    end: int
    label: str = "unknown"
    text: str = ""
    note: str | None = None


class ExportRequest(BaseModel):
    text: str
    marks: list[MarkIn] = Field(default_factory=list)
    # "marked" keeps the report and shades what was found; "anon" masks it.
    kind: str = "marked"
    filename: str = "report"


DOCX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


@app.post("/export/docx")
def export_docx(request: ExportRequest) -> Response:
    """Build one of the two Word documents and send it back for download."""
    if request.kind not in {"marked", "anon"}:
        raise HTTPException(400, f"Unknown export kind: {request.kind}")

    marks = [
        Mark(start=m.start, end=m.end, label=m.label, text=m.text, note=m.note)
        for m in request.marks
        if 0 <= m.start < m.end <= len(request.text)
    ]

    if request.kind == "marked":
        payload = build_marked_docx(request.text, marks)
        suffix = ".marked.docx"
    else:
        payload = build_anonymized_docx(request.text, marks)
        suffix = ".anon.docx"

    stem = Path(request.filename).stem or "report"

    # HTTP headers are latin-1. Greek letters are alphanumeric, so filtering on
    # isalnum() alone let them through and the response failed to encode -- a
    # 500 for any report with a Greek name. Send a plain ASCII name for the
    # header itself and the real one in the RFC 5987 form beside it.
    ascii_stem = "".join(
        ch if ch.isascii() and (ch.isalnum() or ch in "-_ ") else "_" for ch in stem
    ).strip("_ ") or "report"
    encoded = quote(f"{stem}{suffix}", safe="")

    return Response(
        content=payload,
        media_type=DOCX_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_stem}{suffix}"; '
                f"filename*=UTF-8''{encoded}"
            )
        },
    )


@app.get("/version")
def version() -> dict:
    """Which page file this server is actually serving, and its checksum.

    Open http://localhost:8000/version to tell a stale browser cache apart from
    a stale file on disk: the checksum here is the file the server reads, so if
    it matches the file you edited, anything different on screen came from the
    cache.
    """
    import hashlib

    page = STATIC_DIR / "index.html"
    if not page.is_file():
        return {"page": str(page), "error": "not found"}
    payload = page.read_bytes()
    return {
        "page": str(page),
        "bytes": len(payload),
        "md5": hashlib.md5(payload).hexdigest(),
        "modified": page.stat().st_mtime,
    }


@app.get("/")
def index() -> FileResponse:
    # Never let the browser keep this page. It is a single file that changes
    # whenever the tool does, and a doctor reopening the tool should not be
    # looking at an older version of it without knowing.
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={"Cache-Control": "no-store, must-revalidate"},
    )


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
