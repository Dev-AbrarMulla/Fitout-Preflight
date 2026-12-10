"""Read one PDF: saved results from data/ (EXTRACTION_MODE=saved) or Azure (EXTRACTION_MODE=live)."""
import hashlib
import json
import logging
import tempfile
import time
from functools import cache
from pathlib import Path

from opentelemetry import trace

from api.config import settings

log = logging.getLogger("fitout.extraction")
tracer = trace.get_tracer("fitout")


RAW_KEY = "_azure_raw"  # carries Azure's full answer from live mode to pipeline.ingest; never stored in the result


class ExtractionError(Exception):
    status_code = 422  # no saved result for this file


class LiveExtractionError(ExtractionError):
    status_code = 502  # Azure call failed


@cache
def sample_pack_ids() -> frozenset[str]:
    """The 8 building packs. samples/holdout/ is never listed or read."""
    return frozenset(p.name for p in (settings.samples_dir / "packs").iterdir() if p.is_dir())


@cache
def _saved_index() -> dict[str, tuple[Path, str]]:
    """sha256 of each sample PDF -> (saved handover file, file name inside it)."""
    index = {}
    for samples, extracted in (("packs", "extracted"), ("replacements", "extracted_replacements")):
        for pdf in (settings.samples_dir / samples).glob("*/*.pdf"):
            saved = settings.data_dir / extracted / f"{pdf.parent.name}.json"
            index[hashlib.sha256(pdf.read_bytes()).hexdigest()] = (saved, pdf.name)
    return index


def _saved(data: bytes, file_name: str, sample_pack_id: str | None, replacement: bool) -> tuple[dict, str]:
    hit = _saved_index().get(hashlib.sha256(data).hexdigest())
    if hit is None and sample_pack_id in sample_pack_ids():
        hit = (settings.data_dir / ("extracted_replacements" if replacement else "extracted") / f"{sample_pack_id}.json", file_name)
    if hit and hit[0].exists():
        saved, name = hit
        for doc in json.loads(saved.read_text(encoding="utf-8"))["documents"]:
            if doc["file_name"] == name:
                return {**doc, "file_name": file_name}, f"{saved.parent.name}/{saved.name}"
    raise ExtractionError(
        f"No saved extraction for {file_name!r} (EXTRACTION_MODE=saved only knows the sample PDFs in "
        "samples/packs and samples/replacements). Upload a sample file or use EXTRACTION_MODE=live."
    )


def _live(data: bytes, file_name: str) -> tuple[dict, str]:
    from extraction.extract import extract_file

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / file_name  # extract_file() takes the document's file name from the path
        path.write_bytes(data)
        holder: dict = {}
        try:
            doc = extract_file(path, raw_out=holder)
        except Exception as e:
            raise LiveExtractionError(f"Live extraction of {file_name!r} failed: {e!r}") from e
    if "raw" in holder:
        # Passed to pipeline.ingest, which stores it next to the PDF and removes it from the document
        doc = {**doc, RAW_KEY: holder["raw"]}
    return doc, "live"


def extract(data: bytes, file_name: str, sample_pack_id: str | None = None, replacement: bool = False):
    """Return (handover document, source, duration_ms) for one file."""
    start = time.perf_counter()
    with tracer.start_as_current_span("extraction", attributes={"mode": settings.extraction_mode, "file_name": file_name}) as span:
        if settings.extraction_mode == "live":
            doc, source = _live(data, file_name)
        else:
            doc, source = _saved(data, file_name, sample_pack_id, replacement)
        duration_ms = round((time.perf_counter() - start) * 1000, 1)
        span.set_attribute("duration_ms", duration_ms)
    log.info("extraction mode=%s file=%s duration_ms=%s", settings.extraction_mode, file_name, duration_ms)
    return doc, source, duration_ms
