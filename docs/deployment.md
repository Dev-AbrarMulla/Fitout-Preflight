# Deployment (Person 5)

## Where everything runs

| Part | Hosted on | Start command | Talks to |
|---|---|---|---|
| **FastAPI backend** (`api/`) | **Azure App Service**, Linux web app, Python 3.12, plan **B1** | `python -m uvicorn api.main:app --host 0.0.0.0 --port 8000` | Content Understanding (live mode), Blob Storage (blob mode), Application Insights |
| **Streamlit UI** (`ui/app.py`, Person 4) | **Azure App Service**, a second Linux web app on the **same B1 plan** | `python -m streamlit run ui/app.py --server.port 8000 --server.address 0.0.0.0` | The API over **HTTPS** (`API_BASE_URL`) |

Both web apps are in the **same resource group** and share one App Service plan. The UI calls the API from the Streamlit server (Python `requests`), so no browser CORS setup is needed. All settings are **App Service application settings**, never in code or in the repo.

If the lab policy blocks App Service, use the [local fallback](#fallback-run-both-locally-for-the-demo). The app works fully offline (`EXTRACTION_MODE=saved`, `STORAGE_MODE=local`).

> **You run these commands.** They create Azure resources, so they are not run by the code or by Claude. Lab subscriptions have fixed resource names and blocked resource types, so any step may fail: each optional step says what to do instead.

## 0. Before you start

Install the Azure CLI (it's not installed on this machine yet): `winget install -e --id Microsoft.AzureCLI`, then open a **new** PowerShell window.

```powershell
az login
az account show --query "{name:name, id:id}" -o table      # the lab subscription?
az webapp list-runtimes --os linux -o table                 # check that PYTHON:3.12 is listed
```

**Live extraction needs the analyzer in each new lab.** Lab resources are wiped between sessions, so every time you start a new lab, after setting `AZURE_CU_*` in `.env`, run this once from the repo root:

```powershell
python extraction\create_analyzer.py
```

It should end with `Status: Succeeded`. Without it, live uploads fail with 502 (analyzer `fitoutPermitPackV1` not found).

Set the names once per PowerShell window. **Use the names your lab gives you**; these are examples. Web app names must be unique across Azure.

```powershell
$RG       = "<lab resource group>"
$LOCATION = "<lab region, e.g. uaenorth or swedencentral>"
$PLAN     = "fitout-plan"
$API_APP  = "fitout-api-<your initials>"
$UI_APP   = "fitout-ui-<your initials>"
$STORAGE  = "<storage account name: 3-24 lowercase letters/digits>"   # optional, step 4
$LAW      = "fitout-logs"                                            # optional, step 5
$AI       = "fitout-insights"                                        # optional, step 5
```

## 1. App Service plan (Linux, B1)

```powershell
az appservice plan create --resource-group $RG --name $PLAN --location $LOCATION --sku B1 --is-linux
```

## 2. FastAPI web app

```powershell
az webapp create --resource-group $RG --plan $PLAN --name $API_APP --runtime "PYTHON:3.12"
az webapp config set --resource-group $RG --name $API_APP `
  --startup-file "python -m uvicorn api.main:app --host 0.0.0.0 --port 8000" `
  --always-on true
az webapp update --resource-group $RG --name $API_APP --https-only true

az webapp config appsettings set --resource-group $RG --name $API_APP --settings `
  SCM_DO_BUILD_DURING_DEPLOYMENT=true `
  EXTRACTION_MODE=saved `
  STORAGE_MODE=local `
  DATABASE_URL=sqlite:////home/fitout.db `
  LOCAL_STORAGE_DIR=/home/storage
```

Why these values:

- `SCM_DO_BUILD_DURING_DEPLOYMENT=true`: App Service installs `requirements.txt` when you deploy.
- `DATABASE_URL` and `LOCAL_STORAGE_DIR` point to **`/home`**, the only folder that survives restarts. The app code is unpacked into a temporary folder, so the defaults (`fitout.db`, `storage/` next to the code) would be wiped on every restart. `sqlite:////home/fitout.db` has **four** slashes: an absolute path.
- One process (plain uvicorn, no gunicorn workers) because SQLite is a single file. *(If you ever need gunicorn: `pip install uvicorn-worker` and use `gunicorn -k uvicorn_worker.UvicornWorker --bind=0.0.0.0:8000 --timeout 600 api.main:app`. The older `uvicorn.workers.UvicornWorker` is deprecated.)*

Live extraction (only when the Foundry resource is up):

```powershell
$CU_KEY = Read-Host "Content Understanding key"      # not saved in history or files
az webapp config appsettings set --resource-group $RG --name $API_APP --settings `
  EXTRACTION_MODE=live `
  AZURE_CU_ENDPOINT="<Foundry resource endpoint>" `
  AZURE_CU_KEY="$CU_KEY" `
  AZURE_CU_API_VERSION=2025-11-01
```

To switch back to saved results at any time: `az webapp config appsettings set --resource-group $RG --name $API_APP --settings EXTRACTION_MODE=saved`.

## 3. Deploy the code (API)

Deploy from a **commit** on your local `backend` branch. `git archive` only packs committed files, so `.env`, `.venv`, `storage/` and `fitout.db` are never uploaded.

```powershell
git archive --format=zip --output "$env:TEMP\fitout.zip" HEAD
az webapp deploy --resource-group $RG --name $API_APP --src-path "$env:TEMP\fitout.zip" --type zip

$API_HOST = az webapp show --resource-group $RG --name $API_APP --query defaultHostName -o tsv
Invoke-RestMethod "https://$API_HOST/health"
```

Expected: `status: ok`, `extraction_mode: saved`, `storage_mode: local`, `monitoring: local`. The API docs are at `https://$API_HOST/docs`. First start takes a few minutes (it installs the packages). Watch it with `az webapp log tail --resource-group $RG --name $API_APP`.

## 4. Blob Storage for uploaded files (optional)

Skip this if the lab blocks storage accounts: `STORAGE_MODE=local` keeps files in `/home/storage`. If the lab already has a storage account, use its name and skip the `create` line.

```powershell
az storage account create --resource-group $RG --name $STORAGE --location $LOCATION --sku Standard_LRS
$BLOB_CONN = az storage account show-connection-string --resource-group $RG --name $STORAGE --query connectionString -o tsv
az storage container create --name permit-packs --connection-string "$BLOB_CONN"

az webapp config appsettings set --resource-group $RG --name $API_APP --settings `
  STORAGE_MODE=blob `
  AZURE_STORAGE_CONNECTION_STRING="$BLOB_CONN" `
  AZURE_STORAGE_CONTAINER=permit-packs
```

The backend never overwrites a blob (`overwrite=False`): every version is a new blob, `<pack_id>/<file_name>/v<n>/<file_name>`. The app does **not** create the container; the command above does.

## 5. Application Insights (optional)

```powershell
az monitor log-analytics workspace create --resource-group $RG --workspace-name $LAW --location $LOCATION
az monitor app-insights component create --resource-group $RG --app $AI --location $LOCATION `
  --kind web --application-type web --workspace $LAW
$AI_CONN = az monitor app-insights component show --resource-group $RG --app $AI --query connectionString -o tsv
az webapp config appsettings set --resource-group $RG --name $API_APP --settings `
  APPLICATIONINSIGHTS_CONNECTION_STRING="$AI_CONN"
```

The first `app-insights` command may ask to install the `application-insights` CLI extension: answer yes. After a restart, `/health` shows `monitoring: appinsights`. In the portal, **Application Insights → Transaction search** shows each request (with latency) and an `extraction` span per file (`mode`, `file_name`, `duration_ms`). If the lab blocks it, the same timings are in the app log (`az webapp log tail`) and in the audit log (`extraction_completed`).

## 6. Streamlit web app (when Person 4's `ui/app.py` is merged)

Person 4 adds `streamlit` (and `requests`) to `requirements.txt` and reads the API address from the `API_BASE_URL` setting.

```powershell
az webapp create --resource-group $RG --plan $PLAN --name $UI_APP --runtime "PYTHON:3.12"
az webapp config set --resource-group $RG --name $UI_APP `
  --startup-file "python -m streamlit run ui/app.py --server.port 8000 --server.address 0.0.0.0" `
  --web-sockets-enabled true --always-on true
az webapp update --resource-group $RG --name $UI_APP --https-only true
az webapp config appsettings set --resource-group $RG --name $UI_APP --settings `
  SCM_DO_BUILD_DURING_DEPLOYMENT=true `
  API_BASE_URL="https://$API_HOST"

az webapp deploy --resource-group $RG --name $UI_APP --src-path "$env:TEMP\fitout.zip" --type zip
$UI_HOST = az webapp show --resource-group $RG --name $UI_APP --query defaultHostName -o tsv
Start-Process "https://$UI_HOST"
```

`--web-sockets-enabled true` is required: Streamlit talks to the browser over a WebSocket. Both apps get the same zip (the repo); each runs only its own start command.

## 7. Optional: only the UI may call the API

The API has no login. With synthetic sample data that's acceptable for the demo, but you can allow only the UI's outbound addresses (this also blocks `/docs` from your own browser):

```powershell
$UI_IPS = (az webapp show --resource-group $RG --name $UI_APP --query possibleOutboundIpAddresses -o tsv).Split(",")
$priority = 100
foreach ($ip in $UI_IPS) {
  az webapp config access-restriction add --resource-group $RG --name $API_APP `
    --rule-name "ui-$priority" --action Allow --ip-address "$ip/32" --priority $priority
  $priority++
}
```

To undo: remove the rules in the portal (**API app → Networking → Access restriction**).

## Settings summary

| Setting | API app | UI app | Value |
|---|---|---|---|
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | ✓ | ✓ | `true` |
| `EXTRACTION_MODE` | ✓ | | `saved` (default) or `live` |
| `STORAGE_MODE` | ✓ | | `local` (default) or `blob` |
| `DATABASE_URL` | ✓ | | `sqlite:////home/fitout.db` |
| `LOCAL_STORAGE_DIR` | ✓ | | `/home/storage` |
| `AZURE_CU_ENDPOINT`, `AZURE_CU_KEY`, `AZURE_CU_API_VERSION` | live mode | | from the Foundry resource |
| `AZURE_STORAGE_CONNECTION_STRING`, `AZURE_STORAGE_CONTAINER` | blob mode | | step 4 |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | optional | | step 5 |
| `API_BASE_URL` | | ✓ | `https://<API app default host name>` |

Secrets (`AZURE_CU_KEY`, connection strings) go only into App Service settings or your local `.env`, never into the repo.

## Fallback: run both locally for the demo

If App Service (or any resource) is blocked, run both parts on one laptop, from the repo root, in two PowerShell windows:

```powershell
# Window 1: API (saved results, local files: no Azure needed)
.venv\Scripts\Activate.ps1
uvicorn api.main:app --port 8000
```

```powershell
# Window 2: Streamlit UI
.venv\Scripts\Activate.ps1
$env:API_BASE_URL = "http://127.0.0.1:8000"
python -m streamlit run ui/app.py --server.port 8501
```

Open http://localhost:8501. For live extraction locally, set `EXTRACTION_MODE=live` and the `AZURE_CU_*` values in `.env`.

Before the demo: delete `fitout.db` and `storage/` for a clean start, then use the demo loader (`POST /demo/load/pack_07_demo_three_issues`, `POST /demo/load/pack_02_unit_mismatch?with_replacement=true`).

## Container option (later, if needed)

`Dockerfile` (repo root) builds the API image:

```powershell
docker build -t fitout-api .
docker run -p 8000:8000 -v fitout-data:/data fitout-api
```

The image keeps its database and files in `/data` (mount a volume so they survive). Run it on App Service for Containers or Azure Container Apps with the same settings as above, except `DATABASE_URL` and `LOCAL_STORAGE_DIR`, which the image already sets to `/data`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `/health` gives 502/503 just after deploying | Wait 2–5 minutes for the first build; check `az webapp log tail` |
| `ModuleNotFoundError` in the log | `SCM_DO_BUILD_DURING_DEPLOYMENT=true` is missing: set it and deploy again |
| Packs disappear after a restart | `DATABASE_URL` / `LOCAL_STORAGE_DIR` are not under `/home` |
| `database is locked` | SQLite on App Service's network drive: keep one process (the start command above), or use blob mode for files |
| Streamlit page loads but never updates | `--web-sockets-enabled true` on the UI app |
| A setting with `;` or `=` breaks the `az` command | Set it in the portal: **web app → Settings → Environment variables** |
| Live extraction gives 502 | Check `AZURE_CU_*` settings and that the lab's Foundry resource and analyzer `fitoutPermitPackV1` exist |
