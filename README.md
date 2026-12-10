# Fit-Out Preflight

**Catch permit-pack mistakes before the authority does.**

Fit-Out Preflight checks the documents for a Dubai retail fit-out permit before they are submitted. It reads every file with Azure AI, compares the details across documents using fixed Python rules, explains each problem with a citation from the official DDA guidelines, and drafts a correction email that a person approves before anything is sent.

> Capstone project for the Applied AI Engineering Career Readiness Program.

---

## The problem

Before a shop in a Dubai mall or free zone can be fitted out, the contractor has to submit a **permit pack** to the authority (for example, the Dubai Development Authority, DDA). The pack usually contains:

| Document | What it is |
|---|---|
| **Appointment letter** | The tenant appoints the fit-out contractor |
| **Ejari** | The registered tenancy contract |
| **NOC** | The landlord's No Objection Certificate |
| **Drawings** | Architectural drawings, each with a title block showing the tenant, unit, contractor and revision |

These documents are revised many times. When one changes, the others often still show an old unit number, a previous tenant's name or an outdated drawing revision. The authority rejects the pack, and the project loses days or weeks. Today a permit coordinator catches these mistakes by reading every page by eye.

## What Fit-Out Preflight does

**Who uses it:** a permit coordinator at a fit-out contractor.

1. **Upload:** the coordinator uploads every PDF in the pack.
2. **Read:** Azure AI Content Understanding pulls the key facts from each file (unit number, tenant name, contractor name, drawing number and revision, date), with a confidence score and the exact page location for each one. Low-confidence values are flagged for the coordinator to confirm.
3. **Check:** Python rules compare those facts across documents and flag:
   - a **missing document** (for example, no NOC)
   - a **mismatch** (for example, *"NOC says Unit 240, Ejari says Unit 204"*)
   - an **outdated drawing revision** (for example, the drawing is Rev B but the NOC approves Rev C)
4. **Explain:** every issue shows evidence (the page and spot it came from) plus a plain explanation that cites the relevant DDA guideline.
5. **Re-check:** when the coordinator replaces a file, only that file is read again and the checks re-run. A corrected NOC clears its issue live, and a new drawing with the wrong tenant reopens one.
6. **Act:** an agent drafts a correction email. The coordinator approves it or marks the issue resolved. Nothing is sent without approval.

### Design principle: AI reads, rules decide

The AI only **reads** documents and **explains** findings. Every pass/fail decision comes from plain, deterministic Python rules, so the same pack always gives the same result, and every finding can be traced back to a page.

---

## How it works

### Block diagram

<p align="center"><img src="docs/images/block-diagram.png" alt="Block diagram: upload, read, check, explain, review" width="620"></p>

Each stage does one job. **Reading** is the AI part, **checking** is pure rules, and **explaining** uses retrieval-augmented generation (RAG). Replacing a file sends the pack back to the checking step, for only the documents it affects. Every finding and decision is saved to an audit log.

### Architecture

<p align="center"><img src="docs/images/architecture.png" alt="Azure architecture diagram" width="720"></p>

| # | Component | Service | Role |
|---|---|---|---|
| 1 | File storage | **Azure Blob Storage** | Keeps every uploaded file and each new version of it |
| 2 | Document reading | **Azure AI Content Understanding** (Microsoft Foundry, `gpt-5-mini`) | Extracts the fields, with confidence scores and page locations |
| 3 | Rule engine | **Python + Pydantic** | Exact, repeatable checks. No AI involved |
| 4 | Guideline search | **Azure AI Search** | Finds the relevant passage in the indexed DDA guidelines |
| 5 | Explanations | **Azure OpenAI** | Turns that passage into a short explanation with a citation |
| 6 | Correction drafts | **Foundry Agent Service** | Drafts the correction email and waits for human approval |
| 7 | Audit log | **SQLite / Azure Cosmos DB** | Stores findings and reviewer decisions |
| – | Monitoring | **Application Insights / Foundry tracing** | Latency, token cost and traces for every request |
| – | App | **Streamlit + FastAPI on Azure App Service** | Coordinator interface and backend API |

---

## Scope

**In scope**
- Retail fit-outs under DDA
- Four document types: appointment letter, Ejari, NOC and drawings
- For drawings, only the **title block** is read
- Checks: missing document, mismatched details across documents, outdated drawing revision
- Selective re-checking when a file is replaced, cited explanations, and an approval-gated email draft

**Out of scope**
- Reading floor plans or checking the design itself
- Other authorities or project types
- Submitting anything to official portals

---

## Results so far

Document extraction, measured against the known correct values for every sample document:

| Test set | Documents | Fields correct | Flagged for review |
|---|---|---|---|
| Sample packs (pack_01–pack_08) | 30 | **210 / 210 (100%)** | 24 |
| Replacement files | 3 | **21 / 21 (100%)** | 6 |

These are synthetic documents, so real permit packs may score lower. Full details and limitations: [`docs/extraction-accuracy.md`](docs/extraction-accuracy.md).

