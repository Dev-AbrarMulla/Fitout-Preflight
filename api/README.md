# Backend API (Person 5)

FastAPI backend for Fit-Out Preflight. It stores each uploaded PDF (every version), reads it (saved results or Azure), runs the checks, re-checks only a replaced file, and records every action in an audit log. **It never sends anything**: approving a correction draft only records the decision.

> Status: built and tested offline (`pytest -q`). Checks and guidance use placeholders until Person 2's `checks/` and Person 3's `guidance/` land. Deployment: [`docs/deployment.md`](../docs/deployment.md). Bugs found while building, fixed and open: [`mistake.md`](mistake.md).

## Run it (Windows, PowerShell, from the repo root)

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env          # only once; the defaults work offline
uvicorn api.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API, or http://127.0.0.1:8000/health.

Tests (no Azure needed): `pytest -q`

Try the demo: in `/docs`, run `POST /demo/load/pack_07_demo_three_issues` (3 issues), or `POST /demo/load/pack_02_unit_mismatch?with_replacement=true` (the corrected NOC clears the unit mismatch).

> Development note: if you ran the API before a change to `api/models.py`, delete `fitout.db` and the `storage/` folder (both git-ignored, test data only). SQLite tables are created, not migrated.

## Modes and settings

All settings are environment variables (`.env` locally, App Service configuration in Azure). Nothing secret goes in code.

| Setting | Default | Meaning |
|---|---|---|
| `EXTRACTION_MODE` | `saved` | `saved`: use `data/extracted/` and `data/extracted_replacements/`, no Azure. `live`: call `extraction.extract.extract_file()` (needs `AZURE_CU_*`) |
| `STORAGE_MODE` | `local` | `local`: files under `LOCAL_STORAGE_DIR`. `blob`: Azure Blob Storage |
| `LOCAL_STORAGE_DIR` | `storage` | Relative to the repo root. Git-ignored |
| `AZURE_STORAGE_CONNECTION_STRING` | – | Needed for `STORAGE_MODE=blob` |
| `AZURE_STORAGE_CONTAINER` | `permit-packs` | Blob container; must already exist |
| `DATABASE_URL` | `sqlite:///fitout.db` | Relative SQLite paths are from the repo root. Git-ignored |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | empty | If set, request traces/latency and extraction timing also go to Application Insights |

### Saved extraction mode

A file is matched to its saved result in this order:

1. **By content:** the SHA-256 of the uploaded bytes is compared with every PDF in `samples/packs/` and `samples/replacements/`. Any sample PDF works, even renamed.
2. **By name:** the pack's `sample_pack_id` + file name (`data/extracted/` for the first upload, `data/extracted_replacements/` for a replacement).
3. Otherwise **HTTP 422** with a clear message.

`samples/holdout/` is never read.

### Monitoring

Always, in the console: one line per request (`fitout.requests: GET /health 200 duration_ms=1.2`) and one per extraction (`fitout.extraction: extraction mode=live file=noc.pdf duration_ms=14231.0`). Extraction time is also saved on each extraction and in the `extraction_completed` audit event.

With `APPLICATIONINSIGHTS_CONNECTION_STRING` set, `azure-monitor-opentelemetry` also sends request traces (with latency), an `extraction` span per file (attributes `mode`, `file_name`, `duration_ms`) and the `fitout` logs to Application Insights. `GET /health` shows `"monitoring": "local"` or `"appinsights"`.

### Storage

Each version is stored at `{pack_id}/{file_name}/v{n}/{file_name}`. Writes never overwrite: local storage creates files in exclusive mode, Blob uses `overwrite=False`.

## Deployment

FastAPI and Streamlit run as **two Azure App Service web apps** (Linux, Python 3.12, one B1 plan, same resource group); the UI calls the API over HTTPS. Start command for the API: `python -m uvicorn api.main:app --host 0.0.0.0 --port 8000`. Exact `az` commands, settings, and the local fallback: [`docs/deployment.md`](../docs/deployment.md). A `Dockerfile` for the API is in the repo root (optional).

## Code layout

