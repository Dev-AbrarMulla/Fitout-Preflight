# Extraction (Person 1)

Reads each permit document with **Azure AI Content Understanding** and returns the key fields with a **confidence score**, **page reference**, a **normalized value** for comparing, and a **needs-review flag**.

## Output: what the rest of the team uses

One file per pack in **`data/extracted/<pack_id>.json`**. Same structure as `samples/packs/<pack_id>/mock_extraction.json`, plus four new keys:

| Key | Where | Meaning |
|---|---|---|
| `normalized` | each field | Clean version for comparing: `Unit 215` → `215`, `Revision C` → `C`, names in UPPER CASE without trailing punctuation. **The checks should compare this, not `value`** |
| `needs_review` | each field | `true` if confidence is below the review threshold. Show it to the coordinator to confirm |
| `document_type_needs_review` | each document | Same, for the document type |
| `review_threshold` | each pack | The threshold used (currently **0.7**) |

Example field:

```json
"unit_number": {
  "value": "Unit 215",
  "normalized": "215",
  "confidence": 0.904,
  "page": 1,
  "regions": [{"page": 1, "polygon": [3.78, 3.36, 4.35, 3.36, 4.35, 3.54, 3.78, 3.54]}],
  "needs_review": false
}
```

- `value` is exactly as written on the document (`Unit 215`, `Revision C`). Show this in the UI. Use `normalized` when comparing documents.
- A field the document doesn't contain has `value: null` and `normalized: null` (e.g. the Ejari has no contractor or drawing).
- `regions` gives the position on the page (in inches) so the UI can highlight it.
- **Switch from the mock files to `data/extracted/`.** The mock files use a slightly different value style (`215`, `Rev C`) and have no `normalized` key.

## Fields

| Field | Appointment letter | Ejari | NOC | Drawing |
|---|---|---|---|---|
| `document_type` | ✓ | ✓ | ✓ | ✓ |
| `unit_number` | ✓ | ✓ | ✓ | ✓ |
| `tenant_name` | ✓ | ✓ | ✓ | ✓ |
| `contractor_name` | ✓ | – | ✓ | ✓ |
| `drawing_number` | referenced | – | referenced | ✓ |
| `drawing_revision` | referenced | – | approved rev | ✓ |
| `document_date` | ✓ | ✓ | ✓ | ✓ |

## Accuracy

| Test set | Fields correct | Flagged for review |
|---|---|---|
| Sample packs pack_01–pack_08 (30 documents) | **210 / 210 (100%)** | 24 |
| Replacement files (3 documents) | **21 / 21 (100%)** | 6 |

Full report: [`docs/extraction-accuracy.md`](../docs/extraction-accuracy.md).

- The first run scored 99.5%. A drawing date written `09/11/2026` was read as 11 September, with 96% confidence. Adding the UAE day/month rule to the field description fixed it.
- That one error had **high** confidence, so the review flag would not have caught it. So far, the flag has only flagged values that were correct. Its ability to catch errors is **not yet proven**.
- All documents are synthetic and come from the same generator. Real permit packs (Arabic text, stamps, poor scans, multi-page drawings) may score lower.
- The team's final end-to-end test will use a separate pack made by hand, not used while building.

## Files

| File | What it does | Needs Azure? |
|---|---|---|
| `analyzer.json` | Field definitions for the Content Understanding analyzer (model: `gpt-5-mini`) | – |
| `create_analyzer.py` | Creates the analyzer `fitoutPermitPackV1` in Azure | Yes |
| `analyze_one.py` | `analyze_file(path)`: sends one PDF to Azure. As a script, it also saves the raw result to `data/raw/` (replacements go to `data/raw_replacements/`, the final test pack to `data/raw_holdout/`) | Yes |
| `build_handover.py` | `convert_result(raw, file_name)`: turns one Azure result into one handover document. As a script, it converts all saved results into `data/extracted/`, `data/extracted_replacements/` and `data/extracted_holdout/` | No |
| `extract.py` | `extract_file(path)`: one call, PDF in, handover document out. **This is what the backend calls** | Yes |
| `evaluate.py` | Scores `data/extracted/` against ground truth and writes `docs/extraction-accuracy.md` | No |

## Using it from the backend

```python
from extraction.extract import extract_file

doc = extract_file("uploads/noc.pdf")      # calls Azure, takes ~10-20 seconds
doc["document_type"]                        # "noc"
doc["fields"]["unit_number"]["normalized"]  # "204"
doc["fields"]["unit_number"]["needs_review"]  # False
```

To also keep Azure's full, unconverted answer (for checking what Azure actually returned when a value looks wrong):

```python
raw = {}
doc = extract_file("uploads/noc.pdf", raw_out=raw)   # raw["raw"] is Azure's full JSON result
```

`doc` has the same shape as one entry in `"documents"` in `data/extracted/<pack_id>.json`. When a coordinator **replaces** a file, call `extract_file()` on the new file only and swap that one entry. The other documents don't need to be read again.

Run the backend from the repo root so `extraction` can be imported, and make sure `.env` is set.

## How to run (Windows, PowerShell, from the repo root)

One-time setup:
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install requests python-dotenv
```

Create `.env` in the repo root (never commit it):
```
AZURE_CU_ENDPOINT=<Foundry resource endpoint>
AZURE_CU_KEY=<key>
AZURE_CU_API_VERSION=2025-11-01
```

With Azure (re-run when the lab resource changes):
```powershell
python extraction\create_analyzer.py
Get-ChildItem samples\packs -Recurse -Filter *.pdf | ForEach-Object { python extraction\analyze_one.py $_.FullName }
```

Without Azure (works from the saved results):
```powershell
python extraction\build_handover.py
```

## Notes

- We use temporary lab subscriptions, so the Foundry resource name, endpoint and key change each session. Only `.env` needs updating; the code stays the same.
- Analyzer IDs can't contain hyphens, hence `fitoutPermitPackV1`.
- Run every script from the **repo root**, not from inside `extraction/`.
- **Don't re-run `evaluate.py`.** It rewrites `docs/extraction-accuracy.md` and would erase the replacement section that was added by hand.
- `samples/holdout/` is reserved for the final test pack. Files placed there go to `data/raw_holdout/` and `data/extracted_holdout/`, kept apart from the building packs.