---

## Sample data

All testing and demos use **synthetic permit packs**, so no real client documents are ever used. Every company, name and number is invented, and every page is stamped *"SYNTHETIC SAMPLE – NOT A REAL DOCUMENT"*.

| Pack | Planted problem | Used for |
|---|---|---|
| `pack_01_clean` | None (should pass) | Building, testing, demo |
| `pack_02_unit_mismatch` | NOC has a different unit number | Building, testing, demo |
| `pack_03_missing_noc` | NOC missing | Building, testing |
| `pack_04_old_revision` | Drawing is an older revision than the NOC approves | Building, testing, demo |
| `pack_05_tenant_mismatch` | Drawing shows the previous tenant | Building, testing |
| `pack_06_scanned_contractor_mismatch` | Scanned, image-only pack with a contractor mismatch | Building, testing |
| `pack_07_demo_three_issues` | Missing NOC + unit mismatch + old revision | Building, testing, demo opener |
| `pack_08_alt_layout` | Different layout and labels; NOC has the wrong unit | Building, testing |

Each pack includes `ground_truth.json` (the correct values and expected issues). `samples/replacements/` holds corrected or changed files for the live re-check demo. See [`samples/README.md`](samples/README.md) for details.

**Real extraction results** for every pack are in `data/extracted/`, with replacements in `data/extracted_replacements/`. Use these instead of the older `mock_extraction.json` files. See [`extraction/README.md`](extraction/README.md) for the format.

---

## Repository structure

```
Fitout-Preflight/
├── extraction/                  # Azure AI Content Understanding: analyzer + extraction code
├── api/                         # FastAPI backend: upload, versions, re-check, audit log (see api/README.md)
├── tests/                       # Backend tests, no Azure needed (pytest -q)
├── samples/
│   ├── packs/                   # Synthetic permit packs for building and testing
│   ├── holdout/                 # Reserved for the final test pack (added on test day only)
│   ├── replacements/            # Files for the live re-check demo
│   └── generate_packs.py
├── data/
│   ├── raw/                     # Raw Azure results (+ raw_replacements/)
│   └── extracted/               # Handover files the team builds on (+ extracted_replacements/)
├── docs/
│   ├── extraction-accuracy.md   # Extraction accuracy report
│   ├── deployment.md            # Where FastAPI and Streamlit are hosted (Azure App Service) + local fallback
│   └── images/                  # Diagrams used in this README
├── Dockerfile                   # Optional container image for the API
├── requirements.txt
├── .env.example
└── README.md
```

Folders for the rule engine, DDA guidance (RAG), the Streamlit interface and the FastAPI backend will be added as they are built.

---

## Getting started

### Prerequisites
- Python 3.11+
- Git
- An Azure subscription with a **Microsoft Foundry** resource, in a region that supports Content Understanding, Azure OpenAI and Azure AI Search

### Setup (Windows, PowerShell)

```powershell
git clone https://github.com/Dev-AbrarMulla/Fitout-Preflight.git
cd Fitout-Preflight
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Then fill in your Azure endpoint and key in `.env`. It is git-ignored and must **never** be committed.

Run all scripts from the repo root. See [`extraction/README.md`](extraction/README.md) for the extraction commands.

### Regenerating the sample packs (optional)

The PDFs are already in the repo. Only run this if you change the samples:

```powershell
pip install reportlab pypdfium2 pillow
python samples/generate_packs.py
```

---

## Evaluation

We measure whether the tool actually helps, not just whether it runs:

- **Extraction accuracy:** extracted fields compared against `ground_truth.json` for every pack ([report](docs/extraction-accuracy.md))
- **Issue recall:** how many planted problems are caught
- **False flags:** issues raised on documents that were actually fine
- **Review time:** classmates check labelled packs twice, once by hand with a checklist and once with the app, and we compare the time taken
- **Final end-to-end test:** a separate test pack, made by hand by one team member in their own style and not used while building, is run once through the whole system at the end

---

## Project status

| Part | Status |
|---|---|
| Proposal and architecture | Done (reviewed by mentor) |
| Synthetic permit packs and ground truth | Done |
| Azure resources (Foundry, models) | Done (temporary lab subscription) |
| Content Understanding analyzer and extraction | Done |
| Rule engine | In progress |
| DDA guideline index and cited explanations | In progress |
| Correction-email agent | In progress |
| Streamlit interface and FastAPI backend | In progress (FastAPI backend built and tested in `api/`, with placeholder checks and guidance until those modules land; Streamlit interface in progress) |
| Deployment and monitoring | In progress (logging and Application Insights support built; App Service plan in `docs/deployment.md`, not yet deployed) |
| Verify current DDA requirements | Planned |
| Final end-to-end test pack | Planned |

---

## Disclaimer

This is an academic project. It is not affiliated with or endorsed by the Dubai Development Authority or any other authority. All sample documents are synthetic. The tool assists a human reviewer and does not replace official review.
