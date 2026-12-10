"""FastAPI app. Run from the repo root:  uvicorn api.main:app --reload"""
import logging
import time
from contextlib import asynccontextmanager

from api.config import settings
from api.telemetry import setup_telemetry

setup_telemetry(settings.appinsights_connection_string)  # before FastAPI is imported and the app is created

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from api.db import init_db  # noqa: E402
from api.extraction_service import ExtractionError  # noqa: E402
from api.integrations import ContractError  # noqa: E402
from api.routers import demo, documents, findings, health, packs  # noqa: E402

request_log = logging.getLogger("fitout.requests")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Fit-Out Preflight API",
    description="Upload, read, check and explain DDA fit-out permit packs. Nothing is ever sent automatically.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def log_latency(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    request_log.info("%s %s %s duration_ms=%.1f", request.method, request.url.path, response.status_code,
                     (time.perf_counter() - start) * 1000)
    return response


@app.exception_handler(ExtractionError)
def extraction_failed(request: Request, exc: ExtractionError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)


@app.exception_handler(ContractError)
def teammate_module_broke_contract(request: Request, exc: ContractError):
    return JSONResponse({"detail": str(exc)}, status_code=500)


for module in (health, packs, documents, findings, demo):
    app.include_router(module.router)
