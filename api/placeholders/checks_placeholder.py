# TEMPORARY – replace with Person 2's module (checks/). Deliberately minimal: Person 2 owns the real rules.
"""Placeholder checks: missing document types, mismatched details, drawing revision differs from the reference."""
from collections import Counter

REQUIRED_TYPES = ("appointment_letter", "ejari", "noc", "drawing")
LABELS = {"appointment_letter": "appointment letter", "ejari": "Ejari", "noc": "NOC", "drawing": "drawing"}
# Dates legitimately differ between documents; drawing number and revision are covered by the revision rule.
MISMATCH_FIELDS = ("unit_number", "tenant_name", "contractor_name")


def _field(doc: dict, name: str) -> dict:
    return doc["fields"].get(name) or {}


def run_checks(pack: dict) -> list[dict]:
    docs = [d for d in pack["documents"] if d["document_type"] != "other"]
    findings = []

    present = {d["document_type"] for d in docs}
    for doc_type in REQUIRED_TYPES:
        if doc_type not in present:
            findings.append({
                "finding_id": f"missing_document:{doc_type}",
                "type": "missing_document",
                "field": "document_type",
                "documents": [],
                "values": {},
                "detail": f"No {LABELS[doc_type]} in the pack",
                # A misclassified document could be the one that looks missing.
                "needs_review": any(d.get("document_type_needs_review") for d in docs),
            })

    for name in MISMATCH_FIELDS:
        with_value = [d for d in docs if _field(d, name).get("normalized") is not None]
        counts = Counter(_field(d, name)["normalized"] for d in with_value).most_common()
        if len(counts) < 2:
            continue
        tie = counts[0][1] == counts[1][1]
        odd = [d for d in with_value if tie or _field(d, name)["normalized"] != counts[0][0]]
        files = sorted(d["file_name"] for d in odd)
        findings.append({
            "finding_id": f"mismatch:{name}:{'+'.join(files)}",
            "type": "mismatch",
            "field": name,
            "documents": files,
            "values": {d["file_name"]: _field(d, name).get("value") for d in with_value},
            "detail": f"{name} differs: " + "; ".join(f"{d['file_name']} says {_field(d, name).get('value')}" for d in with_value),
            "needs_review": any(_field(d, name).get("needs_review") for d in with_value),
        })

    references = [d for d in docs if d["document_type"] in ("noc", "appointment_letter")]
    for drawing in (d for d in docs if d["document_type"] == "drawing"):
        revision = _field(drawing, "drawing_revision").get("normalized")
        number = _field(drawing, "drawing_number").get("normalized")
        refs = [
            r for r in references
            if _field(r, "drawing_revision").get("normalized") is not None
            and _field(r, "drawing_number").get("normalized") in (None, number)
        ]
        differing = [r for r in refs if _field(r, "drawing_revision")["normalized"] != revision]
        if revision is None or not differing:
            continue
        involved = [drawing, *refs]
        findings.append({
            "finding_id": f"outdated_revision:{drawing['file_name']}",
            "type": "outdated_revision",
            "field": "drawing_revision",
            "documents": [drawing["file_name"]],
            "values": {d["file_name"]: _field(d, "drawing_revision").get("value") for d in involved},
            "detail": f"{drawing['file_name']} is revision {revision}; "
            + ", ".join(f"{LABELS[r['document_type']]} refers to {_field(r, 'drawing_revision')['normalized']}" for r in differing),
            "needs_review": any(_field(d, "drawing_revision").get("needs_review") for d in involved),
        })
    return findings
