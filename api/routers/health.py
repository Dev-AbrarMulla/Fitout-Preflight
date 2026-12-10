from fastapi import APIRouter

from api.config import settings
from api import telemetry
from api.integrations import CHECKS_IMPL, GUIDANCE_IMPL

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    """Status and which modes are active."""
    return {
        "status": "ok",
        "storage_mode": settings.storage_mode,
        "extraction_mode": settings.extraction_mode,
        "checks": CHECKS_IMPL,  # "placeholder" until Person 2's checks/ folder exists
        "guidance": GUIDANCE_IMPL,  # "placeholder" until Person 3's guidance/ folder exists
        "monitoring": telemetry.mode,  # "appinsights" when APPLICATIONINSIGHTS_CONNECTION_STRING is set
    }