| File | What it does |
|---|---|
| `main.py` | FastAPI app; creates the database tables on start-up |
| `config.py` | Settings from environment variables |
| `db.py`, `models.py` | SQLite engine and tables: `packs`, `documents`, `document_versions`, `extractions`, `findings`, `drafts`, `audit_events` |
| `repository.py` | All database reads and writes (replace this file to move to Cosmos DB) |
| `audit.py` | `log_event()` and the audit action names |
| `storage.py` | Local and Blob storage, never overwriting |
| `extraction_service.py` | Saved and live extraction, timed, logged and traced |
| `telemetry.py` | Logging, and Application Insights when configured |
| `pipeline.py` | Upload/replace files (extract, store a new version, audit) and re-check the pack |
| `deps.py` | `X-User` header, pack lookup (404), PDF file-name check |
| `integrations.py` | Loads Person 2's `checks/` and Person 3's `guidance/` (or the placeholders) and checks what they return |
| `placeholders/` | TEMPORARY checks and guidance, replaced automatically when the real folders exist |
| `routers/` | Endpoints (`health`, `packs`, `documents`, `findings` incl. drafts, `demo`) |

## Endpoints

| Method | Path | Status |
|---|---|---|
| GET | `/health` | Built |
| POST | `/packs` body `{"name", "sample_pack_id"?}` → `{"pack_id"}` | Built |
| GET | `/packs`, `/packs/{pack_id}` (latest version + extraction of each document, findings) | Built |
| POST | `/packs/{pack_id}/documents`: one or more PDFs (repeat the multipart `file` field) → each stored as v1 and read, then the checks run **once** → `{"documents": [...], "changes": {...}}` | Built |
| PUT | `/packs/{pack_id}/documents/{file_name}` (multipart `file`) → new version, only this file read, checks re-run → `{"file_name", "version", ..., "result", "changes": {...}}` | Built |
| GET | `/packs/{pack_id}/documents/{file_name}/versions` | Built |
| GET | `/packs/{pack_id}/documents/{file_name}/file` (`?version=n`, default latest) → the PDF | Built |
| GET | `/packs/{pack_id}/findings` (`?status=open\|cleared\|resolved`) | Built |
| GET | `/findings/{finding_id}` → the finding + its drafts | Built |
| POST | `/findings/{finding_id}/explain` → `{"finding_id", "text", "citations"}` (Person 3's module) | Built |
| POST | `/findings/{finding_id}/draft` → a `pending` draft `{"id", "subject", "body", "to", ...}`; open findings only | Built |
| POST | `/drafts/{draft_id}/approve`, `/reject` (optional body `{"note"}`) → the draft + `"sent": false`; pending drafts only | Built |
| POST | `/findings/{finding_id}/resolve` body `{"note"}` (required) → status `resolved`; open findings only | Built |
| PATCH | `/packs/{pack_id}/documents/{file_name}/fields/{field_name}` body `{"action": "confirm"\|"correct", "value"?, "note"?}` → a person confirms or corrects an extracted value of the latest version; it stops needing review, the original value is kept (`reviewed.original_value`), the reviewed result is saved as a new extraction (mode `reviewed`) and the pack is re-checked → `{"file_name", "field", "version", "extraction", "result", "changes"}`. Fields: `document_type`, `unit_number`, `tenant_name`, `contractor_name`, `drawing_number`, `drawing_revision`, `document_date` (YYYY-MM-DD) | Built |
| GET | `/packs/{pack_id}/documents/{file_name}/azure-result` (`?version=n`) → Azure's full, unconverted answer (live mode only; 404 in saved mode) | Built |
| GET | `/packs/{pack_id}/audit` | Built |
| POST | `/demo/load/{sample_pack_id}` (`?with_replacement=true`) → loads a sample pack through the normal upload path (one multi-file upload), then optionally each file in `samples/replacements/<pack>` as a replacement | Built |

Send an optional `X-User` header (default `coordinator`); it is written on every audit event.

Errors: `404` unknown pack/document/version/sample pack/finding/draft · `409` file already in the pack (use PUT), a draft already decided, or a draft/resolve on a finding that is not open · `422` bad file name, not a PDF, a file twice in one upload, unknown `sample_pack_id`, or no saved extraction · `500` a teammate's module returned the wrong shape (message says what) · `502` live extraction failed. A failed upload or replacement stores nothing in the database and leaves the pack unchanged; in a multi-file upload, one bad file rejects the whole request.

## Re-check: cleared, still open, new, reopened

After every upload or replacement, the checks run on the **stored** extraction of the latest version of each document (only the new file is read). Findings are matched by the checks' stable `finding_id` (stored as `key`; the finding's own `id` is what `/findings/{id}/...` uses). `changes` reports:

