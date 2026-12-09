"""Entry points: check a pack, replace one document, compare two checks."""

from typing import List, Union

from . import config
from .checks import ALL_CHECKS
from .models import (
    ExtractedDocument,
    ExtractedPack,
    Finding,
    FindingDiff,
    PackResult,
    ReviewItem,
)

_SEVERITY_ORDER = {"blocker": 0, "warning": 1}


def _as_pack(pack: Union[dict, ExtractedPack]) -> ExtractedPack:
    return pack if isinstance(pack, ExtractedPack) else ExtractedPack.model_validate(pack)


def _review_items(pack: ExtractedPack) -> List[ReviewItem]:
    items: List[ReviewItem] = []
    for doc in sorted(pack.documents, key=lambda d: d.file_name):
        if doc.document_type_needs_review:
            items.append(ReviewItem(
                file_name=doc.file_name,
                field="document_type",
                value=doc.document_type,
                confidence=doc.document_type_confidence,
            ))
        for name, f in sorted(doc.fields.items()):
            if f.needs_review and f.value is not None:
                items.append(ReviewItem(
                    file_name=doc.file_name, field=name, value=f.value,
                    confidence=f.confidence, page=f.page,
                ))
    return items


def check_pack(pack: Union[dict, ExtractedPack]) -> PackResult:
    """Run every rule on one pack (the extraction handover format)."""
    pack = _as_pack(pack)
    findings: List[Finding] = []
    for check in ALL_CHECKS:
        findings.extend(check(pack))
    findings.sort(key=lambda f: (_SEVERITY_ORDER[f.severity], f.rule_id, f.id))

    blockers = sum(f.severity == "blocker" for f in findings)
    warnings = sum(f.severity == "warning" for f in findings)
    status = "not_ready" if blockers else "check_first" if warnings else "ready"

    return PackResult(
        pack_id=pack.pack_id,
        ruleset_version=config.RULESET_VERSION,
        status=status,
        blocker_count=blockers,
        warning_count=warnings,
        findings=findings,
        review_items=_review_items(pack),
    )


def replace_document(pack: Union[dict, ExtractedPack],
                     new_doc: Union[dict, ExtractedDocument]) -> ExtractedPack:
    """A copy of the pack with one document swapped in (matched by file name).

    A file name not already in the pack is added, e.g. a missing NOC being uploaded.
    """
    pack = _as_pack(pack)
    new_doc = new_doc if isinstance(new_doc, ExtractedDocument) else ExtractedDocument.model_validate(new_doc)
    docs = [d for d in pack.documents if d.file_name != new_doc.file_name] + [new_doc]
    return pack.model_copy(update={"documents": docs})


def diff_results(old: PackResult, new: PackResult) -> FindingDiff:
    """Which findings cleared, opened or stayed between two checks."""
    old_ids = {f.id for f in old.findings}
    new_ids = {f.id for f in new.findings}
    return FindingDiff(
        cleared=sorted(old_ids - new_ids),
        opened=sorted(new_ids - old_ids),
        unchanged=sorted(old_ids & new_ids),
    )
