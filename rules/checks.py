"""The rules. One function per rule group; each returns a list of Findings.

Every rule is deterministic: no AI, no randomness, no clock. The same pack always
gives the same findings.
"""

from collections import OrderedDict
from typing import Dict, List, Optional

from . import config
from .models import Evidence, ExtractedDocument, ExtractedPack, Finding
from .normalize import comparable, compare_key, revision_order


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _label(doc: ExtractedDocument) -> str:
    base = config.DOCUMENT_LABELS.get(doc.document_type, doc.document_type)
    if doc.document_type == "drawing":
        number = doc.field("drawing_number").value or doc.field("drawing_number").normalized
        if number:
            return f"drawing {number}"
    return base


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _join(items: List[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _display(doc: ExtractedDocument, field: str) -> Optional[str]:
    f = doc.field(field)
    if field == "drawing_revision" and f.normalized:
        return f"Rev {f.normalized}"     # title blocks write "B", letters write "Revision C"
    return f.value if f.value is not None else f.normalized


def _evidence(doc: ExtractedDocument, field: str) -> Evidence:
    f = doc.field(field)
    return Evidence(
        file_name=doc.file_name,
        document_type=doc.document_type,
        field=field,
        value=f.value,
        normalized=f.normalized,
        confidence=f.confidence,
        page=f.page,
        regions=f.regions,
        needs_review=f.needs_review,
    )


def _key(doc: ExtractedDocument, field: str) -> Optional[str]:
    return compare_key(field, doc.field(field).normalized)


def _of_type(pack: ExtractedPack, doc_type: str) -> List[ExtractedDocument]:
    return [d for d in pack.documents if d.document_type == doc_type]


def _approval_source(pack: ExtractedPack) -> Optional[ExtractedDocument]:
    """The document whose drawing number/revision counts as approved (NOC first)."""
    for doc_type in config.APPROVAL_SOURCES:
        for doc in sorted(_of_type(pack, doc_type), key=lambda d: d.file_name):
            if _key(doc, "drawing_revision") or _key(doc, "drawing_number"):
                return doc
    return None


# --------------------------------------------------------------------------
# C1, C2, C3: the documents in the pack
# --------------------------------------------------------------------------

def check_documents(pack: ExtractedPack) -> List[Finding]:
    findings: List[Finding] = []
    types = [d.document_type for d in pack.documents]

    # If any document's type is uncertain, a "missing" document might be in the
    # pack under the wrong type, so the coordinator should confirm.
    type_uncertain = any(
        d.document_type == "other" or d.document_type_needs_review for d in pack.documents
    )

    # C1 missing document
    for doc_type in config.REQUIRED_DOCUMENT_TYPES:
        if doc_type not in types:
            label = config.DOCUMENT_LABELS[doc_type]
            findings.append(Finding(
                id=f"missing_document:{doc_type}",
                rule_id="C1",
                type="missing_document",
                severity="blocker",
                field="document_type",
                documents=[],
                expected=doc_type,
                needs_review=type_uncertain,
                detail=f"No {label} in the pack",
            ))

    # C2 duplicate document
    for doc_type in config.SINGLE_DOCUMENT_TYPES:
        docs = sorted(_of_type(pack, doc_type), key=lambda d: d.file_name)
        if len(docs) > 1:
            names = [d.file_name for d in docs]
            findings.append(Finding(
                id=f"duplicate_document:{doc_type}",
                rule_id="C2",
                type="duplicate_document",
                severity="warning",
                field="document_type",
                documents=names,
                expected=doc_type,
                detail=f"The pack has {len(docs)} {config.DOCUMENT_LABELS[doc_type]} files "
                       f"({_join(names)}); keep only the current one",
            ))

    # C3 unrecognised document
    for doc in sorted(pack.documents, key=lambda d: d.file_name):
        if doc.document_type == "other":
            findings.append(Finding(
                id=f"unrecognised_document:{doc.file_name}",
                rule_id="C3",
                type="unrecognised_document",
                severity="warning",
                field="document_type",
                documents=[doc.file_name],
                needs_review=True,
                detail=f"{doc.file_name} was not recognised as an appointment letter, Ejari, "
                       f"NOC or drawing; confirm what it is or remove it",
            ))

    return findings


# --------------------------------------------------------------------------
# F1: required fields
# --------------------------------------------------------------------------

def check_required_fields(pack: ExtractedPack) -> List[Finding]:
    findings: List[Finding] = []
    for doc in sorted(pack.documents, key=lambda d: d.file_name):
        for field in config.REQUIRED_FIELDS.get(doc.document_type, []):
            if _key(doc, field) is None:
                findings.append(Finding(
                    id=f"missing_field:{field}:{doc.file_name}",
                    rule_id="F1",
                    type="missing_field",
                    severity="blocker",
                    field=field,
                    documents=[doc.file_name],
                    evidence=[_evidence(doc, field)],
                    needs_review=doc.document_type_needs_review,
                    detail=f"{_cap(_label(doc))} does not show a {config.FIELD_LABELS[field]}",
                ))
    return findings


# --------------------------------------------------------------------------
# X1, X2, X3: details that must agree across documents
# --------------------------------------------------------------------------

def check_consistency(pack: ExtractedPack) -> List[Finding]:
    findings: List[Finding] = []
    for field, rule_id in config.COMPARED_FIELDS.items():
        # Unrecognised documents (C3) don't get a vote: we don't know what they are.
        docs = sorted(
            (d for d in pack.documents if d.document_type != "other" and _key(d, field) is not None),
            key=lambda d: d.file_name,
        )
        groups: Dict[str, List[ExtractedDocument]] = OrderedDict()
        for d in docs:
            groups.setdefault(_key(d, field), []).append(d)
        if len(groups) < 2:
            continue

        sizes = sorted((len(g) for g in groups.values()), reverse=True)
        has_majority = sizes[0] > sizes[1]
        evidence = [_evidence(d, field) for d in docs]
        needs_review = any(e.needs_review for e in evidence)
        field_label = config.FIELD_LABELS[field]

        def says(group: List[ExtractedDocument]) -> str:
            verb = "says" if len(group) == 1 else "say"
            return f"{_join([_label(d) for d in group])} {verb} {_display(group[0], field)}"

        if has_majority:
            majority_key = max(groups, key=lambda k: len(groups[k]))
            majority = groups[majority_key]
            minority = [g for k, g in groups.items() if k != majority_key]
            at_fault = sorted(d.file_name for g in minority for d in g)
            detail = "; ".join(says(g) for g in minority) + "; " + says(majority)
            expected = _display(majority[0], field)
        else:
            at_fault = [d.file_name for d in docs]
            detail = (f"The documents disagree on the {field_label} and no value is in the "
                      f"majority: " + "; ".join(says(g) for g in groups.values()))
            expected = None

        findings.append(Finding(
            id=f"mismatch:{field}:{'+'.join(at_fault)}",
            rule_id=rule_id,
            type="mismatch",
            severity="blocker",
            field=field,
            documents=at_fault,
            expected=expected,
            evidence=evidence,
            needs_review=needs_review,
            detail=_cap(detail),
        ))
    return findings


# --------------------------------------------------------------------------
# D1, D2, R1, R2, R3: drawings and revisions
# --------------------------------------------------------------------------

def check_drawings(pack: ExtractedPack) -> List[Finding]:
    findings: List[Finding] = []
    drawings = sorted(_of_type(pack, "drawing"), key=lambda d: d.file_name)

    # R3 the NOC and the appointment letter approve different things
    nocs = _of_type(pack, "noc")
    letters = _of_type(pack, "appointment_letter")
    if nocs and letters:
        noc, letter = sorted(nocs, key=lambda d: d.file_name)[0], sorted(letters, key=lambda d: d.file_name)[0]
        for field in ("drawing_number", "drawing_revision"):
            a, b = _key(noc, field), _key(letter, field)
            if a and b and a != b:
                ev = [_evidence(noc, field), _evidence(letter, field)]
                findings.append(Finding(
                    id=f"conflicting_approvals:{field}",
                    rule_id="R3",
                    type="conflicting_approvals",
                    severity="warning",
                    field=field,
                    documents=sorted([noc.file_name, letter.file_name]),
                    expected=_display(noc, field),
                    evidence=ev,
                    needs_review=any(e.needs_review for e in ev),
                    detail=f"NOC refers to {_display(noc, field)} but the appointment letter "
                           f"refers to {_display(letter, field)}; the NOC is used as the approval",
                ))

    source = _approval_source(pack)
    if source is None or not drawings:
        return findings      # C1 / F1 already report what is missing

    src_label = config.DOCUMENT_LABELS[source.document_type]
    approved_number = _key(source, "drawing_number")
    approved_rev = _key(source, "drawing_revision")

    # D1 the approved drawing is not in the pack
    if approved_number:
        numbers = {_key(d, "drawing_number") for d in drawings}
        if approved_number not in numbers and None not in numbers:
            findings.append(Finding(
                id=f"missing_drawing:{approved_number}",
                rule_id="D1",
                type="missing_drawing",
                severity="blocker",
                field="drawing_number",
                documents=[],
                expected=_display(source, "drawing_number"),
                evidence=[_evidence(source, "drawing_number")],
                needs_review=source.field("drawing_number").needs_review,
                detail=f"{_cap(src_label)} approves drawing {_display(source, 'drawing_number')}, "
                       f"but it is not in the pack",
            ))

    for d in drawings:
        number = _key(d, "drawing_number")

        # D2 a drawing the approval does not mention
        if approved_number and number and number != approved_number:
            ev = [_evidence(d, "drawing_number"), _evidence(source, "drawing_number")]
            findings.append(Finding(
                id=f"unreferenced_drawing:{d.file_name}",
                rule_id="D2",
                type="unreferenced_drawing",
                severity="warning",
                field="drawing_number",
                documents=[d.file_name],
                expected=_display(source, "drawing_number"),
                evidence=ev,
                needs_review=any(e.needs_review for e in ev),
                detail=f"{_cap(_label(d))} is not the drawing the {src_label} approves "
                       f"({_display(source, 'drawing_number')}), so it may not be approved",
            ))
            continue

        # R1, R2 revision against the approved revision
        rev = _key(d, "drawing_revision")
        if not approved_rev or not rev or rev == approved_rev:
            continue
        ev = [_evidence(d, "drawing_revision"), _evidence(source, "drawing_revision")]
        here, there = _display(d, "drawing_revision"), _display(source, "drawing_revision")
        a, b = revision_order(rev), revision_order(approved_rev)
        if a and b and comparable(a, b):
            if a < b:
                kind, rule_id = "outdated_revision", "R1"
                detail = f"{_cap(_label(d))} is {here}; the {src_label} approves {there}"
            else:
                kind, rule_id = "unapproved_revision", "R2"
                detail = (f"{_cap(_label(d))} is {here}, newer than the {there} the "
                          f"{src_label} approves; the new revision needs approval")
        else:
            kind, rule_id = "revision_mismatch", "R2"
            detail = f"{_cap(_label(d))} is {here}; the {src_label} approves {there}"
        findings.append(Finding(
            id=f"{kind}:drawing_revision:{d.file_name}",
            rule_id=rule_id,
            type=kind,
            severity="blocker",
            field="drawing_revision",
            documents=[d.file_name],
            expected=there,
            evidence=ev,
            needs_review=any(e.needs_review for e in ev),
            detail=detail,
        ))

    return findings


ALL_CHECKS = [check_documents, check_required_fields, check_consistency, check_drawings]