| Bucket | Meaning | Finding status after | Audit event |
|---|---|---|---|
| `new` | Detected, never seen in this pack | `open` | `finding_opened` |
| `still_open` | Was open, still detected (its values/detail are refreshed) | `open` | – |
| `cleared` | Was open (or resolved) and is no longer detected | `cleared` | `finding_cleared` |
| `reopened` | Was cleared and is detected again (same finding, same `id`) | `open` | `finding_reopened` |

A finding a person **resolved** that is still detected stays `resolved` (the human decision is kept) and is not listed as open. Every run also logs `checks_run` with the counts.

Upload a whole pack in **one** request: uploading file by file is allowed, but then the checks run after each file and the not-yet-uploaded document types open as "missing" and clear as their files arrive (correct, but noisy).

## Interfaces for Persons 2, 3 and 4

The backend loads a teammate's module **when its folder exists in the repo root**, otherwise a placeholder in `api/placeholders/` (clearly marked `# TEMPORARY`). `GET /health` shows which is active (`"checks": "placeholder"` or `"checks"`). An import error inside your folder is raised, not hidden.

### Person 2: checks (`checks/`)

```python
from checks import run_checks          # expose it in checks/__init__.py

findings = run_checks(pack)            # pure Python, no AI, same input -> same output
```

`pack` is a pack in the handover format: `{"pack_id": ..., "documents": [<handover document>, ...]}` with the **latest version** of each document (see `extraction/README.md`). Skip `document_type == "other"`. Compare `normalized`, not `value`.

Each finding is a dict with exactly these keys (extra keys are ignored):

| Key | Type | Meaning |
|---|---|---|
| `finding_id` | str | **Stable and unique**: the same issue must get the same id on every run, e.g. `missing_document:noc`, `mismatch:unit_number:noc.pdf`, `outdated_revision:drawing_A-101.pdf`. No random ids: the re-check compares findings by this id to report cleared / still open / new / reopened |
| `type` | str | `missing_document`, `mismatch` or `outdated_revision` |
| `field` | str | e.g. `unit_number`; `document_type` for a missing document |
| `documents` | list[str] | The file names at fault (`[]` for a missing document) |
| `values` | dict | `{file_name: value as written}` for display |
| `detail` | str | One plain sentence |
| `needs_review` | bool | `true` if a low-confidence value is involved |

The backend checks this shape and fails loudly (`ContractError`) if it's wrong. `tests/test_samples_report.py` reports your recall and false flags against every pack's `expected_issues` (`pytest -s tests/test_samples_report.py`).

What the placeholder does (minimal on purpose): missing types among appointment letter / Ejari / NOC / drawing; `unit_number`, `tenant_name`, `contractor_name` mismatches (majority value wins, the others are reported; a tie reports all); a drawing whose revision differs from the one the NOC or letter names for the same drawing number. It catches 9/9 expected issues with 0 false flags on the 8 sample packs.

### Person 3: guidance (`guidance/`)

```python
from guidance import explain, draft_correction   # expose both in guidance/__init__.py

explain(finding)                 # -> {"text": str, "citations": [ {...}, ... ]}
draft_correction(finding, pack)  # -> {"subject": str, "body": str, "to": str}
```

`finding` is one finding as above; `pack` is the same pack dict the checks receive. **Never send anything**: return the draft only. The coordinator approves or rejects it in the app, and approving only records the decision.

### Person 4: UI

