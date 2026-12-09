# Rules (Person 2)

Deterministic Python checks on the extraction output. **AI reads, rules decide:** no AI, randomness or clock is involved here, so the same pack always gives the same findings.

**Input:** one extracted pack, as in `data/extracted/<pack_id>.json` (see [`extraction/README.md`](../extraction/README.md)).
**Output:** a `PackResult` with findings, a pack status and a list of low-confidence values to confirm. Sample output for every pack is in `data/findings/`, and for the replacement demo in `data/findings_replacements/`.

## The rules

| ID | Type | Severity | Fires when |
|---|---|---|---|
| C1 | `missing_document` | blocker | No appointment letter, Ejari, NOC or drawing in the pack |
| C2 | `duplicate_document` | warning | Two or more appointment letters, Ejaris or NOCs |
| C3 | `unrecognised_document` | warning | Extraction classified a file as `other` |
| F1 | `missing_field` | blocker | A field that document type needs is empty (see `config.REQUIRED_FIELDS`) |
| X1 / X2 / X3 | `mismatch` | blocker | Unit / tenant / contractor differs across documents |
| D1 | `missing_drawing` | blocker | The NOC approves a drawing number that is not in the pack |
| D2 | `unreferenced_drawing` | warning | A drawing in the pack is not the one the NOC approves |
| R1 | `outdated_revision` | blocker | Drawing revision is older than the approved one |
| R2 | `unapproved_revision` / `revision_mismatch` | blocker | Drawing revision is newer than approved / different but not orderable (e.g. P1 vs C1) |
| R3 | `conflicting_approvals` | warning | NOC and appointment letter refer to different drawing numbers or revisions |

How they decide:

- **Mismatches (X1-X3):** documents with no value are skipped (the Ejari has no contractor). The most common value is taken as correct and only the documents that differ are flagged. On a tie, every document is flagged and `expected` is `null`.
- **Approved drawing (D1, D2, R1-R3):** taken from the NOC; if there is no NOC, from the appointment letter.
- **Comparison:** uses `normalized`, plus extra clean-up of formatting-only differences (`L.L.C.` = `LLC`, `&` = `AND`, `G12` = `G-12`, `Shop No. G-118` = `G-118`, `Revision C` = `C`). No fuzzy matching: `SAFFRON LANE GENERAL TRADING LLC` and `SAFFRON LANE TRADING LLC` are flagged.
- **Not checked on purpose:** `document_date`. Documents are issued on different days, and the corrected NOC in pack_02 has a new date but must clear the issue.
- **Low confidence:** never hides or decides a finding. A finding is marked `needs_review: true` if any value it relies on is low-confidence. All low-confidence values are also listed in `review_items` for the coordinator to confirm. They are kept separate from findings because extraction marks the document type of most drawings as uncertain even though it is correct, and making those findings would flag every pack.

Settings (required documents and fields, compared fields, approval source) are in [`config.py`](config.py). They follow the project scope and are **not yet verified against current DDA requirements**.

## Output

```jsonc
{
  "pack_id": "pack_02_unit_mismatch",
  "ruleset_version": "1.0",
  "status": "not_ready",           // not_ready: any blocker | check_first: warnings only | ready: no findings
  "blocker_count": 1,
  "warning_count": 0,
  "findings": [{
    "id": "mismatch:unit_number:noc.pdf",   // stable across re-checks
    "rule_id": "X1",                         // use this to pick the DDA guideline citation
    "type": "mismatch",                      // same names as ground_truth.json
    "severity": "blocker",
    "field": "unit_number",
    "documents": ["noc.pdf"],                // files at fault
    "expected": "Unit 204",
    "evidence": [{ "file_name": "noc.pdf", "value": "Unit 240", "page": 1, "regions": [...], "confidence": 0.9, "needs_review": false, ... }],
    "needs_review": true,
    "detail": "NOC says Unit 240; appointment letter, drawing A-101 and Ejari say Unit 204"
  }],
  "review_items": [{ "file_name": "appointment_letter.pdf", "field": "unit_number", "value": "Unit 204", "confidence": 0.65, "page": 1 }]
}
```

`evidence` holds every value the finding compared, with page and position, so the interface can highlight them.

## Using it

```python
from rules import check_pack, replace_document, diff_results

result = check_pack(pack_dict)              # pack_dict = one data/extracted/<pack_id>.json
result.status                                # "not_ready"
result.model_dump()                          # plain dict for the API / JSON

# Coordinator replaces a file: extract only that file, swap it in, re-check
from extraction.extract import extract_file
new_pack = replace_document(pack_dict, extract_file("uploads/noc.pdf"))
after = check_pack(new_pack)
diff_results(result, after)                  # cleared / opened / unchanged finding ids
```

`replace_document` matches by file name; a new file name is added (e.g. uploading a missing NOC).

## Commands (from the repo root)

```powershell
python -m rules                                             # check every pack, write data/findings*/ and print a summary
python -m rules data\extracted\pack_07_demo_three_issues.json   # check one pack
python -m pytest                                            # tests
```

## Tests

`tests/test_rules.py` (30 tests):

- every sample pack gives **exactly** the issues in its `ground_truth.json`, with no misses and no extra flags
- the replacement files clear (pack_02, pack_04) or reopen (pack_01: tenant + Rev D) issues as their notes say
- edge cases the samples don't cover: ties, duplicates, missing fields, unrecognised files, formatting-only differences, conflicting approvals, wrong drawing number, numbered and prefixed revisions, low confidence, uploading a missing NOC

## Limits

- The NOC and appointment letter each give **one** drawing number and revision (that is all extraction returns), so packs with several approved drawings are only partly checked.
- Majority vote assumes most documents are right. With only two documents disagreeing, it reports a tie instead of guessing.
- No validity checks (Ejari period, NOC expiry, licences, signatures). Those need new extracted fields and confirmed DDA requirements.