Base URL locally: `http://127.0.0.1:8000` (in Azure: the API web app's HTTPS URL, see `docs/deployment.md`). Send `X-User: <coordinator name>` on every call so the audit log shows who did what. Timestamps are ISO 8601 UTC (`...Z` or `...+00:00`; `datetime.fromisoformat` reads both).

**Typical flow**

```python
import requests
API = "http://127.0.0.1:8000"
H = {"X-User": "akshay"}

pack_id = requests.post(f"{API}/packs", json={"name": "Unit 204 fit-out"}, headers=H).json()["pack_id"]

# Upload the whole pack in ONE request (Streamlit: st.file_uploader(..., accept_multiple_files=True))
files = [("file", (f.name, f.getvalue(), "application/pdf")) for f in uploaded_files]
r = requests.post(f"{API}/packs/{pack_id}/documents", files=files, headers=H).json()
# r = {"documents": [{"file_name", "version", "extraction", "result": <handover doc>}, ...],
#      "changes": {"new": [<finding>], "still_open": [], "cleared": [], "reopened": []}}

pack = requests.get(f"{API}/packs/{pack_id}").json()
# pack["documents"][i]["result"]["fields"]["unit_number"] -> value, confidence, page, regions, needs_review
# pack["findings"] -> every finding with its status; show status == "open" (and "resolved" greyed out)

pdf_bytes = requests.get(f"{API}/packs/{pack_id}/documents/noc.pdf/file").content   # for highlighting regions

# Replace one file: only that file is read again
r = requests.put(f"{API}/packs/{pack_id}/documents/noc.pdf", files={"file": ("noc.pdf", data, "application/pdf")}, headers=H).json()
# r["changes"]["cleared"] / ["reopened"] / ["new"] / ["still_open"] -> show what changed live
```

**A finding** (from `/packs/{id}/findings`, `/packs/{id}`, or `changes`):

```json
{"id": "fnd_a0ade0c26bd0", "key": "mismatch:unit_number:noc.pdf", "pack_id": "pk_0c7b57c9974c",
 "type": "mismatch", "field": "unit_number", "documents": ["noc.pdf"],
 "values": {"appointment_letter.pdf": "Unit 204", "drawing_A-101.pdf": "Unit 204", "ejari.pdf": "204", "noc.pdf": "Unit 240"},
 "detail": "unit_number differs: ...", "needs_review": true,
 "status": "open", "resolution_note": null, "opened_at": "...", "updated_at": "..."}
```

Use `id` in the finding URLs. Show `needs_review: true` as "please confirm". `documents` are the files at fault; `values` gives what each document says (as written).

**Confirm or correct a flagged value**

For any field with `needs_review: true`, show the value with two buttons: **Confirm** and **Correct** (with a text box).

```python
url = f"{API}/packs/{pack_id}/documents/noc.pdf/fields/unit_number"
r = requests.patch(url, json={"action": "confirm"}, headers=H).json()
r = requests.patch(url, json={"action": "correct", "value": "Unit 204", "note": "Checked the paper copy"}, headers=H).json()
# r = {"file_name", "field", "version", "extraction": {"mode": "reviewed", ...}, "result": <handover doc>, "changes": {...}}
# r["result"]["fields"]["unit_number"] -> needs_review False, plus "reviewed": {"action", "by", "at", "note", "original_value"}
# r["changes"] -> findings cleared/new after the re-check, same shape as after an upload
```

Fields: `document_type` (one of `appointment_letter`, `ejari`, `noc`, `drawing`, `other`), `unit_number`, `tenant_name`, `contractor_name`, `drawing_number`, `drawing_revision`, `document_date` (`YYYY-MM-DD`). Bad input returns 422 with a message to show the user. Replacing the file starts again from a fresh extraction, so earlier reviews of that file no longer apply.

**Explain, draft, decide, resolve**

```python
explanation = requests.post(f"{API}/findings/{fid}/explain", headers=H).json()   # {"finding_id", "text", "citations"}
draft = requests.post(f"{API}/findings/{fid}/draft", headers=H).json()           # {"id", "subject", "body", "to", "status": "pending", ...}
requests.post(f"{API}/drafts/{draft['id']}/approve", json={"note": "ok"}, headers=H).json()  # {..., "status": "approved", "sent": false}
requests.post(f"{API}/drafts/{draft['id']}/reject", headers=H)
requests.post(f"{API}/findings/{fid}/resolve", json={"note": "Landlord confirmed by phone"}, headers=H)
requests.get(f"{API}/findings/{fid}").json()["drafts"]    # drafts of a finding, e.g. after a page refresh
requests.get(f"{API}/packs/{pack_id}/audit").json()        # [{"ts", "user", "action", "target", "details"}, ...]
```

**Approve never sends anything** (`"sent": false`). After approving, the UI should say so plainly, e.g. "Approved – copy this text into your email to send it."

Demo buttons: `POST /demo/load/pack_07_demo_three_issues` (opener, 3 issues) and `POST /demo/load/pack_02_unit_mismatch?with_replacement=true` (live clear). The response has `pack_id`, `upload.changes` and `replacements[i].changes`.
